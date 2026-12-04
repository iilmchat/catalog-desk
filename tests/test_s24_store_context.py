import unittest

from s24.store_context_v1 import (
    MAGNIT_SOURCE_SHA256, MAGNIT_SOURCE_RECORD_COUNT, MAGNIT_STORE_CODE,
    resolve_store_context, resolve_store_context_for_import,
)


class MagnitStoreContextTests(unittest.TestCase):
    def test_reviewed_store_mapping_is_bound_to_exact_source_snapshot(self):
        context = resolve_store_context(
            "magnit", MAGNIT_SOURCE_SHA256, MAGNIT_STORE_CODE,
            source_record_count=MAGNIT_SOURCE_RECORD_COUNT, import_status="committed",
        )
        self.assertIsNotNone(context)
        self.assertEqual(context["store_name"], "Краснодар 2 Дзержинского")
        self.assertEqual(context["address"], "Краснодарский край, Краснодар г, им. Дзержинского ул, дом № 42")
        self.assertEqual(context["regional_center_code"], "237000")
        self.assertEqual(context["scope"], "single_store_snapshot")

    def test_import_mapping_requires_committed_exact_hash_and_counts(self):
        context = resolve_store_context_for_import(
            "magnit", MAGNIT_SOURCE_SHA256, MAGNIT_SOURCE_RECORD_COUNT,
            MAGNIT_SOURCE_RECORD_COUNT, "committed",
        )
        self.assertIsNotNone(context)
        self.assertIsNone(resolve_store_context_for_import(
            "magnit", "0" * 64, MAGNIT_SOURCE_RECORD_COUNT,
            MAGNIT_SOURCE_RECORD_COUNT, "committed",
        ))
        self.assertIsNone(resolve_store_context_for_import(
            "magnit", MAGNIT_SOURCE_SHA256, MAGNIT_SOURCE_RECORD_COUNT,
            MAGNIT_SOURCE_RECORD_COUNT - 1, "committed",
        ))
        self.assertIsNone(resolve_store_context_for_import(
            "magnit", MAGNIT_SOURCE_SHA256, MAGNIT_SOURCE_RECORD_COUNT,
            MAGNIT_SOURCE_RECORD_COUNT, "staged",
        ))

    def test_raw_store_code_must_be_exact_string(self):
        for retailer, sha, code in (
            ("dixy", MAGNIT_SOURCE_SHA256, MAGNIT_STORE_CODE),
            ("magnit", "0" * 64, MAGNIT_STORE_CODE),
            ("magnit", MAGNIT_SOURCE_SHA256, 992301),
            ("magnit", MAGNIT_SOURCE_SHA256, "992302"),
        ):
            with self.subTest(retailer=retailer, sha=sha, code=code):
                self.assertIsNone(resolve_store_context(retailer, sha, code))


if __name__ == "__main__":
    unittest.main()
