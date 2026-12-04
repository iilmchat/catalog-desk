"""Validated Dixy detail-enrichment stream storage for S24 schema v4.
Source validation remains compatible with historical schemas v2 and v3.

This module never locates or opens the production database. Callers provide an
already-open SQLite connection and own any database-copy / transaction policy.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .schema_v1 import SCHEMA_VERSION, DETAIL_SCHEMA_VERSION, utc_now

RETAILER = "dixy"
EXPECTED_SOURCE_SHA256 = "f9eaed39ecc91eb3dadd2ee203bfa5482b4f52dba5d00355bbb7c923509a85ab"
EXPECTED_SOURCE_RECORDS = 8427

RICH_FIELD_KEYS = frozenset({
    "name", "description", "brand", "sku", "price", "price_currency",
    "breadcrumbs", "rating", "reviews_count", "stores_count",
})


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


def _load_source(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig") as stream:
        records = json.load(stream)
    if not isinstance(records, list):
        raise ValueError("Dixy detail source root must be a JSON array")
    if not all(isinstance(record, dict) for record in records):
        raise ValueError("Every Dixy detail source array item must be an object")
    return records


def _parse_scraped_at(value: Any, index: int) -> tuple[str, str]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or invalid scraped_at at Dixy detail source index {index}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"Invalid scraped_at at Dixy detail source index {index}") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return value, parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _validate_source_record(record: dict[str, Any], index: int) -> tuple[str, str, str]:
    if record.get("retailer") != RETAILER:
        raise ValueError(
            f"Unexpected Dixy detail retailer at source index {index}: "
            f"{record.get('retailer')!r}"
        )
    external_id = record.get("product_id")
    if not isinstance(external_id, str) or not external_id.strip():
        raise ValueError(
            f"Dixy detail product_id must be a non-empty string at source index {index}"
        )
    url = record.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f"Missing Dixy detail product URL at source index {index}")
    parsed_url = urlsplit(url)
    if parsed_url.scheme != "https" or parsed_url.hostname != "dixy.ru":
        raise ValueError(
            f"Unexpected Dixy detail product URL host/scheme at source index {index}"
        )
    scraped_raw, scraped_utc = _parse_scraped_at(record.get("scraped_at"), index)
    return external_id, url, scraped_utc


def validate_dixy_detail_source(
    path: Path,
    conn: sqlite3.Connection,
    expected_sha256: str | None = EXPECTED_SOURCE_SHA256,
    expected_count: int | None = EXPECTED_SOURCE_RECORDS,
) -> dict[str, Any]:
    """Validate a pinned detail snapshot and an exact join to existing Dixy products."""
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    before = source_file_state(path)
    if expected_sha256 and before["sha256"] != expected_sha256.lower():
        raise ValueError("Dixy detail source SHA-256 differs from the approved snapshot")

    schema_row = conn.execute(
        "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
    ).fetchone()
    if schema_row is None or int(schema_row[0]) not in {
        2, DETAIL_SCHEMA_VERSION, SCHEMA_VERSION
    }:
        raise RuntimeError("Dixy detail validation requires an installed S24 schema v2, v3 or v4")

    product_rows = conn.execute(
        "SELECT catalog_product_id,external_product_id FROM retailer_catalog_products "
        "WHERE retailer_key=?",
        (RETAILER,),
    ).fetchall()
    catalog_by_external_id: dict[str, int] = {}
    for row in product_rows:
        external_id = str(row["external_product_id"])
        if external_id in catalog_by_external_id:
            raise RuntimeError(f"Duplicate confirmed Dixy catalogue identity: {external_id}")
        catalog_by_external_id[external_id] = int(row["catalog_product_id"])

    records = _load_source(path)
    if expected_count is not None and len(records) != expected_count:
        raise ValueError(f"Expected {expected_count} Dixy detail rows, found {len(records)}")

    seen_ids: set[str] = set()
    enriched = 0
    identity_only = 0
    field_presence: dict[str, int] = {field: 0 for field in sorted(RICH_FIELD_KEYS)}
    for index, record in enumerate(records):
        external_id, _, _ = _validate_source_record(record, index)
        if external_id in seen_ids:
            raise ValueError(f"Duplicate Dixy detail product_id {external_id!r} at source index {index}")
        seen_ids.add(external_id)
        if external_id not in catalog_by_external_id:
            raise ValueError(
                f"Dixy detail product_id has no exact confirmed catalogue match at "
                f"source index {index}: {external_id!r}"
            )
        for field in RICH_FIELD_KEYS:
            if field in record:
                field_presence[field] += 1
        if any(field in record for field in RICH_FIELD_KEYS):
            enriched += 1
        else:
            identity_only += 1

    unknown_catalog_ids = sorted(set(catalog_by_external_id) - seen_ids)
    if unknown_catalog_ids:
        raise ValueError(
            f"Dixy detail snapshot omits {len(unknown_catalog_ids)} confirmed catalogue IDs"
        )

    after = source_file_state(path)
    if before != after:
        raise RuntimeError("Dixy detail source changed during validation")

    return {
        "source_file": path.name,
        "source_path": str(path),
        "source_sha256": before["sha256"],
        "source_size_bytes": before["size_bytes"],
        "source_mtime_ns": before["mtime_ns"],
        "source_mtime_utc": before["mtime_utc"],
        "source_record_count": len(records),
        "matched_catalog_products": len(seen_ids),
        "enriched_record_count": enriched,
        "identity_only_record_count": identity_only,
        "field_presence_counts": field_presence,
        "source_file_state": before,
    }


def import_dixy_detail_snapshot(
    conn: sqlite3.Connection,
    source_path: Path,
    *,
    expected_sha256: str | None = EXPECTED_SOURCE_SHA256,
    expected_count: int | None = EXPECTED_SOURCE_RECORDS,
    imported_at_utc: str | None = None,
) -> dict[str, Any]:
    """Import a Dixy detail snapshot as immutable rows; never creates products."""
    source_path = source_path.resolve()
    if not conn.in_transaction:
        raise RuntimeError("Dixy detail import must run inside a caller-owned transaction")
    schema_row = conn.execute(
        "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
    ).fetchone()
    if schema_row is None or int(schema_row[0]) != SCHEMA_VERSION:
        raise RuntimeError(f"Dixy detail import requires S24 schema v{SCHEMA_VERSION}")

    validation = validate_dixy_detail_source(
        source_path, conn, expected_sha256=expected_sha256, expected_count=expected_count
    )
    digest = validation["source_sha256"]
    expected = int(validation["source_record_count"])

    existing = conn.execute(
        "SELECT detail_import_id,source_record_count,committed_record_count,"
        "enriched_record_count,identity_only_record_count,import_status "
        "FROM retailer_product_detail_imports WHERE retailer_key=? AND source_sha256=?",
        (RETAILER, digest),
    ).fetchone()
    if existing is not None:
        stored_count = int(conn.execute(
            "SELECT COUNT(*) FROM retailer_product_detail_observations WHERE detail_import_id=?",
            (int(existing["detail_import_id"]),),
        ).fetchone()[0])
        if (
            existing["import_status"] != "committed"
            or int(existing["source_record_count"]) != expected
            or int(existing["committed_record_count"]) != expected
            or stored_count != expected
            or int(existing["enriched_record_count"]) != validation["enriched_record_count"]
            or int(existing["identity_only_record_count"]) != validation["identity_only_record_count"]
        ):
            raise sqlite3.IntegrityError(
                "Existing Dixy detail import is incomplete or inconsistent; refusing retry"
            )
        return {
            "retailer": RETAILER,
            "detail_import_id": int(existing["detail_import_id"]),
            "source_records": expected,
            "enriched_records": int(existing["enriched_record_count"]),
            "identity_only_records": int(existing["identity_only_record_count"]),
            "inserted_detail_observations": 0,
            "skipped_existing_import": True,
        }

    records = _load_source(source_path)
    if source_file_state(source_path) != validation["source_file_state"]:
        raise RuntimeError("Dixy detail source changed after preflight")

    products = {
        str(row["external_product_id"]): int(row["catalog_product_id"])
        for row in conn.execute(
            "SELECT catalog_product_id,external_product_id "
            "FROM retailer_catalog_products WHERE retailer_key=?",
            (RETAILER,),
        ).fetchall()
    }

    now = imported_at_utc or utc_now()
    savepoint = "s24_dixy_detail_import"
    conn.execute(f"SAVEPOINT {savepoint}")
    try:
        cursor = conn.execute(
            """
            INSERT INTO retailer_product_detail_imports(
                retailer_key,source_file_name,source_sha256,source_size_bytes,
                source_mtime_ns,source_mtime_utc,imported_at_utc,source_record_count,
                import_status
            ) VALUES(?,?,?,?,?,?,?,?, 'staged')
            """,
            (
                RETAILER, source_path.name, digest, validation["source_size_bytes"],
                validation["source_mtime_ns"], validation["source_mtime_utc"], now, expected,
            ),
        )
        detail_import_id = int(cursor.lastrowid)

        insert_rows = []
        enriched = 0
        identity_only = 0
        for index, record in enumerate(records):
            external_id, source_url, scraped_utc = _validate_source_record(record, index)
            if external_id not in products:
                raise ValueError(
                    f"Dixy detail exact catalogue match disappeared at source index {index}"
                )
            state = "enriched" if any(field in record for field in RICH_FIELD_KEYS) else "identity_only"
            enriched += state == "enriched"
            identity_only += state == "identity_only"
            raw_scraped = record["scraped_at"]
            insert_rows.append((
                detail_import_id, index, RETAILER, products[external_id],
                external_id, "string",
                json.dumps(external_id, ensure_ascii=False, separators=(",", ":")),
                source_url, raw_scraped, scraped_utc, "valid", state,
                json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
                now,
            ))

        conn.executemany(
            """
            INSERT INTO retailer_product_detail_observations(
                detail_import_id,source_record_index,retailer_key,catalog_product_id,
                source_external_product_id,source_external_id_type,
                source_external_id_raw_json,source_product_url,scraped_at_raw,
                scraped_at_utc,scraped_at_status,detail_record_state,raw_record_json,
                created_at_utc
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            insert_rows,
        )
        if source_file_state(source_path) != validation["source_file_state"]:
            raise RuntimeError("Dixy detail source changed during import")

        updated = conn.execute(
            """
            UPDATE retailer_product_detail_imports
            SET committed_record_count=?,enriched_record_count=?,
                identity_only_record_count=?,import_status='committed'
            WHERE detail_import_id=? AND import_status='staged'
            """,
            (len(insert_rows), enriched, identity_only, detail_import_id),
        )
        if updated.rowcount != 1:
            raise RuntimeError("Could not commit Dixy detail import metadata")
        conn.execute(f"RELEASE SAVEPOINT {savepoint}")
        return {
            "retailer": RETAILER,
            "detail_import_id": detail_import_id,
            "source_records": len(insert_rows),
            "enriched_records": enriched,
            "identity_only_records": identity_only,
            "inserted_detail_observations": len(insert_rows),
            "skipped_existing_import": False,
        }
    except Exception:
        try:
            conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
        except sqlite3.Error:
            pass
        raise
