# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from s24.schema_v1 import apply_schema, connect
from s24.store_context_v1 import MAGNIT_SOURCE_SHA256, MAGNIT_SOURCE_RECORD_COUNT
from s24.read_model_v1 import (
    get_observation,
    get_summary,
    list_imports,
    list_observations,
    list_confirmed_products,
    list_catalog_facets,
    get_confirmed_product,
    compare_confirmed_products,
    open_readonly,
)


class S24ReadModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "s24.sqlite3"
        conn = connect(str(self.db))
        try:
            apply_schema(conn)
            conn.execute(
                """
                INSERT INTO retailer_catalog_imports(
                    retailer_key,source_file_name,source_sha256,source_size_bytes,
                    source_mtime_utc,imported_at_utc,source_record_count,
                    committed_record_count,import_status
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("dixy", "dixy_products.json", "a" * 64, 123, None,
                 "2026-11-27T00:00:00+00:00", 2, 2, "committed"),
            )
            conn.execute(
                """
                INSERT INTO retailer_catalog_products(
                    retailer_key,external_product_id,first_external_id_type,
                    first_seen_at_utc,last_seen_at_utc
                ) VALUES(?,?,?,?,?)
                """,
                ("dixy", "2000538475", "string", None, None),
            )
            product_id = conn.execute(
                "SELECT catalog_product_id FROM retailer_catalog_products"
            ).fetchone()[0]
            conn.execute(
                """
                INSERT INTO retailer_product_observations(
                    import_id,source_record_index,retailer_key,source_retailer_label,
                    catalog_product_id,identity_status,source_external_product_id,
                    source_external_id_raw_json,source_external_id_type,
                    source_external_id_field,product_name,brand,product_url,image_url,uom,
                    category_slug,category_id,scraped_at_raw,scraped_at_utc,scraped_at_status,
                    raw_record_json,created_at_utc
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (1, 0, "dixy", "dixy", product_id, "resolved", "2000538475",
                 '"2000538475"', "string", "product_id", "Зефир", "Dolchemania",
                 "https://dixy.ru/product/example/", "https://cdn.example/image.jpg", "шт",
                 "sweets", "cat-17", "2026-11-27T00:00:00Z",
                 "2026-11-27T00:00:00+00:00", "valid",
                 json.dumps({
                     "product_id": "2000538475", "name": "Зефир",
                     "brand": "Dolchemania", "uom": "шт",
                     "features": {"flavor": "ваниль", "weight_g": 250},
                 }, ensure_ascii=False),
                 "2026-11-27T00:00:00+00:00"),
            )
            conn.execute(
                """
                INSERT INTO retailer_product_observations(
                    import_id,source_record_index,retailer_key,source_retailer_label,
                    identity_status,source_external_id_type,raw_record_json,created_at_utc
                ) VALUES(?,?,?,?,?,?,?,?)
                """,
                (1, 1, "dixy", "dixy", "pending", "missing",
                 json.dumps({"name": "Товар без ID"}, ensure_ascii=False),
                 "2026-11-27T00:00:01+00:00"),
            )
            obs_ids = [r[0] for r in conn.execute(
                "SELECT observation_id FROM retailer_product_observations ORDER BY observation_id"
            )]
            conn.execute(
                """
                INSERT INTO retailer_product_price_observations(
                    observation_id,field_name,raw_value_json,value_state,parsed_decimal_text,
                    parse_status,value_quality,semantic_role,currency_status
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (obs_ids[0], "price_min", "139.9", "value", "139.9", "parsed",
                 "positive", "unclassified", "not_declared"),
            )
            conn.execute(
                """
                INSERT INTO retailer_product_category_observations(
                    observation_id,source_field,path_position,raw_label_json,label_text
                ) VALUES(?,?,?,?,?)
                """,
                (obs_ids[0], "breadcrumbs", 0, '"Кондитерские изделия"', "Кондитерские изделия"),
            )
            conn.execute(
                """
                INSERT INTO retailer_product_asset_observations(
                    observation_id,source_field,asset_url,url_classification,
                    classification_method,verification_status,created_at_utc
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (obs_ids[0], "image_url", "https://cdn.example/image.jpg",
                 "image_candidate", "local_heuristic", "unverified",
                 "2026-11-27T00:00:00+00:00"),
            )
            conn.execute(
                """
                INSERT INTO retailer_product_identity_candidates(
                    observation_id,candidate_value,candidate_source,candidate_status,created_at_utc
                ) VALUES(?,?,?,?,?)
                """,
                (obs_ids[1], "2000538475", "dixy-terminal-url-id-v1", "unverified",
                 "2026-11-27T00:00:00+00:00"),
            )
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        self.temp.cleanup()

    def _insert_reviewed_magnit_store_fixture(self):
        conn = connect(str(self.db))
        try:
            cursor = conn.execute(
                "INSERT INTO retailer_catalog_imports("
                "retailer_key,source_file_name,source_sha256,source_size_bytes,source_mtime_utc,"
                "imported_at_utc,source_record_count,committed_record_count,import_status) "
                "VALUES('magnit','magnit_products.json',?,?,NULL,?,?,?,'committed')",
                (MAGNIT_SOURCE_SHA256, 100, "2026-12-03T10:00:00+00:00",
                 MAGNIT_SOURCE_RECORD_COUNT, MAGNIT_SOURCE_RECORD_COUNT),
            )
            import_id = int(cursor.lastrowid)
            cursor = conn.execute(
                "INSERT INTO retailer_catalog_products("
                "retailer_key,external_product_id,first_external_id_type,first_seen_at_utc,last_seen_at_utc) "
                "VALUES('magnit','mag-store-product-1','string',?,?)",
                ("2026-12-02T10:00:00+00:00", "2026-12-02T10:00:00+00:00"),
            )
            product_id = int(cursor.lastrowid)
            raw = {"retailer": "magnit", "product_id": "mag-store-product-1", "store_code": "992301", "name": "Товар Магнита"}
            cursor = conn.execute(
                "INSERT INTO retailer_product_observations("
                "import_id,source_record_index,retailer_key,source_retailer_label,catalog_product_id,"
                "identity_status,source_external_product_id,source_external_id_raw_json,source_external_id_type,"
                "source_external_id_field,product_name,raw_record_json,created_at_utc) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (import_id, 0, "magnit", "magnit", product_id, "resolved",
                 "mag-store-product-1", json.dumps("mag-store-product-1"), "string",
                 "product_id", "Товар Магнита", json.dumps(raw, ensure_ascii=False),
                 "2026-12-03T10:00:00+00:00"),
            )
            observation_id = int(cursor.lastrowid)
            conn.commit()
            return product_id, observation_id
        finally:
            conn.close()

    def test_summary_and_imports_expose_store_context_for_reviewed_magnit_snapshot(self):
        self._insert_reviewed_magnit_store_fixture()
        summary = get_summary(self.db)
        magnit = next(row for row in summary["retailers"] if row["retailer_key"] == "magnit")
        self.assertEqual(len(magnit["store_contexts"]), 1)
        context = magnit["store_contexts"][0]
        self.assertEqual(context["source_store_code"], "992301")
        self.assertEqual(context["store_name"], "Краснодар 2 Дзержинского")
        self.assertEqual(context["source_record_count"], MAGNIT_SOURCE_RECORD_COUNT)
        imports = list_imports(self.db)
        magnit_import = next(item for item in imports["items"] if item["retailer_key"] == "magnit")
        self.assertEqual(magnit_import["store_context"]["regional_center_code"], "237000")

    def test_magnit_observation_and_product_detail_expose_store_context_read_only(self):
        product_id, observation_id = self._insert_reviewed_magnit_store_fixture()
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        observation = get_observation(self.db, observation_id)
        product = get_confirmed_product(self.db, product_id)
        after = hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertEqual(observation["store_context"]["source_store_code"], "992301")
        self.assertEqual(product["observations"][0]["store_context"]["store_name"], "Краснодар 2 Дзержинского")
        self.assertEqual(product["observations"][0]["raw_record"]["store_code"], "992301")
    def test_summary_aggregates_network_counts_without_merging_identities(self):
        data = get_summary(self.db)
        self.assertTrue(data["available"])
        self.assertEqual(data["schema_version"], 4)
        self.assertEqual(data["totals"]["observations"], 2)
        self.assertEqual(data["totals"]["confirmed_products"], 1)
        self.assertEqual(data["totals"]["pending_observations"], 1)
        self.assertEqual(data["totals"]["identity_candidates"], 1)
        dixy = next(row for row in data["retailers"] if row["retailer_key"] == "dixy")
        self.assertEqual(dixy["observations"], 2)
        self.assertEqual(dixy["confirmed_products"], 1)
        self.assertEqual(dixy["pending_observations"], 1)
        self.assertEqual(dixy["unverified_candidates"], 1)

    def test_summary_includes_magnit_even_without_an_import(self):
        data = get_summary(self.db)
        magnit = next(row for row in data["retailers"] if row["retailer_key"] == "magnit")
        self.assertEqual(magnit["title"], "Магнит")
        self.assertEqual(magnit["import_count"], 0)
        self.assertEqual(magnit["observations"], 0)
        self.assertEqual(magnit["confirmed_products"], 0)

    def test_observation_list_filters_and_returns_separate_raw_price_fields(self):
        data = list_observations(self.db, retailer_key="dixy", identity_status="pending")
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["identity_status"], "pending")
        resolved = list_observations(self.db, query="Зефир")
        self.assertEqual(resolved["total"], 1)
        item = resolved["items"][0]
        self.assertEqual(item["price_fields"][0]["field_name"], "price_min")
        self.assertEqual(item["price_fields"][0]["semantic_role"], "unclassified")
        self.assertEqual(item["price_fields"][0]["currency_status"], "not_declared")
        self.assertEqual(item["categories"][0]["label_text"], "Кондитерские изделия")
        self.assertEqual(item["assets"][0]["verification_status"], "unverified")

    def test_observation_detail_returns_raw_record_and_candidate_evidence(self):
        listing = list_observations(self.db, identity_status="pending")
        observation_id = listing["items"][0]["observation_id"]
        data = get_observation(self.db, observation_id)
        self.assertEqual(data["identity_status"], "pending")
        self.assertEqual(data["raw_record"]["name"], "Товар без ID")
        self.assertEqual(data["identity_candidates"][0]["candidate_status"], "unverified")

    def test_import_list_is_read_only_metadata(self):
        data = list_imports(self.db)
        self.assertTrue(data["available"])
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["source_record_count"], 2)

    def test_confirmed_catalog_returns_one_row_per_network_scoped_identity(self):
        data = list_confirmed_products(
            self.db, retailer_key="dixy", query="Зефир",
            category="Кондитерские изделия", sort_by="name", page=1, page_size=10,
        )
        self.assertTrue(data["available"])
        self.assertEqual(data["total"], 1)
        product = data["items"][0]
        self.assertEqual(product["retailer_key"], "dixy")
        self.assertEqual(product["external_product_id"], "2000538475")
        self.assertEqual(product["product_name"], "Зефир")
        self.assertEqual(product["observations_count"], 1)
        self.assertEqual(product["price_fields"][0]["field_name"], "price_min")
        self.assertEqual(product["price_fields"][0]["raw_value"], 139.9)
        self.assertEqual(product["price_fields"][0]["semantic_role"], "unclassified")

    def test_catalog_facets_include_observed_brands_categories_and_slugs(self):
        facets = list_catalog_facets(self.db, retailer_key="dixy")
        self.assertTrue(facets["available"])
        self.assertEqual(facets["brands"][0]["value"], "Dolchemania")
        values = {item["value"] for item in facets["categories"]}
        self.assertIn("Кондитерские изделия", values)
        self.assertIn("sweets", values)

    def test_catalog_brand_filter_is_exact_and_case_insensitive(self):
        matched = list_confirmed_products(self.db, retailer_key="dixy", brand="dolchemania")
        self.assertEqual(matched["total"], 1)
        rejected = list_confirmed_products(self.db, retailer_key="dixy", brand="Other brand")
        self.assertEqual(rejected["total"], 0)

    def test_catalog_facets_and_brand_filter_are_read_only(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        list_catalog_facets(self.db, retailer_key="dixy")
        list_confirmed_products(self.db, retailer_key="dixy", brand="Dolchemania")
        after = hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.assertEqual(before, after)

    def test_confirmed_product_detail_includes_read_only_observation_history(self):
        catalog = list_confirmed_products(self.db, retailer_key="dixy")
        product_id = catalog["items"][0]["catalog_product_id"]
        detail = get_confirmed_product(self.db, product_id)
        self.assertTrue(detail["available"])
        self.assertEqual(detail["product"]["external_product_id"], "2000538475")
        self.assertEqual(detail["product"]["first_external_id_type"], "string")
        self.assertEqual(detail["observations_total"], 1)
        self.assertEqual(len(detail["observations"]), 1)

        observation = detail["observations"][0]
        self.assertEqual(observation["product_name"], "Зефир")
        self.assertEqual(observation["brand"], "Dolchemania")
        self.assertEqual(observation["uom"], "шт")
        self.assertEqual(observation["category_slug"], "sweets")
        self.assertEqual(observation["category_id"], "cat-17")
        self.assertEqual(observation["source_external_id_field"], "product_id")
        self.assertEqual(observation["source_external_id_type"], "string")
        self.assertEqual(observation["scraped_at_status"], "valid")
        self.assertEqual(observation["source_file_name"], "dixy_products.json")
        self.assertEqual(observation["source_sha256"], "a" * 64)
        self.assertEqual(observation["import_status"], "committed")
        self.assertEqual(observation["source_record_count"], 2)
        self.assertEqual(observation["price_fields"][0]["parsed_decimal_text"], "139.9")
        self.assertEqual(observation["price_fields"][0]["currency_status"], "not_declared")
        self.assertEqual(observation["categories"][0]["label_text"], "Кондитерские изделия")
        self.assertEqual(observation["assets"][0]["asset_url"], "https://cdn.example/image.jpg")
        self.assertEqual(observation["assets"][0]["verification_status"], "unverified")
        self.assertEqual(observation["raw_record"]["features"]["flavor"], "ваниль")

    def test_confirmed_product_includes_dixy_detail_history_read_only(self):
        product_id = self.conn_product_id()
        conn = connect(str(self.db))
        try:
            conn.execute(
                """
                INSERT INTO retailer_product_detail_imports(
                    retailer_key,source_file_name,source_sha256,source_size_bytes,
                    source_mtime_ns,source_mtime_utc,imported_at_utc,source_record_count,
                    committed_record_count,enriched_record_count,identity_only_record_count,
                    import_status
                ) VALUES('dixy','dixy_details.json',?,?,1,?,?,1,1,1,0,'committed')
                """,
                ("c" * 64, 100, "2026-12-02T12:00:00+00:00",
                 "2026-12-03T00:00:00+00:00"),
            )
            detail_import_id = conn.execute(
                "SELECT detail_import_id FROM retailer_product_detail_imports "
                "WHERE source_sha256=?", ("c" * 64,)
            ).fetchone()[0]
            raw = {
                "retailer": "dixy",
                "product_id": "2000538475",
                "url": "https://dixy.ru/product/example/",
                "scraped_at": "2026-12-02T12:00:00+00:00",
                "name": "Зефир &amp; мармелад",
                "description": "Подробное описание из detail stream",
                "price": None,
                "price_currency": "RUB",
            }
            conn.execute(
                """
                INSERT INTO retailer_product_detail_observations(
                    detail_import_id,source_record_index,retailer_key,catalog_product_id,
                    source_external_product_id,source_external_id_type,
                    source_external_id_raw_json,source_product_url,scraped_at_raw,
                    scraped_at_utc,scraped_at_status,detail_record_state,raw_record_json,
                    created_at_utc
                ) VALUES(?,0,'dixy',?,'2000538475','string',?,?,?,
                         '2026-12-02T12:00:00.000000+00:00','valid','enriched',?,
                         '2026-12-03T00:00:00+00:00')
                """,
                (
                    detail_import_id, product_id, '"2000538475"',
                    raw["url"], raw["scraped_at"],
                    json.dumps(raw, ensure_ascii=False),
                ),
            )
            detail_observation_id = int(
                conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            )

            conn.execute(
                """
                INSERT INTO retailer_product_detail_price_observations(
                    detail_observation_id,source_price_index,value_decimal_text,
                    currency_code,price_role,source_label,source_context,evidence_type,
                    visual_visibility_confirmed,parts_match,
                    raw_price_evidence_json,created_at_utc
                ) VALUES(?,0,'41.99','RUB','old','Старая цена',
                         'Старая цена 41 99 ₽','main_product_dom',1,1,?,?)
                """,
                (
                    detail_observation_id,
                    json.dumps({"source": "fixture-old"}, ensure_ascii=False),
                    "2026-12-03T00:00:00+00:00",
                ),
            )
            conn.execute(
                """
                INSERT INTO retailer_product_detail_price_observations(
                    detail_observation_id,source_price_index,value_decimal_text,
                    currency_code,price_role,source_label,source_context,evidence_type,
                    visual_visibility_confirmed,parts_match,
                    raw_price_evidence_json,created_at_utc
                ) VALUES(?,1,'37.79','RUB','current','Цена',
                         'Цена 37 79 ₽','main_product_dom',1,1,?,?)
                """,
                (
                    detail_observation_id,
                    json.dumps({"source": "fixture-current"}, ensure_ascii=False),
                    "2026-12-03T00:00:00+00:00",
                ),
            )
            conn.execute(
                """
                INSERT INTO retailer_product_detail_condition_evidence(
                    detail_observation_id,source_condition_index,condition_text,
                    condition_kind,minimum_quantity,linked_detail_price_observation_id,
                    association_status,raw_condition_evidence_json,created_at_utc
                ) VALUES(?,0,'% от 4 шт.','unknown',NULL,NULL,'unlinked',?,?)
                """,
                (
                    detail_observation_id,
                    json.dumps({"source": "fixture-condition"}, ensure_ascii=False),
                    "2026-12-03T00:00:00+00:00",
                ),
            )
            conn.commit()
        finally:
            conn.close()

        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        data = get_confirmed_product(self.db, product_id)
        after = hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertTrue(data["detail_stream_available"])
        self.assertEqual(data["detail_observations_total"], 1)
        self.assertEqual(len(data["detail_observations"]), 1)
        detail = data["detail_observations"][0]
        self.assertEqual(detail["detail_record_state"], "enriched")
        self.assertEqual(detail["source_file_name"], "dixy_details.json")
        self.assertEqual(detail["source_sha256"], "c" * 64)
        self.assertEqual(detail["raw_record"]["price"], None)
        self.assertEqual(detail["raw_record"]["name"], "Зефир &amp; мармелад")
        self.assertEqual(
            [(item["value_decimal_text"], item["price_role"])
             for item in detail["price_evidence"]],
            [("41.99", "old"), ("37.79", "current")],
        )
        self.assertEqual(
            detail["price_evidence"][0]["raw_evidence"],
            {"source": "fixture-old"},
        )
        self.assertEqual(len(detail["condition_evidence"]), 1)
        self.assertEqual(
            detail["condition_evidence"][0]["condition_text"], "% от 4 шт."
        )
        self.assertEqual(
            detail["condition_evidence"][0]["association_status"], "unlinked"
        )
        self.assertIsNone(
            detail["condition_evidence"][0]["linked_detail_price_observation_id"]
        )
        self.assertEqual(
            detail["condition_evidence"][0]["raw_evidence"],
            {"source": "fixture-condition"},
        )

    def conn_product_id(self):
        conn = sqlite3.connect(self.db)
        try:
            return int(conn.execute(
                "SELECT catalog_product_id FROM retailer_catalog_products "
                "WHERE retailer_key='dixy' LIMIT 1"
            ).fetchone()[0])
        finally:
            conn.close()

    def test_schema_v2_read_model_remains_available_without_detail_tables(self):
        conn = connect(str(self.db))
        try:
            conn.execute("DROP TABLE retailer_product_detail_condition_evidence")
            conn.execute("DROP TABLE retailer_product_detail_price_observations")
            conn.execute("DROP TABLE retailer_product_detail_observations")
            conn.execute("DROP TABLE retailer_product_detail_imports")
            conn.execute(
                "UPDATE retailer_catalog_meta SET meta_value='2' WHERE meta_key='schema_version'"
            )
            conn.commit()
        finally:
            conn.close()

        product_id = self.conn_product_id()
        data = get_confirmed_product(self.db, product_id)
        self.assertTrue(data["available"])
        self.assertFalse(data["detail_stream_available"])
        self.assertEqual(data["detail_observations"], [])
        self.assertEqual(data["detail_observations_total"], 0)


    def test_schema_v3_read_model_remains_available_without_v4_evidence_tables(self):
        conn = connect(str(self.db))
        try:
            conn.execute("DROP TABLE retailer_product_detail_condition_evidence")
            conn.execute("DROP TABLE retailer_product_detail_price_observations")
            conn.execute(
                "UPDATE retailer_catalog_meta SET meta_value='3' WHERE meta_key='schema_version'"
            )
            conn.commit()
        finally:
            conn.close()

        product_id = self.conn_product_id()
        data = get_confirmed_product(self.db, product_id)
        self.assertTrue(data["available"])
        self.assertTrue(data["detail_stream_available"])
        self.assertEqual(data["detail_observations"], [])
        self.assertEqual(data["detail_observations_total"], 0)

    def test_manual_comparison_keeps_cross_retailer_identity_unconfirmed(self):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        try:
            import_cursor = conn.execute(
                """
                INSERT INTO retailer_catalog_imports(
                    retailer_key,source_file_name,source_sha256,source_size_bytes,
                    imported_at_utc,source_record_count,committed_record_count,import_status
                ) VALUES(?,?,?,?,?,?,?,'committed')
                """,
                ("magnit", "magnit_products.json", "b" * 64, 100,
                 "2026-11-28T00:00:00+00:00", 1, 1),
            )
            import_id = int(import_cursor.lastrowid)
            product_cursor = conn.execute(
                """
                INSERT INTO retailer_catalog_products(
                    retailer_key,external_product_id,first_external_id_type,
                    first_seen_at_utc,last_seen_at_utc
                ) VALUES(?,?,?,?,?)
                """,
                ("magnit", "magnit-001", "string", None, None),
            )
            magnit_product_id = int(product_cursor.lastrowid)
            conn.execute(
                """
                INSERT INTO retailer_product_observations(
                    import_id,source_record_index,retailer_key,source_retailer_label,
                    catalog_product_id,identity_status,source_external_product_id,
                    source_external_id_raw_json,source_external_id_type,
                    source_external_id_field,product_name,brand,raw_record_json,created_at_utc
                ) VALUES(?,0,'magnit','magnit',?,'resolved','magnit-001',?,
                         'string','product_id','Зефир','Other brand',?,'2026-11-28T00:00:00+00:00')
                """,
                (import_id, magnit_product_id, json.dumps("magnit-001"),
                 json.dumps({"product_id": "magnit-001", "name": "Зефир"}, ensure_ascii=False)),
            )
            conn.commit()
        finally:
            conn.close()

        dixy_id = list_confirmed_products(self.db, retailer_key="dixy")["items"][0]["catalog_product_id"]
        compared = compare_confirmed_products(self.db, [dixy_id, magnit_product_id])
        self.assertTrue(compared["available"])
        self.assertTrue(compared["manual_selection"])
        self.assertFalse(compared["cross_retailer_identity_confirmed"])
        self.assertEqual(
            [item["retailer_key"] for item in compared["items"]],
            ["dixy", "magnit"],
        )
        self.assertEqual(
            [item["external_product_id"] for item in compared["items"]],
            ["2000538475", "magnit-001"],
        )

    def test_candidate_status_filter_targets_only_observations_with_matching_candidates(self):
        data = list_observations(
            self.db, retailer_key="dixy", candidate_status="unverified"
        )
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["identity_status"], "pending")
        no_matches = list_observations(
            self.db, retailer_key="dixy", candidate_status="collision"
        )
        self.assertEqual(no_matches["total"], 0)

    def test_new_catalog_queries_are_read_only(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        catalog = list_confirmed_products(self.db, retailer_key="dixy")
        product_id = catalog["items"][0]["catalog_product_id"]
        get_confirmed_product(self.db, product_id)
        after = hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.assertEqual(before, after)

    def test_read_connection_rejects_writes_and_leaves_database_bytes_unchanged(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        conn = open_readonly(self.db)
        try:
            self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM retailer_product_observations")
        finally:
            conn.close()
        after = hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.assertEqual(before, after)

    def test_uninstalled_schema_is_reported_without_attempting_migration(self):
        empty = Path(self.temp.name) / "empty.sqlite3"
        conn = sqlite3.connect(empty)
        conn.close()
        result = get_summary(empty)
        self.assertFalse(result["available"])
        self.assertIn("S24 schema is not installed", result["reason"])


if __name__ == "__main__":
    unittest.main()
