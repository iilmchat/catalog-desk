from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from s24.schema_v1 import apply_schema
from tools import s24_magnit_pilot
from tools import s24_magnit_production_import as production


def seed_six_retailer_database(path: Path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    apply_schema(conn)

    for index in range(24):
        table = f"legacy_acceptance_{index:02d}"
        conn.execute(f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY, value TEXT)')
        conn.execute(f'INSERT INTO "{table}" (value) VALUES (?)', (f"legacy-{index}",))

    manifest = {}
    retailers = (
        ("auchan", "auchan"),
        ("globus", "globus"),
        ("dixy", "dixy"),
        ("chizhik", "chizhik"),
        ("perekrestok", "perekrestok"),
        ("pyaterochka", "5ka"),
    )
    for slug, retailer in retailers:
        source_file = f"{slug}_products.json"
        source_sha = hashlib.sha256(f"approved-{retailer}".encode()).hexdigest()
        cursor = conn.execute(
            "INSERT INTO retailer_catalog_imports "
            "(retailer_key,source_file_name,source_sha256,imported_at_utc,"
            "source_record_count,committed_record_count,import_status) "
            "VALUES(?,?,?,?,1,1,'committed')",
            (retailer, source_file, source_sha, "2026-11-30T00:00:00+00:00"),
        )
        import_id = int(cursor.lastrowid)
        product = conn.execute(
            "INSERT INTO retailer_catalog_products "
            "(retailer_key,external_product_id,first_external_id_type) VALUES(?,?,'string')",
            (retailer, f"product-{retailer}"),
        )
        product_id = int(product.lastrowid)
        source_label = "pyaterochka" if retailer == "5ka" else retailer
        conn.execute(
            "INSERT INTO retailer_product_observations "
            "(import_id,source_record_index,retailer_key,source_retailer_label,"
            "catalog_product_id,identity_status,source_external_product_id,"
            "source_external_id_raw_json,source_external_id_type,source_external_id_field,"
            "raw_record_json,created_at_utc) "
            "VALUES(?,0,?,?,?,'resolved',?,?, 'string','product_id',?,'2026-11-30T00:00:00+00:00')",
            (
                import_id, retailer, source_label, product_id, f"product-{retailer}",
                json.dumps(f"product-{retailer}"), "{}",
            ),
        )
        manifest[retailer] = {
            "slug": slug,
            "retailer_key": retailer,
            "source_file_name": source_file,
            "source_sha256": source_sha,
            "source_record_count": 1,
            "products": 1,
            "observations": 1,
            "resolved": 1,
            "pending": 0,
            "invalid": 0,
            "prices": 0,
            "categories": 0,
            "assets": 0,
            "candidates": 0,
        }

    conn.commit()
    state = production.common_import._database_state(conn)
    conn.close()
    return manifest, state


class MagnitOnlyProductionImportTests(unittest.TestCase):
    def test_preflight_and_apply_only_read_magnit_and_preserve_six_retailers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "sources"
            backup_dir = root / "backups"
            source_dir.mkdir()
            database = root / "catalog.sqlite3"
            preflight_path = root / "magnit-preflight.json"
            final_report = root / "magnit-final.json"
            noop_report = root / "magnit-noop.json"

            manifest, initial_state = seed_six_retailer_database(database)

            magnit_record = {
                "retailer": "magnit",
                "product_id": "magnit-001",
                "store_code": "992301",
                "name": "Magnit fixture product",
                "price": 18,
                "old_price": 20,
                "category_id": "cat-001",
                "category_slug": "cat-001",
                "url": "https://magnit.ru/product/magnit-001",
                "image_url": "https://images-foodtech.magnit.ru/fixture.jpg",
                "scraped_at": "2026-11-27T11:04:23+00:00",
            }
            source_path = source_dir / "magnit_products.json"
            source_path.write_text(
                json.dumps([magnit_record], ensure_ascii=False), encoding="utf-8"
            )
            source_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
            profile = {
                "source_file": "magnit_products.json",
                "source_path": str(source_path),
                "source_sha256": source_sha,
                "source_size_bytes": source_path.stat().st_size,
                "source_record_count": 1,
                "unique_external_ids": 1,
                "expected_price_observation_count": 2,
                "expected_category_observation_count": 0,
                "expected_asset_observation_count": 1,
                "price_field_presence_counts": {"price": 1, "old_price": 1},
                "price_field_state_counts": {
                    "price:value": 1,
                    "old_price:value": 1,
                },
                "image_url_classifications": {"asset_candidate": 1},
            }
            expected_magnit = {
                "records": 1,
                "resolved": 1,
                "pending": 0,
                "invalid": 0,
                "candidates": 0,
                "prices": 2,
                "categories": 0,
                "assets": 1,
            }
            expected_totals = {
                "retailer_catalog_imports": 7,
                "retailer_catalog_products": 7,
                "retailer_product_observations": 7,
                "retailer_product_identity_candidates": 0,
                "retailer_identity_resolution_events": 0,
                "retailer_product_price_observations": 2,
                "retailer_product_category_observations": 0,
                "retailer_product_asset_observations": 1,
            }

            with (
                patch.object(production, "_six_retailer_manifest", return_value=manifest),
                patch.object(production, "EXPECTED_MAGNIT_OUTCOME", expected_magnit),
                patch.object(production, "EXPECTED_TOTAL_SEVEN_SOURCE_COUNTS", expected_totals),
                patch.object(s24_magnit_pilot, "EXPECTED_SOURCE_SHA256", source_sha),
                patch.object(s24_magnit_pilot, "EXPECTED_SOURCE_RECORDS", 1),
                patch.object(
                    s24_magnit_pilot,
                    "validate_magnit_source",
                    return_value=profile,
                ),
                patch.object(
                    production.shutil,
                    "disk_usage",
                    return_value=SimpleNamespace(free=2 * 1024**3),
                ),
            ):
                preflight = production.run_preflight(
                    database, source_dir, backup_dir, preflight_path
                )
                self.assertTrue(preflight["preflight_passed"])
                self.assertFalse(preflight["production_database_modified"])
                self.assertEqual(preflight["source_file"], "magnit_products.json")
                self.assertEqual(preflight["source_profile"]["source_sha256"], source_sha)
                self.assertEqual(preflight["existing_six_retailer_baseline"]["totals"],
                                 initial_state["s24_data_counts"])
                self.assertTrue(Path(preflight["backup"]["path"]).is_file())

                report = production.run_apply(
                    database, source_dir, preflight_path, final_report
                )
                self.assertTrue(report["production_import_committed"])
                self.assertTrue(report["production_database_modified"])
                self.assertEqual(report["source_import_result"]["inserted_observations"], 1)
                self.assertTrue(report["idempotency_repeat_result"]["skipped_existing_import"])
                self.assertEqual(
                    report["verification_after_commit"]["totals"],
                    expected_totals,
                )
                self.assertTrue(report["legacy_objects_and_row_counts_unchanged"])

                noop = production.run_apply(
                    database, source_dir, preflight_path, noop_report
                )
                self.assertTrue(noop["production_import_committed"])
                self.assertFalse(noop["production_database_modified"])
                self.assertEqual(noop["mode"], "magnit_only_idempotent_noop")

    def test_wrong_six_retailer_journal_hash_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "catalog.sqlite3"
            manifest, _ = seed_six_retailer_database(database)
            conn = sqlite3.connect(database)
            conn.row_factory = sqlite3.Row
            conn.execute(
                "UPDATE retailer_catalog_imports SET source_sha256=? WHERE retailer_key='globus'",
                ("f" * 64,),
            )
            conn.commit()
            try:
                with patch.object(production, "_six_retailer_manifest", return_value=manifest):
                    with self.assertRaisesRegex(RuntimeError, "import journal differs"):
                        production._verify_six_retailer_baseline(conn)
            finally:
                conn.close()


class DatabaseFileStateTests(unittest.TestCase):
    def test_absent_and_zero_byte_wal_are_equivalent(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "catalog.sqlite3"
            database.write_bytes(b"stable sqlite fixture")

            state_without_wal = production.common_import.db_file_state(database)

            wal = Path(str(database) + "-wal")
            wal.write_bytes(b"")

            state_with_empty_wal = production.common_import.db_file_state(database)

            self.assertEqual(state_without_wal, state_with_empty_wal)
            self.assertIsNone(state_with_empty_wal["wal_sha256"])
            self.assertIsNone(state_with_empty_wal["wal_size_bytes"])

    def test_nonempty_wal_content_change_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "catalog.sqlite3"
            database.write_bytes(b"stable sqlite fixture")

            wal = Path(str(database) + "-wal")
            wal.write_bytes(b"WAL-A-12345678")
            first_state = production.common_import.db_file_state(database)

            wal.write_bytes(b"WAL-B-12345678")
            second_state = production.common_import.db_file_state(database)

            self.assertEqual(
                first_state["wal_size_bytes"],
                second_state["wal_size_bytes"],
            )
            self.assertNotEqual(
                first_state["wal_sha256"],
                second_state["wal_sha256"],
            )
            self.assertNotEqual(first_state, second_state)


if __name__ == "__main__":
    unittest.main()
