from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from s24.schema_v1 import apply_schema, connect
from tools.s24_dixy_detail_pilot import run_pilot
from s24.dixy_details_v1 import (
    EXPECTED_SOURCE_RECORDS,
    EXPECTED_SOURCE_SHA256,
    import_dixy_detail_snapshot,
    validate_dixy_detail_source,
)


def write_source(path: Path, rows: list[dict]) -> str:
    path.write_text(
        json.dumps(rows, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_record(product_id: object, **overrides):
    record = {
        "retailer": "dixy",
        "product_id": product_id,
        "url": f"https://dixy.ru/product/item-{product_id}/",
        "scraped_at": "2026-12-02T12:00:00+00:00",
    }
    record.update(overrides)
    return record


class DixyDetailStreamTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "details.sqlite3"
        self.source = self.root / "dixy_details.json"
        self.conn = connect(str(self.db))
        apply_schema(self.conn)
        self.conn.executemany(
            """
            INSERT INTO retailer_catalog_products(
                retailer_key,external_product_id,first_external_id_type
            ) VALUES('dixy',?,'string')
            """,
            [("2001",), ("2002",)],
        )
        self.conn.commit()

    def tearDown(self):
        if self.conn.in_transaction:
            self.conn.rollback()
        self.conn.close()
        self.temp.cleanup()

    def sample_rows(self):
        return [
            make_record(
                "2001",
                name="Имя Fox&amp;Dogs",
                description="Подробное описание товара длиной более двадцати символов",
                brand=None,
                sku="SKU-2001",
                price=None,
                price_currency="RUB",
                breadcrumbs=["Продукты"],
                rating="4.9",
                reviews_count=12,
                stores_count=4,
            ),
            make_record("2002"),
        ]

    def test_source_profile_uses_exact_string_ids_and_counts_rich_rows(self):
        digest = write_source(self.source, self.sample_rows())
        report = validate_dixy_detail_source(
            self.source, self.conn, expected_sha256=digest, expected_count=2
        )
        self.assertEqual(report["source_record_count"], 2)
        self.assertEqual(report["matched_catalog_products"], 2)
        self.assertEqual(report["enriched_record_count"], 1)
        self.assertEqual(report["identity_only_record_count"], 1)
        self.assertEqual(report["field_presence_counts"]["description"], 1)

    def test_import_preserves_raw_nulls_entities_and_identity_only_state(self):
        digest = write_source(self.source, self.sample_rows())
        before_observations = self.conn.execute(
            "SELECT COUNT(*) FROM retailer_product_observations"
        ).fetchone()[0]
        before_prices = self.conn.execute(
            "SELECT COUNT(*) FROM retailer_product_price_observations"
        ).fetchone()[0]

        self.conn.execute("BEGIN IMMEDIATE")
        first = import_dixy_detail_snapshot(
            self.conn, self.source, expected_sha256=digest, expected_count=2
        )
        self.conn.commit()

        self.assertFalse(first["skipped_existing_import"])
        self.assertEqual(first["inserted_detail_observations"], 2)
        self.assertEqual(first["enriched_records"], 1)
        self.assertEqual(first["identity_only_records"], 1)

        rows = self.conn.execute(
            """
            SELECT detail_record_state,source_external_product_id,
                   source_external_id_raw_json,raw_record_json
            FROM retailer_product_detail_observations
            ORDER BY source_external_product_id
            """
        ).fetchall()
        self.assertEqual(rows[0]["detail_record_state"], "enriched")
        self.assertEqual(rows[0]["source_external_product_id"], "2001")
        self.assertEqual(rows[0]["source_external_id_raw_json"], '"2001"')
        raw = json.loads(rows[0]["raw_record_json"])
        self.assertIsNone(raw["brand"])
        self.assertIsNone(raw["price"])
        self.assertEqual(raw["name"], "Имя Fox&amp;Dogs")
        self.assertEqual(raw["price_currency"], "RUB")
        self.assertEqual(rows[1]["detail_record_state"], "identity_only")

        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM retailer_product_observations").fetchone()[0],
            before_observations,
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM retailer_product_price_observations").fetchone()[0],
            before_prices,
        )

        self.conn.execute("BEGIN IMMEDIATE")
        repeat = import_dixy_detail_snapshot(
            self.conn, self.source, expected_sha256=digest, expected_count=2
        )
        self.conn.commit()
        self.assertTrue(repeat["skipped_existing_import"])
        self.assertEqual(repeat["inserted_detail_observations"], 0)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM retailer_product_detail_observations").fetchone()[0],
            2,
        )

    def test_source_id_must_be_a_string_without_coercion(self):
        rows = [make_record(2001), make_record("2002")]
        digest = write_source(self.source, rows)
        with self.assertRaisesRegex(ValueError, "non-empty string"):
            validate_dixy_detail_source(
                self.source, self.conn, expected_sha256=digest, expected_count=2
            )

    def test_duplicate_ids_are_rejected(self):
        rows = [make_record("2001"), make_record("2001")]
        digest = write_source(self.source, rows)
        with self.assertRaisesRegex(ValueError, "Duplicate Dixy detail product_id"):
            validate_dixy_detail_source(
                self.source, self.conn, expected_sha256=digest, expected_count=2
            )

    def test_unmatched_product_id_is_rejected(self):
        rows = [make_record("2001"), make_record("9999")]
        digest = write_source(self.source, rows)
        with self.assertRaisesRegex(ValueError, "no exact confirmed catalogue match"):
            validate_dixy_detail_source(
                self.source, self.conn, expected_sha256=digest, expected_count=2
            )

    def test_wrong_retailer_is_rejected(self):
        rows = [make_record("2001"), make_record("2002", retailer="magnit")]
        digest = write_source(self.source, rows)
        with self.assertRaisesRegex(ValueError, "Unexpected Dixy detail retailer"):
            validate_dixy_detail_source(
                self.source, self.conn, expected_sha256=digest, expected_count=2
            )

    def test_non_dixy_url_is_rejected(self):
        rows = [make_record("2001", url="https://example.org/product/2001"), make_record("2002")]
        digest = write_source(self.source, rows)
        with self.assertRaisesRegex(ValueError, "Unexpected Dixy detail product URL"):
            validate_dixy_detail_source(
                self.source, self.conn, expected_sha256=digest, expected_count=2
            )

    def test_invalid_scraped_timestamp_is_rejected(self):
        rows = [make_record("2001", scraped_at="not-a-date"), make_record("2002")]
        digest = write_source(self.source, rows)
        with self.assertRaisesRegex(ValueError, "Invalid scraped_at"):
            validate_dixy_detail_source(
                self.source, self.conn, expected_sha256=digest, expected_count=2
            )

    def test_wrong_source_hash_is_rejected(self):
        write_source(self.source, self.sample_rows())
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            validate_dixy_detail_source(
                self.source, self.conn, expected_sha256="0" * 64, expected_count=2
            )

    def test_detail_observations_are_immutable(self):
        digest = write_source(self.source, self.sample_rows())
        self.conn.execute("BEGIN IMMEDIATE")
        import_dixy_detail_snapshot(
            self.conn, self.source, expected_sha256=digest, expected_count=2
        )
        self.conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "UPDATE retailer_product_detail_observations "
                "SET source_external_product_id='changed' WHERE source_record_index=0"
            )

    def test_disposable_pilot_migrates_v2_copy_and_preserves_source_database(self):
        source_db = self.root / "source-v2.sqlite3"
        source = connect(str(source_db))
        try:
            apply_schema(source)
            source.executemany(
                """
                INSERT INTO retailer_catalog_products(
                    retailer_key,external_product_id,first_external_id_type
                ) VALUES('dixy',?,'string')
                """,
                [("2001",), ("2002",)],
            )
            source.execute("CREATE TABLE legacy_products(id INTEGER PRIMARY KEY)")
            source.execute("INSERT INTO legacy_products VALUES(1)")
            source.execute("DROP TABLE retailer_product_detail_condition_evidence")
            source.execute("DROP TABLE retailer_product_detail_price_observations")
            source.execute("DROP TABLE retailer_product_detail_observations")
            source.execute("DROP TABLE retailer_product_detail_imports")
            source.execute(
                "UPDATE retailer_catalog_meta SET meta_value='2' WHERE meta_key='schema_version'"
            )
            source.commit()
        finally:
            source.close()

        digest = write_source(self.source, self.sample_rows())
        output = self.root / "detail-pilot-output"
        report = run_pilot(
            source_db, self.source, output,
            expected_source_sha256=digest, expected_source_count=2,
        )
        self.assertTrue(report["pilot_passed"])
        self.assertTrue(report["schema_migration_applied"])
        self.assertEqual(report["disposable_schema_version"], "4")
        self.assertEqual(report["detail_observation_count"], 2)
        self.assertEqual(
            report["detail_observations_by_state"],
            {"enriched": 1, "identity_only": 1},
        )
        self.assertTrue(report["idempotency_noop_confirmed"])
        self.assertTrue(report["source_database_unchanged"])
        self.assertTrue(report["source_file_unchanged"])
        self.assertTrue(report["legacy_objects_and_row_counts_unchanged"])
        self.assertEqual(report["foreign_key_violations"], 0)
        self.assertEqual(report["sqlite_quick_check"], "ok")
        saved = json.loads(Path(report["report_path"]).read_text(encoding="utf-8"))
        self.assertTrue(saved["pilot_passed"])

    def test_production_snapshot_constants_match_audited_profile(self):
        self.assertEqual(EXPECTED_SOURCE_RECORDS, 8427)
        self.assertEqual(
            EXPECTED_SOURCE_SHA256,
            "f9eaed39ecc91eb3dadd2ee203bfa5482b4f52dba5d00355bbb7c923509a85ab",
        )


if __name__ == "__main__":
    unittest.main()
