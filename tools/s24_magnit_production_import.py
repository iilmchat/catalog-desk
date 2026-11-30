#!/usr/bin/env python3
"""Guarded Magnit-only S24 production import for an existing six-retailer database.

This workflow intentionally does not read or validate any of the six previously
imported retailer JSON files. It verifies their committed SQLite journal entries
and stored row counts against the reviewed manifests, backs up the complete DB via
SQLite Backup API, and imports only magnit_products.json in one transaction.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s24.schema_v1 import SCHEMA_VERSION  # noqa: E402
from s24.storage_v1 import database_counts, ingest_one_source_bulk  # noqa: E402
from tools import s24_production_import as common_import  # noqa: E402

MAGNIT_RETAILER_KEY = "magnit"
MAGNIT_SOURCE_FILE = "magnit_products.json"
REQUIRED_LEGACY_OBJECTS = 24
EXPECTED_MAGNIT_OUTCOME = common_import.EXPECTED_SOURCE_OUTCOMES[MAGNIT_RETAILER_KEY]
EXPECTED_TOTAL_SEVEN_SOURCE_COUNTS = {
    "retailer_catalog_imports": 7,
    "retailer_catalog_products": 174000,
    "retailer_product_observations": 180884,
    "retailer_product_identity_candidates": 6593,
    "retailer_identity_resolution_events": 0,
    "retailer_product_price_observations": 809935,
    "retailer_product_category_observations": 324760,
    "retailer_product_asset_observations": 180884,
}
BASELINE_SLUGS = ("auchan", "globus", "dixy", "chizhik", "perekrestok", "pyaterochka")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_magnit_module():
    return importlib.import_module("tools.s24_magnit_pilot")


def _six_retailer_manifest() -> dict[str, dict[str, Any]]:
    """Read approved hashes/counts from code manifests; never opens source JSON."""
    result: dict[str, dict[str, Any]] = {}
    specs = {item["slug"]: item for item in common_import.SOURCES}
    for slug in BASELINE_SLUGS:
        spec = specs[slug]
        module = importlib.import_module(spec["module"])
        outcome = common_import.EXPECTED_SOURCE_OUTCOMES[slug]
        result[spec["retailer_key"]] = {
            "slug": slug,
            "retailer_key": spec["retailer_key"],
            "source_file_name": spec["file"],
            "source_sha256": module.EXPECTED_SOURCE_SHA256,
            "source_record_count": int(module.EXPECTED_SOURCE_RECORDS),
            "products": int(outcome["resolved"]),
            "observations": int(outcome["records"]),
            "resolved": int(outcome["resolved"]),
            "pending": int(outcome["pending"]),
            "invalid": int(outcome["invalid"]),
            "prices": int(outcome["prices"]),
            "categories": int(outcome["categories"]),
            "assets": int(outcome["assets"]),
            "candidates": int(outcome["candidates"]),
        }
    return result


def _table_count(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    return int(conn.execute(sql, params).fetchone()[0])


def _magnit_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        "imports": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_catalog_imports WHERE retailer_key='magnit'"
        ),
        "products": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_catalog_products WHERE retailer_key='magnit'"
        ),
        "observations": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_product_observations WHERE retailer_key='magnit'"
        ),
        "candidates": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_product_identity_candidates c "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='magnit'"
        ),
        "prices": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_product_price_observations p "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='magnit'"
        ),
        "categories": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_product_category_observations c "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='magnit'"
        ),
        "assets": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_product_asset_observations a "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key='magnit'"
        ),
        "resolution_events": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_identity_resolution_events WHERE retailer_key='magnit'"
        ),
    }


def _verify_six_retailer_baseline(
    conn: sqlite3.Connection,
    *,
    allow_magnit: bool = False,
) -> dict[str, Any]:
    """Verify the six existing imports without consulting their original JSON files."""
    manifest = _six_retailer_manifest()
    expected_keys = set(manifest)
    import_rows = conn.execute(
        "SELECT retailer_key,source_file_name,source_sha256,source_record_count,"
        "committed_record_count,import_status FROM retailer_catalog_imports "
        "ORDER BY retailer_key"
    ).fetchall()
    expected_journals = {
        (
            item["retailer_key"], item["source_file_name"], item["source_sha256"],
            item["source_record_count"], item["source_record_count"], "committed",
        )
        for item in manifest.values()
    }
    actual_six_journals = {
        (
            str(row["retailer_key"]), str(row["source_file_name"]), str(row["source_sha256"]),
            int(row["source_record_count"]), int(row["committed_record_count"]),
            str(row["import_status"]),
        )
        for row in import_rows if str(row["retailer_key"]) in expected_keys
    }
    if actual_six_journals != expected_journals or len(actual_six_journals) != 6:
        raise RuntimeError(
            "Six-retailer import journal differs from the approved snapshots: "
            f"expected={sorted(expected_journals)}, actual={sorted(actual_six_journals)}"
        )

    journal_keys = {str(row["retailer_key"]) for row in import_rows}
    allowed_journal_keys = expected_keys | ({MAGNIT_RETAILER_KEY} if allow_magnit else set())
    if journal_keys != allowed_journal_keys:
        raise RuntimeError(
            f"Unexpected S24 import journal retailers: expected={sorted(allowed_journal_keys)}, "
            f"actual={sorted(journal_keys)}"
        )

    per_retailer: dict[str, Any] = {}
    for retailer, expected in manifest.items():
        products = _table_count(
            conn, "SELECT COUNT(*) FROM retailer_catalog_products WHERE retailer_key=?", (retailer,)
        )
        observations = _table_count(
            conn, "SELECT COUNT(*) FROM retailer_product_observations WHERE retailer_key=?", (retailer,)
        )
        status_rows = conn.execute(
            "SELECT identity_status,COUNT(*) AS n FROM retailer_product_observations "
            "WHERE retailer_key=? GROUP BY identity_status", (retailer,)
        ).fetchall()
        statuses = {str(row["identity_status"]): int(row["n"]) for row in status_rows}
        expected_statuses = {
            key: value for key, value in {
                "resolved": expected["resolved"],
                "pending": expected["pending"],
                "invalid": expected["invalid"],
            }.items() if value
        }
        prices = _table_count(
            conn,
            "SELECT COUNT(*) FROM retailer_product_price_observations p "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key=?",
            (retailer,),
        )
        categories = _table_count(
            conn,
            "SELECT COUNT(*) FROM retailer_product_category_observations c "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key=?",
            (retailer,),
        )
        assets = _table_count(
            conn,
            "SELECT COUNT(*) FROM retailer_product_asset_observations a "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key=?",
            (retailer,),
        )
        candidates = _table_count(
            conn,
            "SELECT COUNT(*) FROM retailer_product_identity_candidates c "
            "JOIN retailer_product_observations o USING(observation_id) WHERE o.retailer_key=?",
            (retailer,),
        )
        actual = {
            "products": products, "observations": observations, "identity_status": statuses,
            "prices": prices, "categories": categories, "assets": assets, "candidates": candidates,
        }
        wanted = {
            "products": expected["products"], "observations": expected["observations"],
            "identity_status": expected_statuses, "prices": expected["prices"],
            "categories": expected["categories"], "assets": expected["assets"],
            "candidates": expected["candidates"],
        }
        if actual != wanted:
            raise RuntimeError(
                f"Stored six-retailer counts mismatch for {retailer}: "
                f"expected={wanted}, actual={actual}"
            )
        per_retailer[retailer] = actual

    retailer_sets = {
        "products": {
            str(row[0]) for row in conn.execute(
                "SELECT DISTINCT retailer_key FROM retailer_catalog_products"
            )
        },
        "observations": {
            str(row[0]) for row in conn.execute(
                "SELECT DISTINCT retailer_key FROM retailer_product_observations"
            )
        },
    }
    expected_data_keys = expected_keys | ({MAGNIT_RETAILER_KEY} if allow_magnit else set())
    for label, actual_keys in retailer_sets.items():
        if actual_keys != expected_data_keys:
            raise RuntimeError(
                f"Unexpected retailer set in {label}: expected={sorted(expected_data_keys)}, "
                f"actual={sorted(actual_keys)}"
            )

    magnit_counts = _magnit_row_counts(conn)
    if allow_magnit:
        if magnit_counts["imports"] not in (0, 1):
            raise RuntimeError("Unexpected number of Magnit import journal rows")
    elif any(magnit_counts.values()):
        raise RuntimeError(f"Magnit rows already exist; expected an empty Magnit state: {magnit_counts}")

    counts = database_counts(conn)
    expected_totals = {
        "retailer_catalog_imports": 6,
        "retailer_catalog_products": sum(item["products"] for item in manifest.values()),
        "retailer_product_observations": sum(item["observations"] for item in manifest.values()),
        "retailer_product_identity_candidates": sum(item["candidates"] for item in manifest.values()),
        "retailer_identity_resolution_events": 0,
        "retailer_product_price_observations": sum(item["prices"] for item in manifest.values()),
        "retailer_product_category_observations": sum(item["categories"] for item in manifest.values()),
        "retailer_product_asset_observations": sum(item["assets"] for item in manifest.values()),
    }
    if not allow_magnit:
        for table, expected_count in expected_totals.items():
            if int(counts[table]) != expected_count:
                raise RuntimeError(
                    f"Six-retailer total mismatch for {table}: "
                    f"actual={counts[table]}, expected={expected_count}"
                )

    resolution_events = int(counts["retailer_identity_resolution_events"])
    if resolution_events != 0:
        raise RuntimeError(f"Unexpected identity resolution events: {resolution_events}")
    currency_rows = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_price_observations "
        "WHERE currency_code IS NOT NULL OR currency_status!='not_declared'"
    )
    semantic_rows = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_price_observations "
        "WHERE semantic_role NOT IN ('unclassified','unclassified_source_field')"
    )
    verified_assets = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_asset_observations "
        "WHERE verification_status!='unverified'"
    )
    if currency_rows or semantic_rows or verified_assets:
        raise RuntimeError(
            "Unexpected price semantics/currency or verified assets: "
            f"currency={currency_rows}, semantics={semantic_rows}, verified_assets={verified_assets}"
        )
    return {
        "retailer_count": 6,
        "journal_rows": 6,
        "per_retailer": per_retailer,
        "totals": {key: int(counts[key]) for key in expected_totals},
        "expected_totals": expected_totals,
        "currency_or_semantic_inference_rows": currency_rows + semantic_rows,
        "verified_asset_rows": verified_assets,
        "magnit_state": magnit_counts,
    }


def _validate_magnit(source_path: Path) -> tuple[Any, dict[str, Any]]:
    module = _load_magnit_module()
    profile = module.validate_magnit_source(
        source_path,
        expected_sha256=module.EXPECTED_SOURCE_SHA256,
        expected_count=module.EXPECTED_SOURCE_RECORDS,
        enforce_reviewed_profile=True,
    )
    expected = EXPECTED_MAGNIT_OUTCOME
    actual = {
        "records": int(profile["source_record_count"]),
        "resolved": int(profile["unique_external_ids"]),
        "pending": 0,
        "invalid": 0,
        "candidates": 0,
        "prices": int(profile["expected_price_observation_count"]),
        "categories": int(profile["expected_category_observation_count"]),
        "assets": int(profile["expected_asset_observation_count"]),
    }
    wanted = {
        "records": int(expected["records"]), "resolved": int(expected["resolved"]),
        "pending": int(expected["pending"]), "invalid": int(expected["invalid"]),
        "candidates": int(expected["candidates"]), "prices": int(expected["prices"]),
        "categories": int(expected["categories"]), "assets": int(expected["assets"]),
    }
    if actual != wanted:
        raise RuntimeError(f"Magnit reviewed outcome mismatch: expected={wanted}, actual={actual}")
    return module, profile


def _verify_magnit_stored(
    conn: sqlite3.Connection,
    profile: dict[str, Any],
) -> dict[str, Any]:
    expected = EXPECTED_MAGNIT_OUTCOME
    if profile["source_sha256"] != _load_magnit_module().EXPECTED_SOURCE_SHA256:
        raise RuntimeError("Magnit profile SHA-256 does not match the approved snapshot")

    journal = conn.execute(
        "SELECT source_file_name,source_sha256,source_record_count,committed_record_count,import_status "
        "FROM retailer_catalog_imports WHERE retailer_key='magnit'"
    ).fetchall()
    if len(journal) != 1:
        raise RuntimeError(f"Expected exactly one Magnit journal row, found {len(journal)}")
    row = journal[0]
    actual_journal = (
        str(row["source_file_name"]), str(row["source_sha256"]),
        int(row["source_record_count"]), int(row["committed_record_count"]),
        str(row["import_status"]),
    )
    expected_journal = (
        MAGNIT_SOURCE_FILE, profile["source_sha256"], int(expected["records"]),
        int(expected["records"]), "committed",
    )
    if actual_journal != expected_journal:
        raise RuntimeError(f"Magnit import journal mismatch: expected={expected_journal}, actual={actual_journal}")

    statuses = {
        str(row["identity_status"]): int(row["n"])
        for row in conn.execute(
            "SELECT identity_status,COUNT(*) AS n FROM retailer_product_observations "
            "WHERE retailer_key='magnit' GROUP BY identity_status"
        )
    }
    price_by_field = {
        str(row["field_name"]): int(row["n"])
        for row in conn.execute(
            "SELECT p.field_name,COUNT(*) AS n FROM retailer_product_price_observations p "
            "JOIN retailer_product_observations o USING(observation_id) "
            "WHERE o.retailer_key='magnit' GROUP BY p.field_name"
        )
    }
    price_states = {
        f"{row['field_name']}:{row['value_state']}": int(row["n"])
        for row in conn.execute(
            "SELECT p.field_name,p.value_state,COUNT(*) AS n "
            "FROM retailer_product_price_observations p "
            "JOIN retailer_product_observations o USING(observation_id) "
            "WHERE o.retailer_key='magnit' GROUP BY p.field_name,p.value_state"
        )
    }
    asset_classes = {
        str(row["url_classification"]): int(row["n"])
        for row in conn.execute(
            "SELECT a.url_classification,COUNT(*) AS n "
            "FROM retailer_product_asset_observations a "
            "JOIN retailer_product_observations o USING(observation_id) "
            "WHERE o.retailer_key='magnit' GROUP BY a.url_classification"
        )
    }
    stored_slug_count = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_observations "
        "WHERE retailer_key='magnit' AND category_slug IS NOT NULL"
    )
    stored_category_id_count = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_observations "
        "WHERE retailer_key='magnit' AND category_id IS NOT NULL"
    )
    unexpected_labels = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_observations "
        "WHERE retailer_key='magnit' AND "
        "(source_retailer_label IS NULL OR source_retailer_label!='magnit')"
    )

    expected_prices = {
        key: int(value) for key, value in profile["price_field_presence_counts"].items()
        if int(value) > 0
    }
    expected_price_states = {
        str(key): int(value) for key, value in profile["price_field_state_counts"].items()
        if int(value) > 0
    }
    expected_assets: dict[str, int] = {}
    for source_class, value in profile["image_url_classifications"].items():
        count = int(value)
        if count <= 0:
            continue
        stored_class = {"asset_candidate": "image_candidate"}.get(str(source_class), str(source_class))
        expected_assets[stored_class] = expected_assets.get(stored_class, 0) + count

    actual = {
        "products": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_catalog_products WHERE retailer_key='magnit'"
        ),
        "observations": _table_count(
            conn, "SELECT COUNT(*) FROM retailer_product_observations WHERE retailer_key='magnit'"
        ),
        "identity_status": statuses,
        "candidates": _magnit_row_counts(conn)["candidates"],
        "prices": sum(price_by_field.values()),
        "price_fields": price_by_field,
        "price_states": price_states,
        "categories": _magnit_row_counts(conn)["categories"],
        "assets": sum(asset_classes.values()),
        "asset_classifications": asset_classes,
        "category_slug_metadata": stored_slug_count,
        "category_id_metadata": stored_category_id_count,
        "unexpected_source_labels": unexpected_labels,
    }
    wanted = {
        "products": int(expected["resolved"]),
        "observations": int(expected["records"]),
        "identity_status": {"resolved": int(expected["resolved"])},
        "candidates": int(expected["candidates"]),
        "prices": int(expected["prices"]),
        "price_fields": expected_prices,
        "price_states": expected_price_states,
        "categories": int(expected["categories"]),
        "assets": int(expected["assets"]),
        "asset_classifications": expected_assets,
        "category_slug_metadata": int(expected["records"]),
        "category_id_metadata": int(expected["records"]),
        "unexpected_source_labels": 0,
    }
    if actual != wanted:
        raise RuntimeError(f"Stored Magnit counts do not reconcile: expected={wanted}, actual={actual}")

    currency_rows = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_price_observations p "
        "JOIN retailer_product_observations o USING(observation_id) "
        "WHERE o.retailer_key='magnit' AND "
        "(p.currency_code IS NOT NULL OR p.currency_status!='not_declared')"
    )
    semantic_rows = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_price_observations p "
        "JOIN retailer_product_observations o USING(observation_id) "
        "WHERE o.retailer_key='magnit' AND p.semantic_role!='unclassified'"
    )
    verified_assets = _table_count(
        conn, "SELECT COUNT(*) FROM retailer_product_asset_observations a "
        "JOIN retailer_product_observations o USING(observation_id) "
        "WHERE o.retailer_key='magnit' AND a.verification_status!='unverified'"
    )
    if currency_rows or semantic_rows or verified_assets:
        raise RuntimeError(
            "Magnit currency/price semantics/assets were unexpectedly inferred or verified"
        )
    return {"journal": actual_journal, "stored": actual}


def _verify_total_seven_source_counts(conn: sqlite3.Connection) -> dict[str, int]:
    counts = database_counts(conn)
    expected = EXPECTED_TOTAL_SEVEN_SOURCE_COUNTS
    for key, value in expected.items():
        if int(counts[key]) != value:
            raise RuntimeError(f"Post-Magnit total mismatch for {key}: actual={counts[key]}, expected={value}")
    return {key: int(counts[key]) for key in expected}


def _assert_db_profile(conn: sqlite3.Connection) -> dict[str, Any]:
    state = common_import._database_state(conn)
    if state["s24_schema_version"] != str(SCHEMA_VERSION):
        raise RuntimeError(f"Expected S24 schema {SCHEMA_VERSION}; got {state['s24_schema_version']}")
    if state["legacy_object_count"] != REQUIRED_LEGACY_OBJECTS:
        raise RuntimeError(
            f"Expected {REQUIRED_LEGACY_OBJECTS} legacy schema objects; "
            f"got {state['legacy_object_count']}"
        )
    if state["journal_mode"].lower() != "wal" or state["user_version"] != 0:
        raise RuntimeError(
            f"Unexpected SQLite settings: journal_mode={state['journal_mode']}, "
            f"user_version={state['user_version']}"
        )
    return state


def run_preflight(
    database: Path,
    source_dir: Path,
    backup_dir: Path,
    report_out: Path,
) -> dict[str, Any]:
    database = database.resolve()
    source_dir = source_dir.resolve()
    backup_dir = backup_dir.resolve()
    report_out = report_out.resolve()
    if not database.is_file():
        raise FileNotFoundError(f"Production DB not found: {database}")
    if report_out.exists():
        raise FileExistsError(f"Refusing to overwrite preflight report: {report_out}")

    source_path = source_dir / MAGNIT_SOURCE_FILE
    print("=== MAGNIT SOURCE PREFLIGHT ===")
    module, profile = _validate_magnit(source_path)
    print(
        f"MAGNIT_SOURCE=PASS; records={profile['source_record_count']:,}; "
        f"SHA256={profile['source_sha256']}"
    )
    required_free = max(1024**3, int(profile["source_size_bytes"]) * 4)
    backup_dir.mkdir(parents=True, exist_ok=True)
    free_bytes = shutil.disk_usage(backup_dir).free
    if free_bytes < required_free:
        raise RuntimeError(
            f"Insufficient free space for backup: free={free_bytes:,}, required={required_free:,}"
        )

    print("\n=== VERIFY EXISTING SIX-RETAILER PRODUCTION BASELINE (READ ONLY) ===")
    db_files_before = common_import.db_file_state(database)
    conn = common_import._connect_readonly(database)
    try:
        db_state = _assert_db_profile(conn)
        baseline = _verify_six_retailer_baseline(conn)
        magnit_before = _magnit_row_counts(conn)
        if any(magnit_before.values()):
            raise RuntimeError(f"Magnit data already exists before its first production import: {magnit_before}")
    finally:
        conn.close()
    db_files_after_read = common_import.db_file_state(database)
    if db_files_before != db_files_after_read:
        raise RuntimeError("Production SQLite/WAL changed during read-only preflight; retry on a stable DB")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = backup_dir / f"pyaterochka_catalog_v9_before_magnit_only_import_{stamp}.sqlite3"
    print("\n=== CREATE AND VERIFY SQLITE BACKUP ===")
    backup = common_import.create_backup(database, backup_path, db_state)
    backup_conn = common_import._connect_readonly(backup_path)
    try:
        backup_state = _assert_db_profile(backup_conn)
        backup_baseline = _verify_six_retailer_baseline(backup_conn)
        backup_magnit = _magnit_row_counts(backup_conn)
    finally:
        backup_conn.close()
    if backup_state["s24_data_counts"] != db_state["s24_data_counts"]:
        raise RuntimeError("Backup S24 table counts differ from the production database")
    if backup_state["legacy_fingerprint_sha256"] != db_state["legacy_fingerprint_sha256"]:
        raise RuntimeError("Backup legacy fingerprint differs from the production database")
    if backup_baseline["totals"] != baseline["totals"] or any(backup_magnit.values()):
        raise RuntimeError("Backup does not contain the verified six-retailer baseline with zero Magnit rows")

    db_files_after_backup = common_import.db_file_state(database)
    if db_files_before != db_files_after_backup:
        raise RuntimeError("Production SQLite/WAL changed while creating backup; import not started")

    report = {
        "contract": "catalog-desk.s24-magnit-only-production-preflight",
        "schema_version": 1,
        "mode": "magnit_only_preflight_backup_no_production_writes",
        "created_at_utc": utc_now(),
        "production_database": str(database),
        "source_directory": str(source_dir),
        "source_file": MAGNIT_SOURCE_FILE,
        "source_profile": profile,
        "existing_six_retailer_baseline": baseline,
        "database_state_before": db_state,
        "database_files_before": db_files_before,
        "database_files_after_backup": db_files_after_backup,
        "magnit_rows_before": magnit_before,
        "backup": backup,
        "production_database_modified": False,
        "preflight_passed": True,
    }
    report_out.parent.mkdir(parents=True, exist_ok=True)
    temporary_report = report_out.with_suffix(report_out.suffix + ".tmp")
    temporary_report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporary_report, report_out)
    print(f"\nPREFLIGHT_REPORT={report_out}")
    print(f"BACKUP={backup_path}")
    print(f"BACKUP_SHA256={backup['sha256']}")
    print("EXISTING_SIX_RETAILER_BASELINE=PASS")
    print("MAGNIT_PREEXISTING_ROWS=0")
    print("PRODUCTION_DATABASE_WRITTEN=NO")
    return report


def run_apply(
    database: Path,
    source_dir: Path,
    preflight_report: Path,
    report_out: Path,
) -> dict[str, Any]:
    database = database.resolve()
    source_dir = source_dir.resolve()
    preflight_report = preflight_report.resolve()
    report_out = report_out.resolve()
    if not preflight_report.is_file():
        raise FileNotFoundError(f"Magnit preflight report not found: {preflight_report}")
    if report_out.exists():
        raise FileExistsError(f"Refusing to overwrite final import report: {report_out}")

    preflight = json.loads(preflight_report.read_text(encoding="utf-8"))
    if (
        preflight.get("contract") != "catalog-desk.s24-magnit-only-production-preflight"
        or preflight.get("preflight_passed") is not True
        or preflight.get("production_database_modified") is not False
    ):
        raise RuntimeError("Invalid or unsuccessful Magnit-only preflight report")
    if Path(preflight["production_database"]).resolve() != database:
        raise RuntimeError("Preflight report belongs to another production database")
    if Path(preflight["source_directory"]).resolve() != source_dir:
        raise RuntimeError("Preflight report belongs to another source directory")

    backup = preflight.get("backup") or {}
    backup_path = Path(backup.get("path", ""))
    if not backup_path.is_file() or common_import.sha256_file(backup_path) != backup.get("sha256"):
        raise RuntimeError("Verified pre-import backup is missing or its SHA-256 changed")

    source_path = source_dir / MAGNIT_SOURCE_FILE
    module, profile = _validate_magnit(source_path)
    old_profile = preflight.get("source_profile") or {}
    if (
        profile["source_sha256"] != old_profile.get("source_sha256")
        or profile["source_record_count"] != old_profile.get("source_record_count")
        or profile["source_size_bytes"] != old_profile.get("source_size_bytes")
    ):
        raise RuntimeError("Magnit source differs from the approved preflight snapshot")

    backup_conn = common_import._connect_readonly(backup_path)
    try:
        backup_state = _assert_db_profile(backup_conn)
        backup_baseline = _verify_six_retailer_baseline(backup_conn)
        if any(_magnit_row_counts(backup_conn).values()):
            raise RuntimeError("Pre-import backup unexpectedly contains Magnit rows")
    finally:
        backup_conn.close()

    before_state = preflight["database_state_before"]
    required_free = max(1024**3, int(profile["source_size_bytes"]) * 3)
    free_bytes = shutil.disk_usage(database.parent).free
    if free_bytes < required_free:
        raise RuntimeError(
            f"Insufficient free space for production import: free={free_bytes:,}, "
            f"required={required_free:,}"
        )
    for key in ("legacy_fingerprint_sha256", "s24_schema_version", "s24_data_counts", "user_version"):
        if backup_state[key] != before_state[key]:
            raise RuntimeError(f"Preflight backup differs from its recorded database state: {key}")
    if backup_baseline["totals"] != preflight["existing_six_retailer_baseline"]["totals"]:
        raise RuntimeError("Preflight backup differs from its recorded six-retailer baseline")
    before_files = preflight["database_files_before"]
    if common_import.db_file_state(database) != before_files:
        # A fully completed previous execution is an allowed idempotent retry.
        current_read = common_import._connect_readonly(database)
        try:
            current_state = _assert_db_profile(current_read)
            current_baseline = _verify_six_retailer_baseline(current_read, allow_magnit=True)
            _verify_magnit_stored(current_read, profile)
            _verify_total_seven_source_counts(current_read)
        except Exception as exc:
            raise RuntimeError(
                "Production DB files changed after preflight and the DB is not an exact "
                f"complete seven-retailer result: {exc}"
            ) from exc
        finally:
            current_read.close()
        return _write_noop_report(
            database, preflight_report, report_out, backup, profile,
            before_state, current_state, current_baseline,
        )

    conn = sqlite3.connect(str(database), timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=60000")
    conn.execute("PRAGMA foreign_keys=ON")
    if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 1:
        conn.close()
        raise RuntimeError("Could not enable SQLite foreign-key enforcement")

    started = time.monotonic()
    committed = False
    modified = False
    first_result: dict[str, Any] | None = None
    repeat_result: dict[str, Any] | None = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        state_at_lock = _assert_db_profile(conn)
        for key in ("legacy_fingerprint_sha256", "s24_schema_version", "s24_data_counts", "user_version"):
            if state_at_lock[key] != before_state[key]:
                raise RuntimeError(f"Production DB changed after preflight: {key}")

        baseline_at_lock = _verify_six_retailer_baseline(conn)
        if baseline_at_lock["totals"] != preflight["existing_six_retailer_baseline"]["totals"]:
            raise RuntimeError("Six-retailer baseline changed after preflight")
        if any(_magnit_row_counts(conn).values()):
            raise RuntimeError("Magnit rows appeared after preflight; refusing to mix imports")

        first_result = ingest_one_source_bulk(
            conn,
            retailer=MAGNIT_RETAILER_KEY,
            source_file_name=MAGNIT_SOURCE_FILE,
            source_sha256=profile["source_sha256"],
            expected_count=int(profile["source_record_count"]),
            jsonl_lines=module.canonical_lines(
                source_path, MAGNIT_SOURCE_FILE, profile["source_sha256"]
            ),
            batch_size=2000,
        )
        repeat_result = ingest_one_source_bulk(
            conn,
            retailer=MAGNIT_RETAILER_KEY,
            source_file_name=MAGNIT_SOURCE_FILE,
            source_sha256=profile["source_sha256"],
            expected_count=int(profile["source_record_count"]),
            jsonl_lines=(),
            batch_size=2000,
        )
        if repeat_result.get("skipped_existing_import") is not True or int(
            repeat_result.get("inserted_observations", -1)
        ) != 0:
            raise RuntimeError(f"Magnit idempotency repeat check failed: {repeat_result}")
        if first_result.get("skipped_existing_import") or int(
            first_result.get("inserted_observations", -1)
        ) != int(profile["source_record_count"]):
            raise RuntimeError(f"Magnit first import did not insert the expected rows: {first_result}")

        _verify_six_retailer_baseline(conn, allow_magnit=True)
        magnit_verification = _verify_magnit_stored(conn, profile)
        totals = _verify_total_seven_source_counts(conn)

        final_source_state = module.source_file_state(source_path)
        if final_source_state["sha256"] != profile["source_sha256"]:
            raise RuntimeError("Magnit source changed while the production import was running")
        legacy_after = common_import._legacy_fingerprint(conn)
        legacy_after_sha = common_import._fingerprint_sha256(legacy_after)
        if legacy_after_sha != before_state["legacy_fingerprint_sha256"]:
            raise RuntimeError("Legacy schema objects or row counts changed during Magnit import")
        quick = str(conn.execute("PRAGMA quick_check").fetchone()[0])
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if quick != "ok" or fk:
            raise RuntimeError(
                f"Pre-commit SQLite integrity failed: quick_check={quick}, FK={len(fk)}"
            )

        conn.commit()
        committed = True
        modified = not bool(first_result.get("skipped_existing_import"))
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()

    after_conn = common_import._connect_readonly(database)
    try:
        after_state = _assert_db_profile(after_conn)
        after_baseline = _verify_six_retailer_baseline(after_conn, allow_magnit=True)
        after_magnit = _verify_magnit_stored(after_conn, profile)
        after_totals = _verify_total_seven_source_counts(after_conn)
    finally:
        after_conn.close()

    if after_state["legacy_fingerprint_sha256"] != before_state["legacy_fingerprint_sha256"]:
        raise RuntimeError("Post-commit legacy fingerprint differs from preflight")
    if after_state["quick_check"] != "ok" or after_state["foreign_key_violations"] != 0:
        raise RuntimeError("Post-commit SQLite integrity verification failed")

    report = {
        "contract": "catalog-desk.s24-magnit-only-production-import-report",
        "schema_version": 1,
        "mode": "magnit_only_production_import",
        "started_from_preflight": str(preflight_report),
        "committed_at_utc": utc_now(),
        "production_database": str(database),
        "source_profile": profile,
        "source_import_result": first_result,
        "idempotency_repeat_result": repeat_result,
        "verification_before_commit": {
            "existing_six_retailer_baseline": baseline_at_lock,
            "magnit": magnit_verification,
            "totals": totals,
        },
        "verification_after_commit": {
            "existing_six_retailer_baseline": after_baseline,
            "magnit": after_magnit,
            "totals": after_totals,
        },
        "database_state_before": before_state,
        "database_state_after": after_state,
        "backup": backup,
        "legacy_objects_and_row_counts_unchanged": True,
        "production_database_modified": modified,
        "production_database_write_transaction_committed": committed,
        "production_import_committed": committed,
        "existing_six_imports_untouched": True,
        "magnit_only_source_read": MAGNIT_SOURCE_FILE,
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }
    _write_report(report_out, report)
    print(f"\nFINAL_REPORT={report_out}")
    print(f"MAGNIT_INSERTED={int(first_result.get('inserted_observations', 0)):,}")
    print("EXISTING_SIX_IMPORTS=UNCHANGED")
    print(f"TOTAL_PRODUCTS={after_totals['retailer_catalog_products']:,}")
    print(f"TOTAL_OBSERVATIONS={after_totals['retailer_product_observations']:,}")
    print(f"TOTAL_PRICE_OBSERVATIONS={after_totals['retailer_product_price_observations']:,}")
    print(f"TOTAL_ASSET_OBSERVATIONS={after_totals['retailer_product_asset_observations']:,}")
    print(f"SQLITE_INTEGRITY={after_state['quick_check']}")
    print(f"FOREIGN_KEY_VIOLATIONS={after_state['foreign_key_violations']}")
    print("LEGACY_UNCHANGED=YES")
    print(f"PRODUCTION_DATABASE_MODIFIED={modified}")
    return report


def _write_noop_report(
    database: Path,
    preflight_report: Path,
    report_out: Path,
    backup: dict[str, Any],
    profile: dict[str, Any],
    before_state: dict[str, Any],
    after_state: dict[str, Any],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    report = {
        "contract": "catalog-desk.s24-magnit-only-production-import-report",
        "schema_version": 1,
        "mode": "magnit_only_idempotent_noop",
        "started_from_preflight": str(preflight_report),
        "committed_at_utc": utc_now(),
        "production_database": str(database),
        "source_profile": profile,
        "source_import_result": {"retailer": "magnit", "inserted_observations": 0, "skipped_existing_import": True},
        "idempotency_repeat_result": {"retailer": "magnit", "inserted_observations": 0, "skipped_existing_import": True},
        "verification_after_commit": {
            "existing_six_retailer_baseline": baseline,
            "magnit": {"stored": "verified_complete"},
            "totals": _verify_total_seven_source_counts_readonly(database),
        },
        "database_state_before": before_state,
        "database_state_after": after_state,
        "backup": backup,
        "legacy_objects_and_row_counts_unchanged": True,
        "production_database_modified": False,
        "production_database_write_transaction_committed": False,
        "production_import_committed": True,
        "existing_six_imports_untouched": True,
        "magnit_only_source_read": MAGNIT_SOURCE_FILE,
        "elapsed_seconds": 0.0,
    }
    _write_report(report_out, report)
    print(f"IDEMPOTENT_NOOP_REPORT={report_out}")
    print("MAGNIT_ALREADY_IMPORTED=YES")
    print("PRODUCTION_DATABASE_MODIFIED=NO")
    return report


def _verify_total_seven_source_counts_readonly(database: Path) -> dict[str, int]:
    conn = common_import._connect_readonly(database)
    try:
        _assert_db_profile(conn)
        return _verify_total_seven_source_counts(conn)
    finally:
        conn.close()


def _write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Guarded Magnit-only S24 production import for the existing six-retailer baseline"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    preflight = sub.add_parser(
        "preflight", help="validate Magnit and back up the verified six-retailer DB; no production writes"
    )
    preflight.add_argument("--database", required=True, type=Path)
    preflight.add_argument("--source-dir", required=True, type=Path)
    preflight.add_argument("--backup-dir", required=True, type=Path)
    preflight.add_argument("--report-out", required=True, type=Path)

    apply = sub.add_parser(
        "apply", help="atomically import only Magnit after a successful Magnit-only preflight"
    )
    apply.add_argument("--database", required=True, type=Path)
    apply.add_argument("--source-dir", required=True, type=Path)
    apply.add_argument("--preflight-report", required=True, type=Path)
    apply.add_argument("--report-out", required=True, type=Path)
    apply.add_argument("--apply", action="store_true", help="explicitly enable production writes")

    args = parser.parse_args()
    try:
        if args.command == "preflight":
            run_preflight(args.database, args.source_dir, args.backup_dir, args.report_out)
            return 0
        if not args.apply:
            raise RuntimeError("Production write refused: pass --apply explicitly")
        run_apply(args.database, args.source_dir, args.preflight_report, args.report_out)
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
