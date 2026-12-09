from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from s24.pyaterochka_details_v1 import (
    CONTRACT,
    PyaterochkaDetailContractError,
    validate_pyaterochka_detail_record,
    validate_pyaterochka_detail_source,
)


def make_main_price(rubles: str, kopecks: str, label: str, context: str | None = None):
    return {
        "rubles_text": rubles,
        "kopecks_text": kopecks,
        "label_text": label,
        "context_text": context or f"{label} {rubles} {kopecks} ₽",
        "rubles_html": "<span>" + rubles + "</span>",
        "kopecks_html": "<span>" + kopecks + "</span>",
    }


def make_fallback(value: str = "1549.0"):
    return {
        "value": value,
        "rubles_text": "1 549",
        "kopecks_text": "00",
        "currency": "RUB",
        "basis": "exact_source_product_url_and_id_plus_single_price_meta_and_unique_dom_price_parts",
        "visual_visibility_confirmed": False,
        "confidence": "structured_meta_and_unique_dom_parts",
    }


def make_fallback_diagnostics(external_id: str, source_url: str):
    checks = {
        "no_heading_scoped_main_price": True,
        "exact_source_product_url_and_id": True,
        "exactly_one_price_meta_in_document": True,
        "exactly_one_ruble_dom_node": True,
        "exactly_one_kopeck_dom_node": True,
        "exactly_one_rub_currency_node": True,
        "parsed_meta_price_is_finite": True,
        "parsed_dom_price_is_finite": True,
        "meta_and_dom_prices_match": True,
    }
    return {
        "actual_url": source_url,
        "expected_source_url": source_url,
        "product_id": external_id,
        "source_url_matches": True,
        "product_id_in_actual_path": True,
        "parsed_meta_price": 1549,
        "parsed_dom_price": 1549,
        "visual_visibility_confirmed": False,
        "checks": checks,
    }


def make_record(
    external_id: str,
    name: str,
    *,
    prices: list[dict] | None = None,
    fallback: dict | None = None,
    details_text: str = "",
    brand: str | None = None,
    composition: str | None = None,
    nutrition: dict | None = None,
    attributes: dict | None = None,
    rating: dict | None = None,
):
    source_url = f"https://5ka.ru/product/sample-item--{external_id}/"
    price_evidence = {
        "main_product_visible_prices": prices or [],
        "main_product_price_scope": "after_h1_before_first_add_to_cart",
        "main_product_price_parts_mismatch": False,
        "fallback_product_price": fallback,
        "fallback_product_price_scope": (
            "fallback_exact_url_unique_meta_and_dom_price_parts" if fallback else None
        ),
        "fallback_diagnostics": (
            make_fallback_diagnostics(external_id, source_url) if fallback else {}
        ),
    }
    return {
        "schema_version": 1,
        "contract": CONTRACT,
        "retailer": "5ka",
        "identity": {"external_id": external_id},
        "observation": {
            "source_catalog_file": "pyaterochka_products.json",
            "source_catalog_record_sha256": "a" * 64,
            "source_catalog_scraped_at_raw": "2026-11-27T00:16:44.20298+03:00",
            "details_scraped_at": "2026-12-03T15:28:14.492Z",
            "source_url": source_url,
            "page_text_quality": "main_product_section",
            "unscoped_page_image_count": 4,
        },
        "product": {
            "name": name,
            "brand": brand,
            "product_url": source_url,
            "image_url": "https://catalog-images.x5static.net/product/sample/800x800.jpeg",
            "image_gallery": [
                {
                    "url": "https://catalog-images.x5static.net/product/sample/800x800.jpeg",
                    "alt": name,
                    "position": 1,
                }
            ],
            "composition": composition,
            "nutrition": nutrition,
            "attributes": attributes,
            "rating": rating,
            "details_text": details_text,
        },
        "price_evidence": price_evidence,
    }


