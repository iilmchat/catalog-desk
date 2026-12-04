"""Disposable-database pilot for the Dixy detail-enrichment stream.

The supplied source SQLite database is opened read-only and copied with the
SQLite Backup API. Schema migration and detail import run only on the new copy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s24.dixy_details_v1 import (  # noqa: E402
    EXPECTED_SOURCE_RECORDS,
    EXPECTED_SOURCE_SHA256,
    import_dixy_detail_snapshot,
    source_file_state,
    validate_dixy_detail_source,
)
from s24.schema_v1 import (  # noqa: E402
    SCHEMA_VERSION, DETAIL_SCHEMA_VERSION, apply_schema,
)

BASE_S24_TABLES = (
    "retailer_catalog_imports",
    "retailer_catalog_products",
    "retailer_product_observations",
    "retailer_product_identity_candidates",
    "retailer_identity_resolution_events",
    "retailer_product_price_observations",
    "retailer_product_category_observations",
    "retailer_product_asset_observations",
)
REQUIRED_S24_TABLES = set(BASE_S24_TABLES) | {"retailer_catalog_meta"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def database_sidecar_state(path: Path) -> dict[str, str | None]:
    wal = Path(str(path) + "-wal")
    return {
        "database_sha256": sha256_file(path),
        "wal_sha256": sha256_file(wal) if wal.is_file() else None,
    }


def readonly_connection(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA foreign_keys=ON")
    if int(conn.execute("PRAGMA query_only").fetchone()[0]) != 1:
        conn.close()
        raise RuntimeError("Could not enable query_only on source database")
    return conn


def copy_database_read_only(source: Path, destination: Path) -> dict[str, Any]:
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite disposable database: {destination}")
    source_conn = readonly_connection(source)
    target_conn = sqlite3.connect(destination, timeout=30)
    target_conn.row_factory = sqlite3.Row
    try:
        source_conn.backup(target_conn, pages=512, sleep=0.01)
        quick = str(target_conn.execute("PRAGMA quick_check").fetchone()[0])
        violations = target_conn.execute("PRAGMA foreign_key_check").fetchall()
        if quick != "ok" or violations:
            raise RuntimeError(
                f"Disposable backup integrity failed: quick_check={quick}, FK={len(violations)}"
            )
        present = {
            str(row[0]) for row in target_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        missing = REQUIRED_S24_TABLES - present
        if missing:
            raise RuntimeError(f"Source DB is missing S24 tables: {sorted(missing)}")
        version_row = target_conn.execute(
            "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
        ).fetchone()
        if version_row is None or str(version_row[0]) not in {
            "2", str(DETAIL_SCHEMA_VERSION), str(SCHEMA_VERSION)
        }:
            raise RuntimeError(
                f"Expected source S24 schema v2, v{DETAIL_SCHEMA_VERSION} or v{SCHEMA_VERSION}, got "
                f"{None if version_row is None else version_row[0]}"
            )
        target_conn.commit()
        return {
            "quick_check": quick,
            "foreign_key_violations": len(violations),
            "source_schema_version": str(version_row[0]),
        }
    finally:
        target_conn.close()
        source_conn.close()


def base_s24_counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        table: int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
        for table in BASE_S24_TABLES
    }


def legacy_fingerprint(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master "
        "WHERE type IN ('table','index','trigger','view') "
        "AND name NOT LIKE 'sqlite_%' AND tbl_name NOT LIKE 'retailer_%' "
        "ORDER BY type,name"
    ).fetchall()
    objects = []
    for row in rows:
        item = {
            "type": row["type"], "name": row["name"],
            "tbl_name": row["tbl_name"], "sql": row["sql"],
        }
        if row["type"] == "table":
            quoted = '"' + str(row["name"]).replace('"', '""') + '"'
            item["row_count"] = int(
                conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
            )
        objects.append(item)
    return {"objects": objects}


def fingerprint_sha256(value: dict[str, Any]) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def run_pilot(
    source_db: Path,
    detail_json: Path,
    out_dir: Path,
    expected_source_sha256: str | None = EXPECTED_SOURCE_SHA256,
    expected_source_count: int | None = EXPECTED_SOURCE_RECORDS,
) -> dict[str, Any]:
    source_db = source_db.resolve()
    detail_json = detail_json.resolve()
    out_dir = out_dir.resolve()
    if not source_db.is_file() or not detail_json.is_file():
        raise FileNotFoundError(source_db if not source_db.is_file() else detail_json)
    if out_dir.exists():
        raise FileExistsError(f"Refusing to reuse existing output directory: {out_dir}")
    if os_path_equal(source_db, out_dir / "dixy_detail_pilot.sqlite3"):
        raise ValueError("Disposable DB path must differ from source DB")

    started = time.monotonic()
    source_db_before = database_sidecar_state(source_db)
    detail_source_before = source_file_state(detail_json)

    source_conn = readonly_connection(source_db)
    try:
        source_schema = validate_dixy_detail_source(
            detail_json, source_conn,
            expected_sha256=expected_source_sha256,
            expected_count=expected_source_count,
        )
        baseline_s24 = base_s24_counts(source_conn)
        baseline_legacy = legacy_fingerprint(source_conn)
        baseline_legacy_hash = fingerprint_sha256(baseline_legacy)
    finally:
        source_conn.close()

    if source_file_state(detail_json) != detail_source_before:
        raise RuntimeError("Dixy detail file changed during preflight")
    if database_sidecar_state(source_db) != source_db_before:
        raise RuntimeError("Source SQLite DB/WAL changed during read-only preflight")

    out_dir.mkdir(parents=True)
    db_out = out_dir / "dixy_detail_pilot.sqlite3"
    report_out = out_dir / "dixy_detail_pilot_report.json"
    backup_report = copy_database_read_only(source_db, db_out)

    conn = sqlite3.connect(db_out, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        schema_changed = apply_schema(conn)
        schema_version = str(conn.execute(
            "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
        ).fetchone()[0])
        if schema_version != str(SCHEMA_VERSION):
            raise RuntimeError(f"Expected disposable schema v{SCHEMA_VERSION}, got {schema_version}")

        after_migration_s24 = base_s24_counts(conn)
        if after_migration_s24 != baseline_s24:
            raise RuntimeError("S24 catalogue data counts changed during additive schema migration")

        conn.execute("BEGIN IMMEDIATE")
        try:
            first_import = import_dixy_detail_snapshot(
                conn, detail_json,
                expected_sha256=expected_source_sha256,
                expected_count=expected_source_count,
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        conn.execute("BEGIN IMMEDIATE")
        try:
            repeat_import = import_dixy_detail_snapshot(
                conn, detail_json,
                expected_sha256=expected_source_sha256,
                expected_count=expected_source_count,
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        import_row = conn.execute(
            """
            SELECT detail_import_id,source_file_name,source_sha256,source_record_count,
                   committed_record_count,enriched_record_count,identity_only_record_count,
                   import_status,imported_at_utc
            FROM retailer_product_detail_imports
            WHERE retailer_key='dixy' AND source_sha256=?
            """,
            (source_schema["source_sha256"],),
        ).fetchone()
        if import_row is None:
            raise RuntimeError("Committed Dixy detail import metadata not found")

        total_rows = int(conn.execute(
            "SELECT COUNT(*) FROM retailer_product_detail_observations"
        ).fetchone()[0])
        rows_by_state = {
            str(row["detail_record_state"]): int(row["records"])
            for row in conn.execute(
                "SELECT detail_record_state,COUNT(*) AS records "
                "FROM retailer_product_detail_observations GROUP BY detail_record_state"
            ).fetchall()
        }
        distinct_products = int(conn.execute(
            "SELECT COUNT(DISTINCT catalog_product_id) "
            "FROM retailer_product_detail_observations"
        ).fetchone()[0])
        base_after = base_s24_counts(conn)
        legacy_after = legacy_fingerprint(conn)
        legacy_after_hash = fingerprint_sha256(legacy_after)
        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        quick_check = str(conn.execute("PRAGMA quick_check").fetchone()[0])

        if total_rows != expected_source_count:
            raise RuntimeError(f"Expected {expected_source_count} detail rows, found {total_rows}")
        expected_states = {
            "enriched": int(source_schema["enriched_record_count"]),
            "identity_only": int(source_schema["identity_only_record_count"]),
        }
        if rows_by_state != expected_states:
            raise RuntimeError(
                f"Unexpected detail record states: expected {expected_states}, found {rows_by_state}"
            )
        if distinct_products != expected_source_count:
            raise RuntimeError(f"Expected {expected_source_count} distinct products, found {distinct_products}")
        if base_after != baseline_s24:
            raise RuntimeError("Existing S24 catalogue tables changed during detail import")
        if legacy_after_hash != baseline_legacy_hash:
            raise RuntimeError("Legacy objects or row counts changed during detail import")
        if fk_violations:
            raise RuntimeError(f"Foreign-key violations after detail import: {len(fk_violations)}")
        if quick_check != "ok":
            raise RuntimeError(f"SQLite quick_check failed: {quick_check}")
    finally:
        conn.close()

    source_db_after = database_sidecar_state(source_db)
    detail_source_after = source_file_state(detail_json)
    if source_db_after != source_db_before:
        raise RuntimeError("Production/source SQLite DB or WAL changed during disposable pilot")
    if detail_source_after != detail_source_before:
        raise RuntimeError("Dixy detail source file changed during disposable pilot")

    report = {
        "source_database": str(source_db),
        "production_database_modified": False,
        "source_database_fingerprint_before_after": [source_db_before, source_db_after],
        "source_database_unchanged": source_db_before == source_db_after,
        "source_file": source_schema,
        "source_file_state_before_after": [detail_source_before, detail_source_after],
        "source_file_unchanged": detail_source_before == detail_source_after,
        "backup": backup_report,
        "disposable_database": str(db_out),
        "disposable_schema_version": schema_version,
        "schema_migration_applied": schema_changed,
        "baseline_s24_counts": baseline_s24,
        "s24_counts_after_migration": after_migration_s24,
        "s24_counts_after_detail_import": base_after,
        "first_import": first_import,
        "repeat_import": repeat_import,
        "idempotency_noop_confirmed": bool(
            repeat_import["skipped_existing_import"]
            and repeat_import["inserted_detail_observations"] == 0
        ),
        "detail_import": dict(import_row),
        "detail_observation_count": total_rows,
        "detail_observations_by_state": rows_by_state,
        "distinct_catalog_products": distinct_products,
        "legacy_fingerprint_sha256_before_after": [
            baseline_legacy_hash, legacy_after_hash
        ],
        "legacy_objects_and_row_counts_unchanged": baseline_legacy_hash == legacy_after_hash,
        "foreign_key_violations": len(fk_violations),
        "sqlite_quick_check": quick_check,
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }
    report["report_path"] = str(report_out)
    report["pilot_passed"] = all((
        report["source_database_unchanged"],
        report["source_file_unchanged"],
        report["idempotency_noop_confirmed"],
        report["legacy_objects_and_row_counts_unchanged"],
        report["foreign_key_violations"] == 0,
        report["sqlite_quick_check"] == "ok",
    ))
    report_out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if not report["pilot_passed"]:
        raise RuntimeError("Dixy detail pilot acceptance checks failed")
    return report


def os_path_equal(left: Path, right: Path) -> bool:
    import os
    return os.path.normcase(str(left)) == os.path.normcase(str(right))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", required=True, type=Path)
    parser.add_argument("--detail-json", required=True, type=Path)
    parser.add_argument(
        "--out-dir", required=True, type=Path,
        help="New disposable output directory; must not exist",
    )
    parser.add_argument("--expected-source-sha256", default=EXPECTED_SOURCE_SHA256)
    parser.add_argument("--expected-source-count", type=int, default=EXPECTED_SOURCE_RECORDS)
    args = parser.parse_args()
    try:
        report = run_pilot(
            args.source_db, args.detail_json, args.out_dir,
            args.expected_source_sha256, args.expected_source_count,
        )
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    print("Retailer: dixy")
    print("Detail source rows:", report["source_file"]["source_record_count"])
    print("Matched confirmed products:", report["distinct_catalog_products"])
    print("Enriched detail records:", report["detail_observations_by_state"].get("enriched", 0))
    print("Identity/URL/timestamp-only records:", report["detail_observations_by_state"].get("identity_only", 0))
    print("Schema migration applied to disposable DB:", report["schema_migration_applied"])
    print("Repeat import no-op:", report["idempotency_noop_confirmed"])
    print("Legacy unchanged:", report["legacy_objects_and_row_counts_unchanged"])
    print("Source DB unchanged:", report["source_database_unchanged"])
    print("Source JSON unchanged:", report["source_file_unchanged"])
    print("Integrity:", report["sqlite_quick_check"], "FK:", report["foreign_key_violations"])
    print("PILOT=PASS")
    print("DISPOSABLE_DB=" + report["disposable_database"])
    print("REPORT=" + report["report_path"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
