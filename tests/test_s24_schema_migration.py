from __future__ import annotations

import json
import sqlite3
import unittest

from s24.schema_v1 import (
    LEGACY_RETAILERS,
    RETAILERS,
    _rebuild_retailer_check_tables,
    apply_schema,
    register_import,
)


def make_v1_fixture() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    apply_schema(conn)

    conn.execute(
        """
        INSERT INTO retailer_catalog_imports(
            import_id,retailer_key,source_file_name,source_sha256,imported_at_utc,
            source_record_count,committed_record_count,import_status
        ) VALUES(?,?,?,?,?,?,?,?)
        """,
        (41, "dixy", "dixy.json", "a" * 64, "2026-11-27T00:00:00+00:00", 1, 1, "committed"),
    )
    conn.execute(
        """
        INSERT INTO retailer_catalog_products(
            catalog_product_id,retailer_key,external_product_id,first_external_id_type,
            first_seen_at_utc,last_seen_at_utc
        ) VALUES(?,?,?,?,?,?)
        """,
        (73, "dixy", "dixy-73", "string", "2026-11-27T00:00:00+00:00",
         "2026-11-27T00:00:00+00:00"),
    )
    conn.execute(
        """
        INSERT INTO retailer_product_observations(
            observation_id,import_id,source_record_index,retailer_key,source_retailer_label,
            catalog_product_id,identity_status,source_external_product_id,
            source_external_id_raw_json,source_external_id_type,source_external_id_field,
            product_name,raw_record_json,created_at_utc
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (89, 41, 0, "dixy", "dixy", 73, "resolved", "dixy-73",
         json.dumps("dixy-73"), "string", "product_id", "Fixture product",
         json.dumps({"product_id": "dixy-73", "name": "Fixture product"}),
         "2026-11-27T00:00:00+00:00"),
    )
    conn.execute(
        """
        INSERT INTO retailer_product_identity_candidates(
            candidate_id,observation_id,candidate_value,candidate_source,
            candidate_status,created_at_utc
        ) VALUES(?,?,?,?,?,?)
        """,
        (97, 89, "candidate-97", "fixture", "unverified", "2026-11-27T00:00:00+00:00"),
    )
    conn.execute(
        """
        INSERT INTO retailer_identity_resolution_events(
            resolution_event_id,observation_id,retailer_key,catalog_product_id,
            resolved_external_product_id,evidence_type,evidence_reference,actor,created_at_utc
        ) VALUES(?,?,?,?,?,?,?,?,?)
        """,
        (101, 89, "dixy", 73, "dixy-73", "source_verified",
         "fixture:source-verified", "test", "2026-11-27T00:00:00+00:00"),
    )
    conn.execute(
        """
        INSERT INTO retailer_product_price_observations(
            price_observation_id,observation_id,field_name,raw_value_json,value_state,
            parsed_decimal_text,parse_status,value_quality,semantic_role,currency_status
        ) VALUES(?,?,?,?,?,?,?,?,?,?)
        """,
        (103, 89, "price", "10", "value", "10", "parsed", "positive",
         "unclassified", "not_declared"),
    )
    conn.execute(
        """
        INSERT INTO retailer_product_category_observations(
            category_observation_id,observation_id,source_field,path_position,
            raw_label_json,label_text
        ) VALUES(?,?,?,?,?,?)
        """,
        (107, 89, "category_path", 0, '"Food"', "Food"),
    )
    conn.execute(
        """
        INSERT INTO retailer_product_asset_observations(
            asset_observation_id,observation_id,source_field,asset_url,
            url_classification,classification_method,verification_status,created_at_utc
        ) VALUES(?,?,?,?,?,?,?,?)
        """,
        (109, 89, "image_url", "https://img.example/item.jpg", "image_candidate",
         "fixture", "unverified", "2026-11-27T00:00:00+00:00"),
    )

    # Values deliberately exceed the current maximum IDs. A rebuild must not
    # reset the AUTOINCREMENT high-water marks after older rows were deleted.
    for table, sequence in (
        ("retailer_catalog_imports", 141),
        ("retailer_catalog_products", 173),
        ("retailer_product_observations", 189),
    ):
        conn.execute(
            "UPDATE sqlite_sequence SET seq=? WHERE name=?",
            (sequence, table),
        )
    conn.commit()

    # Turn the v2 fixture into a faithful v1 layout, including populated child tables.
    conn.execute("PRAGMA foreign_keys=OFF")
    if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 0:
        raise RuntimeError("Could not disable foreign keys while building the v1 test fixture")
    conn.execute("BEGIN IMMEDIATE")
    for table in (
        "retailer_product_detail_condition_evidence",
        "retailer_product_detail_price_observations",
        "retailer_product_detail_observations",
        "retailer_product_detail_imports",
    ):
        conn.execute(f'DROP TABLE "{table}"')
    _rebuild_retailer_check_tables(conn, RETAILERS, LEGACY_RETAILERS)
    conn.execute(
        "UPDATE retailer_catalog_meta SET meta_value='1' WHERE meta_key='schema_version'"
    )
    conn.commit()
    conn.execute("PRAGMA foreign_keys=ON")
    if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 1:
        raise RuntimeError("Could not restore foreign keys for the v1 test fixture")
    return conn


class S24SchemaMigrationTests(unittest.TestCase):
    def test_v1_to_v4_preserves_rows_ids_sequences_indexes_triggers_and_foreign_keys(self):
        conn = make_v1_fixture()
        try:
            self.assertEqual(
                conn.execute(
                    "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
                ).fetchone()[0],
                "1",
            )
            self.assertEqual(
                conn.execute(
                    "SELECT retailer_key FROM retailer_catalog_products WHERE catalog_product_id=73"
                ).fetchone()[0],
                "dixy",
            )

            self.assertTrue(apply_schema(conn))

            self.assertEqual(
                conn.execute(
                    "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
                ).fetchone()[0],
                "4",
            )
            self.assertEqual(
                tuple(conn.execute(
                    "SELECT import_id,retailer_key,source_file_name,source_record_count,"
                    "committed_record_count,import_status FROM retailer_catalog_imports"
                ).fetchone()),
                (41, "dixy", "dixy.json", 1, 1, "committed"),
            )
            self.assertEqual(
                tuple(conn.execute(
                    "SELECT catalog_product_id,retailer_key,external_product_id "
                    "FROM retailer_catalog_products"
                ).fetchone()),
                (73, "dixy", "dixy-73"),
            )
            self.assertEqual(
                tuple(conn.execute(
                    "SELECT observation_id,import_id,source_record_index,retailer_key,"
                    "catalog_product_id,identity_status,source_external_product_id "
                    "FROM retailer_product_observations"
                ).fetchone()),
                (89, 41, 0, "dixy", 73, "resolved", "dixy-73"),
            )

            expected_child_ids = {
                "retailer_product_identity_candidates": (97,),
                "retailer_identity_resolution_events": (101,),
                "retailer_product_price_observations": (103,),
                "retailer_product_category_observations": (107,),
                "retailer_product_asset_observations": (109,),
            }
            for table, expected in expected_child_ids.items():
                actual = tuple(
                    row[0] for row in conn.execute(
                        f'SELECT * FROM "{table}" ORDER BY 1'
                    ).fetchall()
                )
                self.assertEqual(actual[0], expected[0], table)

            expected_sequences = {
                "retailer_catalog_imports": 141,
                "retailer_catalog_products": 173,
                "retailer_product_observations": 189,
            }
            for table, expected in expected_sequences.items():
                actual = conn.execute(
                    "SELECT seq FROM sqlite_sequence WHERE name=?",
                    (table,),
                ).fetchone()[0]
                self.assertEqual(actual, expected, table)

            index_names = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' "
                    "AND tbl_name='retailer_product_observations' AND sql IS NOT NULL"
                )
            }
            self.assertIn("idx_retailer_observations_product_time", index_names)
            self.assertIn("idx_retailer_observations_identity", index_names)

            trigger = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='trigger' "
                "AND name='trg_retailer_observation_source_immutable'"
            ).fetchone()
            self.assertIsNotNone(trigger)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "UPDATE retailer_product_observations SET product_name='changed' "
                    "WHERE observation_id=89"
                )

            referenced_tables = {
                row[2] for row in conn.execute(
                    "PRAGMA foreign_key_list(retailer_product_observations)"
                )
            }
            self.assertIn("retailer_catalog_imports", referenced_tables)
            self.assertIn("retailer_catalog_products", referenced_tables)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("PRAGMA quick_check").fetchone()[0], "ok")
            self.assertEqual(
                int(conn.execute("PRAGMA foreign_keys").fetchone()[0]),
                1,
            )

            self.assertFalse(apply_schema(conn))

            import_id, created = register_import(
                conn,
                retailer_key="magnit",
                source_file_name="magnit_products.json",
                source_sha256="b" * 64,
                source_record_count=1,
            )
            self.assertTrue(created)
            self.assertEqual(import_id, 142)
            self.assertEqual(
                conn.execute(
                    "SELECT retailer_key FROM retailer_catalog_imports WHERE import_id=?",
                    (import_id,),
                ).fetchone()[0],
                "magnit",
            )
        finally:
            if conn.in_transaction:
                conn.rollback()
            conn.close()

    def test_v2_to_v4_adds_shared_detail_tables_without_changing_catalogue_rows(self):
        conn = make_v1_fixture()
        try:
            self.assertTrue(apply_schema(conn))
            conn.execute("DROP TABLE retailer_product_detail_condition_evidence")
            conn.execute("DROP TABLE retailer_product_detail_price_observations")
            conn.execute("DROP TABLE retailer_product_detail_observations")
            conn.execute("DROP TABLE retailer_product_detail_imports")
            conn.execute(
                "UPDATE retailer_catalog_meta SET meta_value='2' WHERE meta_key='schema_version'"
            )
            conn.commit()

            before = {
                table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                for table in (
                    "retailer_catalog_imports", "retailer_catalog_products",
                    "retailer_product_observations", "retailer_product_price_observations",
                    "retailer_product_category_observations", "retailer_product_asset_observations",
                )
            }
            self.assertTrue(apply_schema(conn))
            self.assertEqual(
                conn.execute(
                    "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
                ).fetchone()[0],
                "4",
            )
            self.assertEqual(
                {
                    table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                    for table in before
                },
                before,
            )
            for table in (
                "retailer_product_detail_imports",
                "retailer_product_detail_observations",
                "retailer_product_detail_price_observations",
                "retailer_product_detail_condition_evidence",
            ):
                self.assertIsNotNone(conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (table,),
                ).fetchone(), table)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("PRAGMA quick_check").fetchone()[0], "ok")
            self.assertFalse(apply_schema(conn))
        finally:
            if conn.in_transaction:
                conn.rollback()
            conn.close()

    def test_unmarked_v1_constraints_are_not_silently_adopted_as_v2(self):
        conn = make_v1_fixture()
        try:
            conn.execute(
                "DELETE FROM retailer_catalog_meta WHERE meta_key='schema_version'"
            )
            conn.commit()
            with self.assertRaisesRegex(RuntimeError, "retailer_key CHECK"):
                apply_schema(conn)
            marker = conn.execute(
                "SELECT 1 FROM retailer_catalog_meta WHERE meta_key='schema_version'"
            ).fetchone()
            self.assertIsNone(marker)
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM retailer_catalog_products WHERE catalog_product_id=73"
                ).fetchone()[0],
                1,
            )
        finally:
            if conn.in_transaction:
                conn.rollback()
            conn.close()

    def test_migration_refuses_an_existing_transaction(self):
        conn = make_v1_fixture()
        try:
            conn.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(RuntimeError, "no active transaction"):
                apply_schema(conn)
            conn.rollback()
            self.assertEqual(
                conn.execute(
                    "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
                ).fetchone()[0],
                "1",
            )
            self.assertEqual(
                conn.execute("PRAGMA foreign_key_check").fetchall(),
                [],
            )
        finally:
            if conn.in_transaction:
                conn.rollback()
            conn.close()


if __name__ == "__main__":
    unittest.main()
