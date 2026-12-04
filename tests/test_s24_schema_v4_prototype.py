from __future__ import annotations

import json
import sqlite3
import unittest

from s24.schema_v1 import (
    RETAILERS, DDL, DETAIL_DDL, _execute_ddl_script, connect,
)
from s24.schema_v4_prototype import (
    CONDITION_EVIDENCE,
    DETAIL_IMPORTS,
    DETAIL_OBSERVATIONS,
    PRICE_OBSERVATIONS,
    migrate_v3_to_v4,
)

NOW = "2026-12-04T12:00:00+00:00"


def set_sequence(conn: sqlite3.Connection, table: str, value: int) -> None:
    row = conn.execute("SELECT 1 FROM sqlite_sequence WHERE name=?", (table,)).fetchone()
    if row is None:
        conn.execute("INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (table, value))
    else:
        conn.execute("UPDATE sqlite_sequence SET seq=? WHERE name=?", (value, table))


def make_v3_fixture() -> sqlite3.Connection:
    conn = connect(":memory:")
    _execute_ddl_script(conn, DDL)
    _execute_ddl_script(conn, DETAIL_DDL)
    conn.execute(
        "INSERT INTO retailer_catalog_meta(meta_key,meta_value) VALUES('schema_version','3')"
    )
    conn.commit()
    marker = conn.execute(
        "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
    ).fetchone()[0]
    if str(marker) != "3":
        raise AssertionError(f"Expected schema v3 fixture, got {marker!r}")

    conn.execute(
        """INSERT INTO retailer_catalog_products(
            catalog_product_id,retailer_key,external_product_id,first_external_id_type,
            first_seen_at_utc,last_seen_at_utc
        ) VALUES(73,'dixy','dixy-73','string',?,?)""",
        (NOW, NOW),
    )
    conn.execute(
        """INSERT INTO retailer_product_detail_imports(
            detail_import_id,retailer_key,source_file_name,source_sha256,
            source_size_bytes,source_mtime_ns,source_mtime_utc,imported_at_utc,
            source_record_count,committed_record_count,enriched_record_count,
            identity_only_record_count,import_status
        ) VALUES(41,'dixy','dixy_details.json',?,123,456,?,?,1,1,1,0,'committed')""",
        ("a" * 64, NOW, NOW),
    )
    raw = json.dumps(
        {"retailer": "dixy", "product_id": "dixy-73", "name": "Dixy fixture"},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    conn.execute(
        """INSERT INTO retailer_product_detail_observations(
            detail_observation_id,detail_import_id,source_record_index,retailer_key,
            catalog_product_id,source_external_product_id,source_external_id_type,
            source_external_id_raw_json,source_product_url,scraped_at_raw,scraped_at_utc,
            scraped_at_status,detail_record_state,raw_record_json,created_at_utc
        ) VALUES(53,41,0,'dixy',73,'dixy-73','string',?,
                 'https://dixy.ru/product/dixy-73/','2026-12-03T12:00:00+00:00',?,
                 'valid','enriched',?,?)""",
        (json.dumps("dixy-73"), NOW, raw, NOW),
    )
    set_sequence(conn, DETAIL_IMPORTS, 700)
    set_sequence(conn, DETAIL_OBSERVATIONS, 800)
    conn.commit()
    return conn


class S24SchemaV4PrototypeTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_v3_fixture()

    def tearDown(self):
        if self.conn.in_transaction:
            self.conn.rollback()
        self.conn.close()

    def migrate(self):
        self.assertTrue(migrate_v3_to_v4(self.conn))
        self.assertEqual(
            self.conn.execute(
                "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
            ).fetchone()[0],
            "4",
        )

    def test_v3_to_v4_preserves_dixy_rows_ids_sequences_indexes_triggers_and_foreign_keys(self):
        before_product = tuple(self.conn.execute(
            "SELECT * FROM retailer_catalog_products WHERE catalog_product_id=73"
        ).fetchone())
        before_import = tuple(self.conn.execute(
            f'SELECT * FROM "{DETAIL_IMPORTS}" WHERE detail_import_id=41'
        ).fetchone())
        before_observation = tuple(self.conn.execute(
            f'SELECT * FROM "{DETAIL_OBSERVATIONS}" WHERE detail_observation_id=53'
        ).fetchone())

        self.migrate()

        self.assertEqual(tuple(self.conn.execute(
            "SELECT * FROM retailer_catalog_products WHERE catalog_product_id=73"
        ).fetchone()), before_product)
        self.assertEqual(tuple(self.conn.execute(
            f'SELECT * FROM "{DETAIL_IMPORTS}" WHERE detail_import_id=41'
        ).fetchone()), before_import)
        self.assertEqual(tuple(self.conn.execute(
            f'SELECT * FROM "{DETAIL_OBSERVATIONS}" WHERE detail_observation_id=53'
        ).fetchone()), before_observation)

        for table, expected in ((DETAIL_IMPORTS, 700), (DETAIL_OBSERVATIONS, 800)):
            actual = self.conn.execute(
                "SELECT seq FROM sqlite_sequence WHERE name=?", (table,)
            ).fetchone()[0]
            self.assertEqual(actual, expected, table)

        indexes = {
            row[0] for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL",
                (DETAIL_OBSERVATIONS,),
            )
        }
        self.assertIn("idx_retailer_detail_product_time", indexes)
        self.assertIn("idx_retailer_detail_import_state", indexes)

        trigger = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' "
            "AND name='trg_retailer_product_detail_source_immutable'"
        ).fetchone()
        self.assertIsNotNone(trigger)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                f"UPDATE {DETAIL_OBSERVATIONS} SET raw_record_json='{{}}' "
                "WHERE detail_observation_id=53"
            )

        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.conn.execute("PRAGMA quick_check").fetchone()[0], "ok")
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_v4_accepts_all_seven_retailer_keys_in_detail_stream(self):
        self.migrate()
        for index, retailer in enumerate(RETAILERS):
            product_id = 1000 + index
            import_id = 2000 + index
            observation_id = 3000 + index
            external_id = f"{retailer}-detail-{index}"
            self.conn.execute(
                """INSERT INTO retailer_catalog_products(
                    catalog_product_id,retailer_key,external_product_id,first_external_id_type
                ) VALUES(?,?,?,'string')""",
                (product_id, retailer, external_id),
            )
            self.conn.execute(
                f"""INSERT INTO {DETAIL_IMPORTS}(
                    detail_import_id,retailer_key,source_file_name,source_sha256,
                    imported_at_utc,source_record_count,committed_record_count,
                    enriched_record_count,identity_only_record_count,import_status
                ) VALUES(?,?,?,?,?,1,1,1,0,'committed')""",
                (import_id, retailer, f"{retailer}.json", format(index + 1, "064x"), NOW),
            )
            self.conn.execute(
                f"""INSERT INTO {DETAIL_OBSERVATIONS}(
                    detail_observation_id,detail_import_id,source_record_index,retailer_key,
                    catalog_product_id,source_external_product_id,source_external_id_type,
                    source_external_id_raw_json,source_product_url,scraped_at_raw,scraped_at_utc,
                    scraped_at_status,detail_record_state,raw_record_json,created_at_utc
                ) VALUES(?,?,0,?,?,?,'string',?,?,?,?,'valid','enriched','{{}}',?)""",
                (observation_id, import_id, retailer, product_id, external_id,
                 json.dumps(external_id), f"https://example.test/{retailer}/{index}", NOW, NOW, NOW),
            )

        self.assertEqual(
            self.conn.execute(f"SELECT COUNT(DISTINCT retailer_key) FROM {DETAIL_OBSERVATIONS}").fetchone()[0],
            len(RETAILERS),
        )
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_multiple_price_observations_and_unlinked_condition_are_preserved(self):
        self.migrate()
        self.conn.execute(
            f"""INSERT INTO {PRICE_OBSERVATIONS}(
                detail_observation_id,source_price_index,value_decimal_text,currency_code,
                price_role,source_label,source_context,evidence_type,
                visual_visibility_confirmed,parts_match,raw_price_evidence_json,created_at_utc
            ) VALUES(53,0,'41.99','RUB','old','Старая цена','Старая цена 41 99 ₽',
                     'main_product_dom',1,1,'{{}}',?)""",
            (NOW,),
        )
        first_price_id = self.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        self.conn.execute(
            f"""INSERT INTO {PRICE_OBSERVATIONS}(
                detail_observation_id,source_price_index,value_decimal_text,currency_code,
                price_role,source_label,source_context,evidence_type,
                visual_visibility_confirmed,parts_match,raw_price_evidence_json,created_at_utc
            ) VALUES(53,1,'37.79','RUB','current','Цена','Цена 37 79 ₽',
                     'main_product_dom',1,1,'{{}}',?)""",
            (NOW,),
        )
        prices = self.conn.execute(
            f"SELECT value_decimal_text,price_role FROM {PRICE_OBSERVATIONS} "
            "WHERE detail_observation_id=53 ORDER BY source_price_index"
        ).fetchall()
        self.assertEqual([tuple(row) for row in prices], [("41.99", "old"), ("37.79", "current")])

        self.conn.execute(
            f"""INSERT INTO {CONDITION_EVIDENCE}(
                detail_observation_id,source_condition_index,condition_text,condition_kind,
                minimum_quantity,linked_detail_price_observation_id,association_status,
                raw_condition_evidence_json,created_at_utc
            ) VALUES(53,0,'% от 4 шт.','unknown',NULL,NULL,'unlinked','{{}}',?)""",
            (NOW,),
        )
        condition = self.conn.execute(
            f"SELECT condition_text,minimum_quantity,linked_detail_price_observation_id,association_status "
            f"FROM {CONDITION_EVIDENCE} WHERE detail_observation_id=53"
        ).fetchone()
        self.assertEqual(tuple(condition), ("% от 4 шт.", None, None, "unlinked"))

        # Linking is possible only with an explicit association status.
        self.conn.execute(
            f"""INSERT INTO {CONDITION_EVIDENCE}(
                detail_observation_id,source_condition_index,condition_text,condition_kind,
                linked_detail_price_observation_id,association_status,
                raw_condition_evidence_json,created_at_utc
            ) VALUES(53,1,'условие связано с ценой','other',?,'source_explicit','{{}}',?)""",
            (first_price_id, NOW),
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                f"UPDATE {PRICE_OBSERVATIONS} SET value_decimal_text='0' "
                "WHERE detail_observation_id=53 AND source_price_index=0"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                f"UPDATE {CONDITION_EVIDENCE} SET condition_text='changed' "
                "WHERE detail_observation_id=53 AND source_condition_index=0"
            )

    def test_condition_cannot_link_price_from_another_product_observation(self):
        self.migrate()
        # Add a second legitimate catalogue/detail observation.
        self.conn.execute(
            "INSERT INTO retailer_catalog_products(retailer_key,external_product_id,first_external_id_type) "
            "VALUES('dixy','dixy-74','string')"
        )
        product_id = self.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        self.conn.execute(
            f"""INSERT INTO {DETAIL_IMPORTS}(
                retailer_key,source_file_name,source_sha256,imported_at_utc,
                source_record_count,committed_record_count,enriched_record_count,
                identity_only_record_count,import_status
            ) VALUES('dixy','second.json',?,?,1,1,1,0,'committed')""",
            ("b" * 64, NOW),
        )
        import_id = self.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        self.conn.execute(
            f"""INSERT INTO {DETAIL_OBSERVATIONS}(
                detail_import_id,source_record_index,retailer_key,catalog_product_id,
                source_external_product_id,source_external_id_type,source_external_id_raw_json,
                source_product_url,scraped_at_raw,scraped_at_utc,scraped_at_status,
                detail_record_state,raw_record_json,created_at_utc
            ) VALUES(?,0,'dixy',?,'dixy-74','string','\"dixy-74\"',
                     'https://dixy.ru/product/dixy-74/',?,?, 'valid','enriched','{{}}',?)""",
            (import_id, product_id, NOW, NOW, NOW),
        )
        second_observation_id = self.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        self.conn.execute(
            f"""INSERT INTO {PRICE_OBSERVATIONS}(
                detail_observation_id,source_price_index,value_decimal_text,price_role,
                evidence_type,visual_visibility_confirmed,raw_price_evidence_json,created_at_utc
            ) VALUES(?,0,'12.00','current','main_product_dom',1,'{{}}',?)""",
            (second_observation_id, NOW),
        )
        second_price_id = self.conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                f"""INSERT INTO {CONDITION_EVIDENCE}(
                    detail_observation_id,source_condition_index,condition_text,
                    linked_detail_price_observation_id,association_status,
                    raw_condition_evidence_json,created_at_utc
                ) VALUES(53,9,'other product price',?,'source_explicit','{{}}',?)""",
                (second_price_id, NOW),
            )

    def test_migration_is_idempotent_when_schema_is_already_v4(self):
        self.migrate()
        self.assertFalse(migrate_v3_to_v4(self.conn))
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?",
                (PRICE_OBSERVATIONS,),
            ).fetchone()[0],
            1,
        )

    def test_migration_refuses_active_transaction_without_changing_v3(self):
        self.conn.execute("BEGIN IMMEDIATE")
        with self.assertRaisesRegex(RuntimeError, "no active transaction"):
            migrate_v3_to_v4(self.conn)
        self.conn.rollback()
        self.assertEqual(
            self.conn.execute(
                "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
            ).fetchone()[0],
            "3",
        )
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_migration_rolls_back_on_foreign_key_violation_and_restores_fk_setting(self):
        self.conn.execute("PRAGMA foreign_keys=OFF")
        self.conn.execute(
            f"""INSERT INTO {DETAIL_OBSERVATIONS}(
                detail_observation_id,detail_import_id,source_record_index,retailer_key,
                catalog_product_id,source_external_product_id,source_external_id_type,
                source_external_id_raw_json,source_product_url,scraped_at_raw,scraped_at_utc,
                scraped_at_status,detail_record_state,raw_record_json,created_at_utc
            ) VALUES(54,41,1,'dixy',999,'orphan','string','\"orphan\"',
                     'https://dixy.ru/product/orphan/',?,?, 'valid','enriched','{{}}',?)""",
            (NOW, NOW, NOW),
        )
        self.conn.commit()
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)

        with self.assertRaisesRegex(RuntimeError, "foreign-key violation"):
            migrate_v3_to_v4(self.conn)

        self.assertEqual(
            self.conn.execute(
                "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
            ).fetchone()[0],
            "3",
        )
        self.assertEqual(
            tuple(self.conn.execute(
                f"SELECT detail_observation_id,retailer_key FROM {DETAIL_OBSERVATIONS} "
                "ORDER BY detail_observation_id"
            ).fetchall()[0]),
            (53, "dixy"),
        )
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?",
                (PRICE_OBSERVATIONS,),
            ).fetchone()[0],
            0,
        )
        self.assertEqual(_retailer_check_values_for_test(self.conn, DETAIL_IMPORTS), ("dixy",))
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertTrue(self.conn.execute("PRAGMA foreign_key_check").fetchall())

    def test_wrong_schema_marker_is_rejected_without_mutation(self):
        self.conn.execute(
            "UPDATE retailer_catalog_meta SET meta_value='2' WHERE meta_key='schema_version'"
        )
        self.conn.commit()
        with self.assertRaisesRegex(RuntimeError, "requires schema_version='3'"):
            migrate_v3_to_v4(self.conn)
        self.assertEqual(
            self.conn.execute(
                "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
            ).fetchone()[0],
            "2",
        )
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)


def _retailer_check_values_for_test(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()[0]
    import re
    match = re.search(r"CHECK\s*\(\s*retailer_key\s+IN\s*\(([^()]*)\)\s*\)", sql, re.I | re.S)
    if not match:
        return ()
    return tuple(re.findall(r"'([^']*)'", match.group(1)))


if __name__ == "__main__":
    unittest.main()