def four_product_records():
    loto = make_record(
        "3410715", "Лото Десятое Королевство, 1шт.",
        fallback=make_fallback(),
    )
    loto["observation"]["page_text_quality"] = "title_not_found"

    parmalat = make_record(
        "4314537", "Сметана Parmalat Comfort безлактозная 20% БЗМЖ 300г",
        prices=[make_main_price("169", "99", "Цена")],
        brand="Parmalat",
        composition="сливки нормализованные, ферментный препарат (лактаза), закваска",
        nutrition={"Белки": "2.5", "Жиры": "20.0", "Углеводы": "4.0"},
    )

    rowenta = make_record(
        "4442429", "Машинка для стрижки волос Rowenta",
        prices=[make_main_price("6 999", "99", "Цена")],
        brand="Rowenta",
        attributes={"Вес": "0.29 кг", "Бренд": "Rowenta"},
    )

    agusha = make_record(
        "4415801", "Творожок детский Агуша Малиновый пломбир, 100г",
        prices=[
            make_main_price("41", "99", "Старая цена"),
            make_main_price("37", "79", "Цена"),
        ],
        details_text="Творожок Агуша\n% от 4 шт\n% от 4 шт\nСостав и описание",
        brand="Агуша",
        composition="Творог (молоко нормализованное, закваска), сахар, вода",
        nutrition={"Белки": "7.3", "Жиры": "3.9", "Углеводы": "10.0"},
        attributes={"Вес": "0.1 кг", "Бренд": "Агуша"},
        rating={"value": "4.95", "count": 8827},
    )
    return [loto, parmalat, rowenta, agusha]


class PyaterochkaDetailContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "pyaterochka_details.json"

    def tearDown(self):
        self.temp.cleanup()

    def write_source(self, records: list[dict]) -> str:
        payload = json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.source.write_bytes(payload)
        return hashlib.sha256(payload).hexdigest()

    def test_four_product_sample_preserves_separate_price_evidence(self):
        digest = self.write_source(four_product_records())
        report = validate_pyaterochka_detail_source(
            self.source, expected_sha256=digest, expected_count=4
        )

        self.assertEqual(report["source_record_count"], 4)
        self.assertEqual(report["unique_product_count"], 4)
        self.assertEqual(
            [item["external_product_id"] for item in report["records"]],
            ["3410715", "4314537", "4442429", "4415801"],
        )
        self.assertEqual(report["price_observation_count"], 5)
        self.assertEqual(report["fallback_price_count"], 1)
        self.assertEqual(report["price_role_counts"]["old"], 1)
        self.assertEqual(report["price_role_counts"]["current"], 3)
        self.assertEqual(report["price_role_counts"]["unknown"], 1)

    def test_agusha_old_and_current_prices_are_distinct(self):
        result = validate_pyaterochka_detail_record(four_product_records()[3])
        prices = result["price_observations"]

        self.assertEqual([(p["value"], p["price_role"]) for p in prices], [
            ("41.99", "old"),
            ("37.79", "current"),
        ])
        self.assertIsNone(prices[0]["condition"])
        self.assertIsNone(prices[1]["condition"])

    def test_quantity_condition_is_preserved_but_not_attached_to_price(self):
        result = validate_pyaterochka_detail_record(four_product_records()[3])
        self.assertEqual(len(result["condition_evidence"]), 1)
        condition = result["condition_evidence"][0]
        self.assertEqual(condition["quantity_threshold"], 4)
        self.assertEqual(condition["occurrences"], 2)
        self.assertEqual(condition["association_status"], "unlinked")
        self.assertIn("%", condition["raw_text"])
        self.assertEqual(condition["raw_text_variants"], ["% от 4 шт"])
        self.assertIsNone(condition["price_observation_index"])

    def test_loto_fallback_keeps_visual_visibility_unconfirmed(self):
        result = validate_pyaterochka_detail_record(four_product_records()[0])
        self.assertEqual(len(result["price_observations"]), 1)
        price = result["price_observations"][0]
        self.assertEqual(price["value"], "1549.00")
        self.assertEqual(price["currency"], "RUB")
        self.assertEqual(price["evidence_type"], "structured_meta_and_unique_dom_fallback")
        self.assertFalse(price["visual_visibility_confirmed"])
        self.assertEqual(price["price_role"], "unknown")

    def test_duplicate_product_ids_are_rejected(self):
        rows = four_product_records()
        rows.append(dict(rows[0]))
        self.write_source(rows)
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "duplicate product ID"):
            validate_pyaterochka_detail_source(self.source)

    def test_wrong_contract_is_rejected(self):
        row = four_product_records()[0]
        row["contract"] = "catalog-desk.other-contract"
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "contract"):
            validate_pyaterochka_detail_record(row)

    def test_wrong_retailer_is_rejected(self):
        row = four_product_records()[0]
        row["retailer"] = "dixy"
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "retailer"):
            validate_pyaterochka_detail_record(row)

    def test_non_string_external_id_is_rejected_without_coercion(self):
        row = four_product_records()[0]
        row["identity"]["external_id"] = 3410715
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "identity.external_id"):
            validate_pyaterochka_detail_record(row)

    def test_product_url_must_match_identity_and_observation(self):
        row = four_product_records()[0]
        row["observation"]["source_url"] = "https://5ka.ru/product/other--9999999/"
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "URL path"):
            validate_pyaterochka_detail_record(row)

    def test_timezone_is_required_for_observation_timestamps(self):
        row = four_product_records()[0]
        row["observation"]["details_scraped_at"] = "2026-12-03T15:28:14"
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "timezone"):
            validate_pyaterochka_detail_record(row)

    def test_conflicting_price_parts_are_rejected(self):
        row = four_product_records()[1]
        row["price_evidence"]["main_product_price_parts_mismatch"] = True
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "conflicting"):
            validate_pyaterochka_detail_record(row)

    def test_wrong_expected_sha256_is_rejected(self):
        self.write_source(four_product_records())
        with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
            validate_pyaterochka_detail_source(self.source, expected_sha256="0" * 64)

    def test_boolean_schema_version_is_rejected(self):
        row = four_product_records()[0]
        row["schema_version"] = True
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "schema_version"):
            validate_pyaterochka_detail_record(row)

    def test_fallback_requires_no_heading_scoped_main_price(self):
        row = four_product_records()[0]
        row["price_evidence"]["fallback_diagnostics"]["checks"][
            "no_heading_scoped_main_price"
        ] = False
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "no_heading_scoped_main_price"):
            validate_pyaterochka_detail_record(row)

    def test_fallback_cannot_coexist_with_main_scoped_price(self):
        row = four_product_records()[0]
        row["price_evidence"]["main_product_visible_prices"] = [
            make_main_price("10", "00", "Цена")
        ]
        with self.assertRaisesRegex(PyaterochkaDetailContractError, "no heading-scoped main price"):
            validate_pyaterochka_detail_record(row)

    def test_source_root_must_be_array(self):
        self.source.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "root must be a JSON array"):
            validate_pyaterochka_detail_source(self.source)

    @unittest.skipUnless(
        os.environ.get("PYATEROCHKA_DETAILS_FIXTURE"),
        "Set PYATEROCHKA_DETAILS_FIXTURE to run against the real four-product snapshot",
    )
    def test_real_four_product_snapshot_when_path_is_supplied(self):
        fixture = Path(os.environ["PYATEROCHKA_DETAILS_FIXTURE"])
        report = validate_pyaterochka_detail_source(fixture, expected_count=4)
        self.assertEqual(report["unique_product_count"], 4)
        self.assertEqual(
            {item["external_product_id"] for item in report["records"]},
            {"3410715", "4314537", "4442429", "4415801"},
        )


if __name__ == "__main__":
    unittest.main()
