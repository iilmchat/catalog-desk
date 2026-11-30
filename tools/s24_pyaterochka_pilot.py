#!/usr/bin/env python3
"""Run an Pyaterochka-only S24.5 pilot against a disposable copy of an existing S24 DB.

The source application database is opened read-only and copied with SQLite's
Backup API. All import writes go exclusively to a new disposable DB beneath
--out-dir. Existing output paths are refused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s24.schema_v1 import SCHEMA_VERSION, PRICE_FIELDS, classify_asset_url, connect  # noqa: E402
from s24.storage_v1 import database_counts, ingest_one_source_bulk  # noqa: E402

RETAILER = "5ka"
SOURCE_RETAILER_VALUE = "pyaterochka"
EXPECTED_SOURCE_SHA256 = "d78233148c770f00687cf75e10daa32ea19df0157ef58f98c9fc4dc519c6d345"
EXPECTED_SOURCE_RECORDS = 5643
S24_TABLES = (
    "retailer_catalog_imports",
    "retailer_catalog_products",
    "retailer_product_observations",
    "retailer_product_identity_candidates",
    "retailer_identity_resolution_events",
    "retailer_product_price_observations",
    "retailer_product_category_observations",
    "retailer_product_asset_observations",
)
REQUIRED_S24_TABLES = set(S24_TABLES) | {"retailer_catalog_meta"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_file_state(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "sha256": sha256_file(path),
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "mtime_utc": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
    }


def db_sidecar_state(path: Path) -> dict[str, str | None]:
    result: dict[str, str | None] = {"database_sha256": sha256_file(path)}
    wal = Path(str(path) + "-wal")
    result["wal_sha256"] = sha256_file(wal) if wal.exists() else None
    return result


def iter_json_array(path: Path, chunk_size: int = 1024 * 1024) -> Iterator[dict[str, Any]]:
    """Incrementally parse a top-level JSON array without loading the full catalog."""
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        buffer = ""
        pos = 0
        eof = False
        started = False
        expect_value = True
        after_comma = False
        finished = False

        def refill() -> bool:
            nonlocal buffer, eof
            if eof:
                return False
            chunk = stream.read(chunk_size)
            if chunk == "":
                eof = True
                return False
            buffer += chunk
            return True

        while not finished:
            while True:
                while pos < len(buffer) and buffer[pos].isspace():
                    pos += 1
                if pos < len(buffer) or eof:
                    break
                refill()

            if not started:
                if pos >= len(buffer) or buffer[pos] != "[":
                    raise ValueError("Pyaterochka source root must be a JSON array")
                pos += 1
                started = True
                continue

            if expect_value:
                if pos < len(buffer) and buffer[pos] == "]":
                    if after_comma:
                        raise ValueError("Trailing comma in source JSON array")
                    pos += 1
                    finished = True
                    break
                if pos >= len(buffer) and eof:
                    raise ValueError("Unexpected EOF inside source JSON array")
                try:
                    value, end = decoder.raw_decode(buffer, pos)
                except json.JSONDecodeError:
                    if refill():
                        continue
                    raise
                if not isinstance(value, dict):
                    raise ValueError(f"Source array item must be an object, got {type(value).__name__}")
                yield value
                pos = end
                expect_value = False
                after_comma = False
            else:
                if pos < len(buffer) and buffer[pos] == ",":
                    pos += 1
                    expect_value = True
                    after_comma = True
                elif pos < len(buffer) and buffer[pos] == "]":
                    pos += 1
                    finished = True
                elif pos >= len(buffer) and eof:
                    raise ValueError("Unexpected EOF after source JSON array item")
                else:
                    if pos >= len(buffer):
                        refill()
                    else:
                        raise ValueError(f"Expected comma or closing bracket at character {pos}")

            if pos > 2 * chunk_size:
                buffer = buffer[pos:]
                pos = 0

        # Anything after the closing bracket must be whitespace only.
        tail = buffer[pos:]
        while True:
            if tail.strip():
                raise ValueError("Unexpected content after source JSON array")
            if eof:
                break
            chunk = stream.read(chunk_size)
            if not chunk:
                break
            tail += chunk


def stable_record_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(
        record, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def validate_pyaterochka_source(path: Path, expected_sha256: str | None = None,
                           expected_count: int | None = None,
                           enforce_reviewed_profile: bool = True) -> dict[str, Any]:
    before = source_file_state(path)
    if expected_sha256 and before["sha256"] != expected_sha256.lower():
        raise ValueError("Pyaterochka source SHA-256 differs from the approved source snapshot")

    ids: set[str] = set()
    id_types: dict[str, int] = {}
    price_field_counts = {field: 0 for field in PRICE_FIELDS}
    price_field_states: dict[str, int] = {}
    category_observation_count = 0
    category_path_item_count = 0
    category_name_count = 0
    category_slug_count = 0
    product_url_count = 0
    image_url_count = 0
    image_classifications: dict[str, int] = {}
    record_count = 0
    sample_ids: list[str] = []

    for index, record in enumerate(iter_json_array(path)):
        if record.get("retailer") != SOURCE_RETAILER_VALUE:
            raise ValueError(f"Unexpected retailer at source index {index}: {record.get('retailer')!r}")
        if "product_id" not in record:
            raise ValueError(f"Missing product_id at source index {index}")
        raw_id = record["product_id"]
        if isinstance(raw_id, bool) or not isinstance(raw_id, str):
            raise ValueError(f"Pyaterochka product_id must be a non-empty string at source index {index}: {raw_id!r}")
        external_id = str(raw_id)
        if not external_id.strip():
            raise ValueError(f"Empty Pyaterochka product_id at source index {index}")
        if external_id in ids:
            raise ValueError(f"Duplicate Pyaterochka product_id {external_id!r} at source index {index}")
        ids.add(external_id)
        id_type = "str"
        id_types[id_type] = id_types.get(id_type, 0) + 1
        if len(sample_ids) < 5:
            sample_ids.append(external_id)
        for field in PRICE_FIELDS:
            if field in record:
                price_field_counts[field] += 1
                value = record[field]
                state = "null" if value is None else "empty" if isinstance(value, str) and not value.strip() else "value"
                key = f"{field}:{state}"
                price_field_states[key] = price_field_states.get(key, 0) + 1
        path_value = record.get("category_path")
        if isinstance(path_value, list):
            category_path_item_count += len(path_value)
            category_observation_count += len(path_value)
        elif path_value is not None:
            category_path_item_count += 1
            category_observation_count += 1
        if record.get("category_slug") is not None:
            category_slug_count += 1
        if record.get("category_name") is not None:
            category_name_count += 1
            category_observation_count += 1
        if record.get("url") is not None:
            product_url_count += 1
        if record.get("image_url") is not None:
            image_url_count += 1
        classification = classify_asset_url(record.get("image_url"))
        image_classifications[classification] = image_classifications.get(classification, 0) + 1
        # Validate JSON serializability using the same strict rules used by storage.
        stable_record_hash(record)
        record_count += 1

    if enforce_reviewed_profile:
        expected_states = {
            "price_min:value": 5643,
            "price_max:value": 5643,
        }
        expected_presence = {
            field: (5643 if field in {"price_min", "price_max"} else 0)
            for field in PRICE_FIELDS
        }
        if (record_count != 5643 or len(ids) != 5643 or id_types != {"str": 5643}
                or category_path_item_count != 0 or category_name_count != 0 or category_slug_count != 5643
                or product_url_count != 5643 or image_url_count != 5643):
            raise ValueError("Pyaterochka source identity/category profile no longer matches the reviewed snapshot")
        if price_field_counts != expected_presence or price_field_states != expected_states:
            raise ValueError(
                "Pyaterochka source price-field profile differs from the reviewed snapshot: "
                f"presence={price_field_counts}, states={price_field_states}"
            )
    after = source_file_state(path)
    if before != after:
        raise RuntimeError("Pyaterochka source file changed during preflight")
    if expected_count is not None and record_count != expected_count:
        raise ValueError(f"Expected {expected_count} records, found {record_count}")
    return {
        "source_file": path.name,
        "source_path": str(path.resolve()),
        "source_sha256": before["sha256"],
        "source_size_bytes": before["size_bytes"],
        "source_mtime_utc": before["mtime_utc"],
        "source_record_count": record_count,
        "unique_external_ids": len(ids),
        "duplicate_external_ids": record_count - len(ids),
        "external_id_types": id_types,
        "sample_external_ids_preserved_as_strings": sample_ids,
        "price_field_presence_counts": price_field_counts,
        "price_field_state_counts": dict(sorted(price_field_states.items())),
        "expected_price_observation_count": sum(price_field_counts.values()),
        "category_path_item_count": category_path_item_count,
        "category_slug_count": category_slug_count,
        "category_name_observation_count": category_name_count,
        "product_url_count": product_url_count,
        "image_url_count": image_url_count,
        "expected_category_observation_count": category_observation_count,
        "expected_asset_observation_count": record_count,
        "image_url_classifications": image_classifications,
    }


def canonical_pyaterochka_document(raw: dict[str, Any], index: int,
                              source_file_name: str, source_sha256: str) -> dict[str, Any]:
    if raw.get("retailer") != SOURCE_RETAILER_VALUE:
        raise ValueError(f"Unexpected retailer in canonical Pyaterochka record at source index {index}")
    raw_id = raw.get("product_id")
    if ("product_id" not in raw or isinstance(raw_id, bool)
            or not isinstance(raw_id, str) or not raw_id.strip()):
        raise ValueError(f"Pyaterochka product_id must be a non-empty string at source index {index}")
    image_class = classify_asset_url(raw.get("image_url"))
    canonical_image_class = "asset_candidate" if image_class == "image_candidate" else image_class

    price_fields: dict[str, Any] = {}
    for field in PRICE_FIELDS:
        if field in raw:
            value = raw[field]
            if value is None:
                state = "null"
            elif isinstance(value, str) and not value.strip():
                state = "empty"
            else:
                state = "value"
            price_fields[field] = {
                "state": state,
                "raw_value": value,
                "semantic_role": "unclassified",
            }

    return {
        "contract": "catalog-desk.canonical-product",
        "schema_version": 1,
        "retailer": RETAILER,
        "source_retailer_value": SOURCE_RETAILER_VALUE,
        "identity": {
            "status": "resolved",
            "external_id": str(raw_id),
            "source_id_present": True,
            "source_id_raw": raw_id,
            "candidate": None,
        },
        "product": {
            "name": raw.get("name"),
            "brand": raw.get("brand"),
        },
        "links": {
            "product_url_raw": raw.get("url"),
            "image_url_raw": raw.get("image_url"),
            "image_url_classification": canonical_image_class,
        },
        "categories": {
            "source_path": raw.get("category_path"),
            "source_slug": raw.get("category_slug"),
            "source_id": raw.get("category_id"),
            "source_name": raw.get("category_name"),
        },
        "commercial": {
            "unit_of_measure_raw": raw.get("uom"),
            "currency": None,
        },
        "price_fields": price_fields,
        "observation": {
            "source_file": source_file_name,
            "source_file_sha256": source_sha256,
            "source_record_index": index,
            "source_record_sha256": stable_record_hash(raw),
            "scraped_at_raw": raw.get("scraped_at"),
        },
        "source_record_raw": raw,
    }


def canonical_lines(path: Path, source_file_name: str, source_sha256: str) -> Iterator[bytes]:
    for index, raw in enumerate(iter_json_array(path)):
        doc = canonical_pyaterochka_document(raw, index, source_file_name, source_sha256)
        yield (json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def legacy_fingerprint(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master "
        "WHERE type IN ('table','index','trigger','view') "
        "AND name NOT LIKE 'sqlite_%' AND tbl_name NOT LIKE 'retailer_%' "
        "ORDER BY type,name"
    ).fetchall()
    objects = []
    for row in rows:
        item = {"type": row["type"], "name": row["name"], "tbl_name": row["tbl_name"], "sql": row["sql"]}
        if row["type"] == "table":
            quoted = '"' + row["name"].replace('"', '""') + '"'
            item["row_count"] = int(conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])
        objects.append(item)
    return {"objects": objects}


def legacy_fingerprint_sha256(fingerprint: dict[str, Any]) -> str:
    payload = json.dumps(fingerprint, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def legacy_table_row_counts(fingerprint: dict[str, Any]) -> dict[str, int]:
    return {obj["name"]: obj["row_count"] for obj in fingerprint["objects"] if obj["type"] == "table"}


def s24_table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {table: int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]) for table in S24_TABLES}


def copy_database_read_only(source_db: Path, destination_db: Path) -> dict[str, Any]:
    if destination_db.exists():
        raise FileExistsError(f"Refusing to overwrite disposable DB: {destination_db}")
    source = sqlite3.connect(source_db.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    source.row_factory = sqlite3.Row
    source.execute("PRAGMA query_only=ON")
    target = sqlite3.connect(destination_db, timeout=30)
    try:
        source.backup(target, pages=512, sleep=0.01)
        target.row_factory = sqlite3.Row
        quick = target.execute("PRAGMA quick_check").fetchone()[0]
        fk = target.execute("PRAGMA foreign_key_check").fetchall()
        if quick != "ok" or fk:
            raise RuntimeError(f"Backup validation failed: quick_check={quick}, FK={len(fk)}")
        present = {row[0] for row in target.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        missing = REQUIRED_S24_TABLES - present
        if missing:
            raise RuntimeError(f"Source DB is missing S24 tables: {sorted(missing)}")
        schema_version = target.execute(
            "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'").fetchone()
        if schema_version is None or str(schema_version[0]) != str(SCHEMA_VERSION):
            raise RuntimeError(f"S24 schema_version is not {SCHEMA_VERSION}")
        initial_counts = s24_table_counts(target)
        if any(initial_counts.values()):
            raise RuntimeError(f"Expected empty S24 data tables before pilot, found: {initial_counts}")
        legacy = legacy_fingerprint(target)
        journal_mode = target.execute("PRAGMA journal_mode").fetchone()[0]
        target.commit()
        return {
            "quick_check": quick,
            "foreign_key_violations": len(fk),
            "s24_schema_version": schema_version[0],
            "s24_initial_data_counts": initial_counts,
            "legacy_object_count": len(legacy["objects"]),
            "legacy_fingerprint": legacy,
            "source_journal_mode": journal_mode,
        }
    finally:
        target.close()
        source.close()


def run_pilot(source_db: Path, source_json: Path, out_dir: Path,
              expected_source_sha256: str = EXPECTED_SOURCE_SHA256,
              expected_source_count: int = EXPECTED_SOURCE_RECORDS,
              enforce_reviewed_profile: bool = True) -> dict[str, Any]:
    source_db = source_db.resolve()
    source_json = source_json.resolve()
    out_dir = out_dir.resolve()
    if not source_db.is_file():
        raise FileNotFoundError(source_db)
    if not source_json.is_file():
        raise FileNotFoundError(source_json)
    if os.path.normcase(str(source_db)) == os.path.normcase(str(out_dir / "pyaterochka_pilot.sqlite3")):
        raise ValueError("Disposable DB path must differ from source DB")
    if out_dir.exists():
        raise FileExistsError(f"Refusing to reuse existing output directory: {out_dir}")

    started = time.monotonic()
    db_before = db_sidecar_state(source_db)
    source_preflight = validate_pyaterochka_source(
        source_json, expected_source_sha256, expected_source_count,
        enforce_reviewed_profile=enforce_reviewed_profile,
    )
    out_dir.mkdir(parents=True)
    db_out = out_dir / "pyaterochka_pilot.sqlite3"
    report_out = out_dir / "pyaterochka_pilot_report.json"
    db_snapshot = copy_database_read_only(source_db, db_out)

    conn = connect(str(db_out))
    try:
        before_legacy = db_snapshot["legacy_fingerprint"]
        expected_price_count = source_preflight["expected_price_observation_count"]
        expected_category_count = source_preflight["expected_category_observation_count"]
        expected_asset_count = source_preflight["expected_asset_observation_count"]

        conn.execute("BEGIN IMMEDIATE")
        try:
            first_result = ingest_one_source_bulk(
                conn,
                retailer=RETAILER,
                source_file_name=source_json.name,
                source_sha256=source_preflight["source_sha256"],
                expected_count=source_preflight["source_record_count"],
                jsonl_lines=canonical_lines(source_json, source_json.name, source_preflight["source_sha256"]),
                batch_size=2000,
            )
            conn.execute(
                "UPDATE retailer_catalog_imports SET source_size_bytes=?,source_mtime_utc=? "
                "WHERE retailer_key=? AND source_sha256=?",
                (source_preflight["source_size_bytes"], source_preflight["source_mtime_utc"],
                 RETAILER, source_preflight["source_sha256"]),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        # Re-run the same retailer+hash through the production storage idempotency path.
        conn.execute("BEGIN IMMEDIATE")
        try:
            repeat_result = ingest_one_source_bulk(
                conn,
                retailer=RETAILER,
                source_file_name=source_json.name,
                source_sha256=source_preflight["source_sha256"],
                expected_count=source_preflight["source_record_count"],
                jsonl_lines=iter(()),
                batch_size=2000,
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        counts = database_counts(conn)
        pyaterochka_products = int(conn.execute(
            "SELECT COUNT(*) FROM retailer_catalog_products WHERE retailer_key='5ka'").fetchone()[0])
        pyaterochka_observations = int(conn.execute(
            "SELECT COUNT(*) FROM retailer_product_observations WHERE retailer_key='5ka'").fetchone()[0])
        pyaterochka_identity = [dict(row) for row in conn.execute(
            "SELECT identity_status,COUNT(*) AS records FROM retailer_product_observations "
            "WHERE retailer_key='5ka' GROUP BY identity_status ORDER BY identity_status").fetchall()]
        pyaterochka_prices = int(conn.execute(
            "SELECT COUNT(*) FROM retailer_product_price_observations p "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='5ka'").fetchone()[0])
        pyaterochka_categories = int(conn.execute(
            "SELECT COUNT(*) FROM retailer_product_category_observations c "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='5ka'").fetchone()[0])
        pyaterochka_assets = int(conn.execute(
            "SELECT COUNT(*) FROM retailer_product_asset_observations a "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='5ka'").fetchone()[0])
        price_by_field = [dict(row) for row in conn.execute(
            "SELECT p.field_name,p.value_state,COUNT(*) AS records "
            "FROM retailer_product_price_observations p JOIN retailer_product_observations o USING(observation_id) "
            "WHERE o.retailer_key='5ka' GROUP BY p.field_name,p.value_state ORDER BY p.field_name,p.value_state").fetchall()]
        category_by_field = [dict(row) for row in conn.execute(
            "SELECT c.source_field,COUNT(*) AS records FROM retailer_product_category_observations c "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='5ka' "
            "GROUP BY c.source_field ORDER BY c.source_field").fetchall()]
        assets_by_class = [dict(row) for row in conn.execute(
            "SELECT a.url_classification,COUNT(*) AS records FROM retailer_product_asset_observations a "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='5ka' "
            "GROUP BY a.url_classification ORDER BY a.url_classification").fetchall()]

        after_legacy = legacy_fingerprint(conn)
        after_db_source = db_sidecar_state(source_db)
        source_after = source_file_state(source_json)
        if source_after["sha256"] != source_preflight["source_sha256"]:
            raise RuntimeError("Pyaterochka source file changed during the pilot")
        if db_sidecar_state(source_db) != db_before:
            raise RuntimeError("Source application database or WAL changed during the pilot")
        if after_legacy != before_legacy:
            raise AssertionError("Legacy schema/objects/row counts changed in disposable DB")
        if first_result.get("inserted_observations") != expected_source_count:
            raise AssertionError("First import did not insert the full Pyaterochka record count")
        if repeat_result.get("skipped_existing_import") is not True or repeat_result.get("inserted_observations") != 0:
            raise AssertionError("Repeat import was not an idempotent no-op")
        if pyaterochka_products != expected_source_count or pyaterochka_observations != expected_source_count:
            raise AssertionError("Pyaterochka product/observation counts differ from source")
        if pyaterochka_prices != expected_price_count:
            raise AssertionError(f"Pyaterochka price observation count mismatch: {pyaterochka_prices} != {expected_price_count}")
        if pyaterochka_categories != expected_category_count:
            raise AssertionError(f"Pyaterochka category observation count mismatch: {pyaterochka_categories} != {expected_category_count}")
        if pyaterochka_assets != expected_asset_count:
            raise AssertionError(f"Pyaterochka asset observation count mismatch: {pyaterochka_assets} != {expected_asset_count}")
        if first_result.get("resolved_identity_records") != expected_source_count:
            raise AssertionError("Not all Pyaterochka identities were resolved")
        if first_result.get("pending_identity_records") != 0 or first_result.get("identity_candidates") != 0:
            raise AssertionError("Unexpected pending identities/candidates in Pyaterochka pilot")

        quick = conn.execute("PRAGMA quick_check").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if quick != "ok" or fk:
            raise AssertionError(f"Post-load SQLite check failed: {quick}, FK={len(fk)}")

        report = {
            "contract": "catalog-desk.s24-pyaterochka-pilot-report",
            "schema_version": 1,
            "mode": "disposable_copy_pilot_only",
            "production_database_modified": False,
            "production_database_accessed_read_only": True,
            "source_json_modified": False,
            "source_db": str(source_db),
            "source_db_fingerprint_before_after": [db_before, after_db_source],
            "source_snapshot_db": str(db_out),
            "source_db_snapshot": {k: v for k, v in db_snapshot.items() if k != "legacy_fingerprint"},
            "source_file": source_preflight,
            "source_file_unchanged_after_pilot": True,
            "retailer": RETAILER,
            "first_import": first_result,
            "repeat_import": repeat_result,
            "pyaterochka_counts": {
                "confirmed_products": pyaterochka_products,
                "observations": pyaterochka_observations,
                "resolved_identity_records": sum(r["records"] for r in pyaterochka_identity if r["identity_status"] == "resolved"),
                "identity_status": pyaterochka_identity,
                "price_observations": pyaterochka_prices,
                "expected_price_observations": expected_price_count,
                "price_by_field_and_state": price_by_field,
                "category_observations": pyaterochka_categories,
                "expected_category_observations": expected_category_count,
                "category_by_source_field": category_by_field,
                "asset_observations": pyaterochka_assets,
                "expected_asset_observations": expected_asset_count,
                "assets_by_classification": assets_by_class,
            },
            "database_counts": counts,
            "legacy_objects_and_row_counts_unchanged": True,
            "legacy_object_count": len(before_legacy["objects"]),
            "legacy_fingerprint_sha256_before_after": [
                legacy_fingerprint_sha256(before_legacy), legacy_fingerprint_sha256(after_legacy)
            ],
            "legacy_table_row_counts": legacy_table_row_counts(after_legacy),
            "sqlite_quick_check": quick,
            "foreign_key_violations": len(fk),
            "idempotency_noop_confirmed": True,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
        report_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report
    except Exception:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        conn.close()
        for suffix in ("", "-journal", "-wal", "-shm"):
            candidate = Path(str(db_out) + suffix)
            if candidate.exists():
                candidate.unlink()
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", required=True, type=Path)
    parser.add_argument("--source-json", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path,
                        help="New disposable output directory; must not exist")
    args = parser.parse_args()
    try:
        # The approved snapshot baseline is deliberately pinned in this runner.
        report = run_pilot(args.source_db, args.source_json, args.out_dir)
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print("Retailer:", report["retailer"])
    print("Source records:", report["source_file"]["source_record_count"])
    print("Confirmed products:", report["pyaterochka_counts"]["confirmed_products"])
    print("Observations:", report["pyaterochka_counts"]["observations"])
    print("Price observations:", report["pyaterochka_counts"]["price_observations"])
    print("Category observations:", report["pyaterochka_counts"]["category_observations"])
    print("Asset observations:", report["pyaterochka_counts"]["asset_observations"])
    print("Repeat import no-op:", report["idempotency_noop_confirmed"])
    print("Legacy unchanged:", report["legacy_objects_and_row_counts_unchanged"])
    print("Integrity:", report["sqlite_quick_check"], "FK:", report["foreign_key_violations"])
    print("Elapsed seconds:", report["elapsed_seconds"])
    print("DISPOSABLE_DB=" + str(args.out_dir / "pyaterochka_pilot.sqlite3"))
    print("REPORT=" + str(args.out_dir / "pyaterochka_pilot_report.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
