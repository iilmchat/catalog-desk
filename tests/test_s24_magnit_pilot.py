import json
import tempfile
import unittest
from pathlib import Path

from tools.s24_magnit_pilot import (
    RETAILER,
    SOURCE_RETAILER_VALUE,
    EXPECTED_SOURCE_SHA256,
    EXPECTED_SOURCE_RECORDS,
    canonical_magnit_document,
    iter_json_array,
    validate_magnit_source,
    write_canonical_jsonl,
)


class MagnitCanonicalTests(unittest.TestCase):
    def sample(self, **extra):
        row = {
            "retailer": "magnit",
            "product_id": "123456",
            "store_code": "992301",
            "name": "Тестовый товар",
            "price": 99.5,
            "old_price": 120.0,
            "category_id": "cat-1",
            "category_slug": "cat-1",
            "image_url": "https://example.com/image.jpg",
            "url": "https://magnit.ru/product/123456",
            "in_stock": True,
            "stock_limit": 10,
            "rating": 4.5,
            "scraped_at": "2026-11-27T11:04:23+00:00",
        }
        row.update(extra)
        return row

    def test_string_id_and_retailer_are_preserved(self):
        row = self.sample()
        doc = canonical_magnit_document(row, 0, "magnit_products.json", "a" * 64)
        self.assertEqual(doc["retailer"], RETAILER)
        self.assertEqual(doc["source_retailer_value"], SOURCE_RETAILER_VALUE)
        self.assertEqual(doc["identity"]["external_id"], "123456")
        self.assertEqual(doc["identity"]["source_id_raw"], "123456")
        self.assertEqual(doc["source_record_raw"], row)

    def test_price_and_old_price_are_separate_unclassified_fields(self):
        doc = canonical_magnit_document(self.sample(), 0, "x.json", "a" * 64)
        self.assertEqual(doc["price_fields"]["price"]["raw_value"], 99.5)
        self.assertEqual(doc["price_fields"]["old_price"]["raw_value"], 120.0)
        self.assertEqual(doc["price_fields"]["price"]["semantic_role"], "unclassified")
        self.assertEqual(doc["price_fields"]["old_price"]["semantic_role"], "unclassified")
        self.assertIsNone(doc["commercial"]["currency"])

    def test_category_id_and_slug_are_preserved_separately(self):
        doc = canonical_magnit_document(
            self.sample(category_id="id-1", category_slug="slug-1"),
            0, "x.json", "a" * 64,
        )
        self.assertEqual(doc["categories"]["source_id"], "id-1")
        self.assertEqual(doc["categories"]["source_slug"], "slug-1")
        self.assertIsNone(doc["categories"]["source_path"])
        self.assertIsNone(doc["categories"]["source_name"])

    def test_null_image_is_preserved(self):
        doc = canonical_magnit_document(
            self.sample(image_url=None), 0, "x.json", "a" * 64
        )
        self.assertIsNone(doc["links"]["image_url_raw"])
        self.assertEqual(doc["links"]["image_url_classification"], "missing")

    def test_magnit_image_hosts_are_asset_candidates(self):
        urls = (
            "https://images-foodtech.magnit.ru/Vjlv5zAs/image.webp",
            "https://storage.yandexcloud.net/bucket/image.jpg",
            "https://img-dostavka.storage.yandexcloud.net/catalog/uf/image.webp",
        )
        for url in urls:
            with self.subTest(url=url):
                doc = canonical_magnit_document(
                    self.sample(image_url=url), 0, "x.json", "a" * 64
                )
                self.assertEqual(
                    doc["links"]["image_url_classification"], "asset_candidate"
                )



    def test_missing_price_fields_are_not_materialized(self):
        row = self.sample()
        del row["old_price"]
        doc = canonical_magnit_document(row, 0, "x.json", "a" * 64)
        self.assertNotIn("old_price", doc["price_fields"])

    def test_null_price_state_is_distinct(self):
        doc = canonical_magnit_document(
            self.sample(old_price=None), 0, "x.json", "a" * 64
        )
        self.assertEqual(doc["price_fields"]["old_price"]["state"], "null")

    def test_invalid_ids_rejected(self):
        for value in (None, "", " ", 123, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    canonical_magnit_document(
                        self.sample(product_id=value), 0, "x.json", "a" * 64
                    )

    def test_wrong_retailer_rejected(self):
        with self.assertRaises(ValueError):
            canonical_magnit_document(
                self.sample(retailer="other"), 0, "x.json", "a" * 64
            )


class MagnitProfileTests(unittest.TestCase):
    def test_reviewed_snapshot_constants(self):
        self.assertEqual(EXPECTED_SOURCE_RECORDS, 21126)
        self.assertEqual(RETAILER, "magnit")
        self.assertEqual(SOURCE_RETAILER_VALUE, "magnit")
        self.assertEqual(len(EXPECTED_SOURCE_SHA256), 64)

    def test_profile_reports_storage_observation_totals(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "source.json"
            path.write_text(
                json.dumps([{"retailer": "magnit", "product_id": "42"}]),
                encoding="utf-8",
            )
            profile = validate_magnit_source(
                path, expected_sha256=None, expected_count=None,
                enforce_reviewed_profile=False,
            )
            self.assertEqual(profile["expected_category_observation_count"], 0)
            self.assertEqual(profile["expected_asset_observation_count"], 1)
            self.assertEqual(profile["image_url_classifications"], {"missing": 1})

    def test_duplicate_ids_detected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "source.json"
            rows = [
                {"retailer": "magnit", "product_id": "1"},
                {"retailer": "magnit", "product_id": "1"},
            ]
            path.write_text(json.dumps(rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                validate_magnit_source(
                    path, expected_sha256=None, expected_count=None,
                    enforce_reviewed_profile=False,
                )

    def test_wrong_retailer_detected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "source.json"
            path.write_text(
                json.dumps([{"retailer": "other", "product_id": "1"}]),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Unexpected retailer"):
                validate_magnit_source(
                    path, expected_sha256=None, expected_count=None,
                    enforce_reviewed_profile=False,
                )

    def test_non_object_array_item_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "source.json"
            path.write_text("[1]", encoding="utf-8")
            with self.assertRaises(ValueError):
                list(iter_json_array(path))

    def test_hash_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "source.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                validate_magnit_source(
                    path, expected_sha256="0" * 64,
                    expected_count=None, enforce_reviewed_profile=False,
                )

    def test_jsonl_writer_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "source.json"
            output = Path(td) / "output.jsonl"
            source.write_text("[]", encoding="utf-8")
            output.write_text("keep", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                write_canonical_jsonl(source, output, {"source_sha256": "x", "source_record_count": 0})
            self.assertEqual(output.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
