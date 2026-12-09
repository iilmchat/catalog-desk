"""Tests for tools/extract_s24_source_samples.py.

Only temporary files and directories are used; no production SQLite database
or user catalog directory is touched.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import tools.extract_s24_source_samples as sample_module
from tools.audit_retailer_catalogs import is_product_record as audit_is_product_record
from tools.extract_s24_source_samples import (
    SourceChangedError,
    has_context,
    has_id_field,
    identifier,
    identifier_value,
    is_product,
    main,
    number,
    price_facts,
    read_source_snapshot,
    retailer_for,
    select_samples,
    walk_products,
)


def run_main(argv):
    with contextlib.redirect_stdout(io.StringIO()):
        return main(argv)


def entries_for(records, file_name):
    return [
        {"file": file_name, "sha256": "0" * 64, "pointer": f"/{index}", "index": index, "record": record}
        for index, record in enumerate(records)
    ]


def _reject_constant(value):
    raise AssertionError(f"non-standard JSON constant in output: {value}")


class RetailerResolutionTests(unittest.TestCase):
    def test_six_supported_retailers_are_recognised(self):
        cases = {
            "auchan": "auchan", "ашан": "auchan",
            "globus": "globus", "глобус": "globus",
            "dixy": "dixy", "дикси": "dixy",
            "chizhik": "chizhik", "чижик": "chizhik",
            "perekrestok": "perekrestok", "перекрёсток": "perekrestok",
            "5ka": "5ka", "пятёрочка": "5ka",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(retailer_for(value, "unrelated.json"), expected)

    def test_unknown_explicit_retailer_is_not_replaced_by_filename(self):
        self.assertEqual(retailer_for("mystery", "globus_products.json"), "unknown")

    def test_filename_is_used_only_when_retailer_is_absent(self):
        self.assertEqual(retailer_for(None, "globus_products.json"), "globus")
        self.assertEqual(retailer_for("", "dixy_products.json"), "dixy")
        self.assertEqual(retailer_for(None, "unrelated.json"), "unknown")


class IdentifierAndProductTests(unittest.TestCase):
    def test_string_identifier_keeps_zeroes_and_suffix(self):
        self.assertEqual(identifier({"product_id": "000000000000744634_ST"}), "000000000000744634_ST")

    def test_boolean_identifier_is_rejected_but_alternative_sku_is_kept(self):
        self.assertIsNone(identifier({"product_id": True}))
        self.assertEqual(identifier({"product_id": True, "sku": "0007_ST"}), "0007_ST")

    def test_identifier_accepts_only_supported_scalar_types(self):
        self.assertEqual(identifier({"product_id": 42}), "42")
        self.assertEqual(identifier({"product_id": 1.5}), "1.5")
        for bad in (True, False, None, "", "   ", float("nan"), float("inf"),
                    float("-inf"), ["a"], {"a": 1}, ("a",)):
            with self.subTest(value=bad):
                self.assertIsNone(identifier_value(bad))
        self.assertEqual(identifier({"product_id": ["a"], "sku": "0009_ST"}), "0009_ST")

    def test_products_without_name_or_id_are_detected(self):
        self.assertTrue(is_product({"name": "Only name", "price": 10}))
        self.assertTrue(is_product({"product_id": "1", "price": 10}))
        self.assertFalse(is_product({"name": "Only name"}))
        self.assertFalse(is_product({"product_id": "1"}))
        self.assertFalse(is_product({"price": 10}))
        self.assertFalse(is_product("not a dict"))

    def test_catalog_envelope_with_retailer_and_name_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "name": "Catalog wrapper", "products": [nested]}
        self.assertFalse(is_product(envelope))
        self.assertEqual(list(walk_products(envelope)), [("/products/0", nested)])

    def test_catalog_envelope_without_name_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "products": [nested]}
        self.assertEqual([record for _, record in walk_products(envelope)], [nested])

    def test_envelope_with_null_context_values_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "name": "Catalog wrapper",
                    "product_id": None, "price": None, "products": [nested]}
        self.assertFalse(is_product(envelope))
        self.assertEqual([record for _, record in walk_products(envelope)], [nested])

    def test_envelope_with_name_and_null_price_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "name": "Catalog wrapper",
                    "price": None, "products": [nested]}
        self.assertFalse(is_product(envelope))
        self.assertEqual([record for _, record in walk_products(envelope)], [nested])

    def test_empty_string_context_is_not_meaningful(self):
        self.assertFalse(has_context({"price": "", "url": ""}))
        self.assertFalse(has_context({"price": None}))
        self.assertTrue(has_context({"price": "not-a-number"}))
        self.assertTrue(has_context({"prices": {"current": 5}}))

    def test_invalid_non_empty_price_still_marks_a_product(self):
        row = {"name": "Broken price", "price": "not-a-number"}
        self.assertTrue(is_product(row))
        self.assertEqual([record for _, record in walk_products([row])], [row])

    def test_nested_product_is_not_yielded_twice(self):
        nested = {"product_id": "A", "name": "A", "price": 1,
                  "metadata": {"id": "B", "name": "B", "price": 2}}
        self.assertEqual([record for _, record in walk_products({"products": [nested]})], [nested])

    def test_invalid_non_empty_identifier_is_still_a_product(self):
        cases = [
            ({"name": "Dict ID", "product_id": {"bad": 1}}, True),
            ({"name": "List ID", "product_id": ["x"]}, True),
            ({"name": "False ID", "product_id": False}, True),
            ({"name": "None ID", "product_id": None}, False),
            ({"name": "Empty ID", "product_id": ""}, False),
            ({"name": "Blank ID", "product_id": "   "}, False),
            ({"name": "Empty dict ID", "product_id": {}}, False),
            ({"name": "Empty list ID", "product_id": []}, False),
            ({"name": "Valid ID", "product_id": "0001_ST", "price": 1}, True),
        ]
        for record, expected in cases:
            with self.subTest(record=record):
                self.assertEqual(is_product(record), expected)
        self.assertIsNone(identifier({"name": "Dict ID", "product_id": {"bad": 1}}))
        self.assertTrue(has_id_field({"product_id": False}))
        self.assertFalse(has_id_field({"product_id": {}}))

    def test_invalid_identifier_record_is_walked_once(self):
        outer = {"name": "Outer", "product_id": {"bad": 1},
                 "metadata": {"product_id": "inner", "name": "Inner", "price": 1}}
        self.assertEqual([record for _, record in walk_products([outer])], [outer])

    def test_envelope_with_null_id_still_finds_nested_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "name": "Catalog wrapper",
                    "product_id": None, "products": [nested]}
        self.assertEqual([record for _, record in walk_products(envelope)], [nested])

    def test_audit_and_sampler_agree_on_product_classification(self):
        records = [
            {"name": "Dict ID", "product_id": {"bad": 1}},
            {"name": "List ID", "product_id": ["x"]},
            {"name": "False ID", "product_id": False},
            {"name": "None ID", "product_id": None},
            {"name": "Empty ID", "product_id": ""},
            {"name": "Empty dict ID", "product_id": {}},
            {"name": "Valid ID", "product_id": "0001_ST", "price": 1},
            {"product_id": "0002_ST", "price": 1},
            {"name": "Name and price", "price": 10},
            {"retailer": "globus", "name": "wrapper"},
            {"name": "Broken price", "price": "not-a-number"},
        ]
        for record in records:
            with self.subTest(record=record):
                self.assertEqual(audit_is_product_record(record), is_product(record), record)

    def test_json_pointer_escapes_slash_and_tilde(self):
        document = {"a/b": {"c~d": [{"product_id": "1", "name": "Product", "price": 1}]}}
        [(pointer, record)] = list(walk_products(document))
        self.assertEqual(pointer, "/a~1b/c~0d/0")
        self.assertEqual(record["product_id"], "1")


class PriceTests(unittest.TestCase):
    def test_number_grammar_accepts_known_formats_and_rejects_garbage(self):
        accepted = {
            "79.99": Decimal("79.99"),
            "79,99": Decimal("79.99"),
            "1 549,00": Decimal("1549.00"),
            "1\u00a0549,00": Decimal("1549.00"),
            "1\u202f549,00": Decimal("1549.00"),
            "1 549,00 RUB": Decimal("1549.00"),
            "₽ 1 549,00": Decimal("1549.00"),
            "1 549,00 руб.": Decimal("1549.00"),
            "+79,99": Decimal("79.99"),
            "-79,99": Decimal("-79.99"),
            "1 549": Decimal("1549"),
        }
        for text, expected in accepted.items():
            with self.subTest(text=text):
                self.assertEqual(number(text), expected)
        self.assertEqual(str(number("1234567890.12345678901234567890")),
                         "1234567890.12345678901234567890")
        for bad in ("12abc34", "", "   ", "1,234.56", "1 54,00", "79.99.99", "RUB",
                    "--5", "5-", "NaN", "Infinity", True, False, None,
                    float("nan"), float("inf")):
            with self.subTest(text=bad):
                self.assertIsNone(number(bad))

    def test_nested_prices_match_audit_semantics(self):
        cases = {
            "prices.current": ({"prices": {"current": "79.99"}}, True, True, False),
            "prices.price": ({"prices": {"price": "79.99"}}, True, True, False),
            "prices.discount": ({"prices": {"discount": "79.99"}}, True, True, False),
            "prices.discountPrice": ({"prices": {"discountPrice": "79.99"}}, True, True, False),
            "prices.regular": ({"prices": {"regular": "99.99"}}, False, True, True),
            "prices.priceRegular": ({"prices": {"priceRegular": "99.99"}}, False, True, True),
        }
        for field, (record, direct, any_price, reference) in cases.items():
            with self.subTest(field=field):
                facts = price_facts(record)
                self.assertEqual(bool(facts["direct_price_fields"]), direct)
                self.assertEqual(facts["has_any_price"], any_price)
                self.assertEqual(facts["has_old_or_reference_price"], reference)
                if direct:
                    self.assertIn(field, facts["direct_price_fields"])
                else:
                    self.assertNotIn(field, facts["direct_price_fields"])

    def test_nested_and_top_level_prices_coexist(self):
        facts = price_facts({"price": 10, "old_price": 12, "prices": {"current": 8, "regular": 9}})
        self.assertIn("price", facts["direct_price_fields"])
        self.assertIn("prices.current", facts["direct_price_fields"])
        self.assertTrue(facts["has_any_price"])
        self.assertTrue(facts["has_old_or_reference_price"])

    def test_missing_range_and_reference_only_prices(self):
        missing = price_facts({"name": "x"})
        self.assertEqual(missing["direct_price_fields"], [])
        self.assertFalse(missing["has_any_price"])
        self.assertFalse(missing["has_old_or_reference_price"])
        ranged = price_facts({"price_min": 1, "price_max": 2})
        self.assertEqual(ranged["direct_price_fields"], [])
        self.assertTrue(ranged["has_any_price"])
        self.assertEqual(ranged["bounds_kind"], "unequal_bounds")
        self.assertEqual(price_facts({"price_min": 2, "price_max": 2})["bounds_kind"], "equal_bounds")
        reference = price_facts({"old_price": 5})
        self.assertEqual(reference["direct_price_fields"], [])
        self.assertTrue(reference["has_any_price"])
        self.assertTrue(reference["has_old_or_reference_price"])


class SelectionTests(unittest.TestCase):
    def test_selection_never_exceeds_limit(self):
        records = [{"product_id": f"P{i}", "name": f"p{i}", "price": 10} for i in range(20)]
        samples = select_samples(entries_for(records, "a.json"), maximum=3)
        self.assertLessEqual(len(samples), 3)
        self.assertEqual(len({(s["source_file"], s["source_record_locator"]) for s in samples}), len(samples))

    def test_more_files_than_limit_is_capped_and_deterministic(self):
        entries = []
        for file_index in range(5):
            records = [{"product_id": f"F{file_index}-{i}", "name": "x", "price": 10} for i in range(3)]
            entries += entries_for(records, f"f{file_index}.json")
        first = select_samples(entries, maximum=3)
        second = select_samples(entries, maximum=3)
        keys = [(s["source_file"], s["source_record_locator"]) for s in first]
        self.assertEqual(len(first), 3)
        self.assertEqual(keys, [(s["source_file"], s["source_record_locator"]) for s in second])
        self.assertEqual(len(set(keys)), len(keys))
        self.assertLess(len({file for file, _ in keys}), 5)

    def test_baseline_from_every_file_when_files_fit_limit(self):
        entries = (entries_for([{"product_id": "A", "name": "a", "price": 1}], "a.json")
                   + entries_for([{"product_id": "B", "name": "b", "price": 1}], "b.json"))
        samples = select_samples(entries, maximum=8)
        baseline_files = {s["source_file"] for s in samples if "first_record_baseline" in s["sample_reasons"]}
        self.assertEqual(baseline_files, {"a.json", "b.json"})

    def test_second_file_is_not_excluded_when_slots_remain(self):
        file_a = [{"product_id": f"A{i}", "name": f"a{i}", "price": 10} for i in range(10)]
        file_b = [{"name": "b0"}] + [{"product_id": "B1", "name": "b1", "price_min": 5, "price_max": 5}]
        file_b += [{"product_id": f"B{i}", "name": f"b{i}", "price": 10} for i in range(2, 10)]
        entries = entries_for(file_a, "a.json") + entries_for(file_b, "b.json")
        samples = select_samples(entries, maximum=8)
        self.assertLessEqual(len(samples), 8)
        self.assertTrue(
            any(s["source_file"] == "b.json" and "equal_price_bounds" in s["sample_reasons"] for s in samples),
            "representative sample from the second file was dropped",
        )


class ExtractorMainTests(unittest.TestCase):
    def _write(self, root: Path, name: str, payload) -> Path:
        path = root / name
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def test_invalid_identifier_value_is_preserved_in_sample(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            self._write(root, "globus_products.json",
                       [{"name": "Dict ID", "product_id": {"bad": 1}}])
            out = Path(temp) / "out" / "samples.json"
            self.assertEqual(run_main(["--root", str(root), "--out", str(out)]), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            bucket = data["retailers"]["globus"]
            self.assertEqual(bucket["record_count"], 1)
            self.assertEqual(bucket["samples"][0]["source_record"]["product_id"], {"bad": 1})

    def test_sample_limit_is_independent_per_retailer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            self._write(root, "globus_products.json",
                       [{"product_id": f"G{i}", "name": f"g{i}", "price": 10} for i in range(10)])
            self._write(root, "dixy_products.json",
                       [{"product_id": f"D{i}", "name": f"d{i}", "price": 10} for i in range(10)])
            out = Path(temp) / "out" / "samples.json"
            self.assertEqual(run_main(["--root", str(root), "--out", str(out), "--max-per-retailer", "2"]), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(set(data["retailers"]), {"globus", "dixy"})
            for bucket in data["retailers"].values():
                self.assertEqual(len(bucket["samples"]), 2)

    def test_mixed_retailer_file_is_not_assigned_to_the_first_record(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            self._write(root, "globus_products.json", {
                "retailer": "globus",
                "products": [
                    {"product_id": "g1", "name": "G1", "price": 10},
                    {"retailer": "dixy", "product_id": "d1", "name": "D1", "price": 20},
                    {"retailer": "mystery", "product_id": "m1", "name": "M1", "price": 30},
                ],
            })
            out = Path(temp) / "out" / "samples.json"
            self.assertEqual(run_main(["--root", str(root), "--out", str(out)]), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["retailers"]["globus"]["record_count"], 1)
            self.assertEqual(data["retailers"]["dixy"]["record_count"], 1)
            self.assertEqual(data["retailers"]["unknown"]["record_count"], 1)

    def test_output_must_not_be_one_of_the_input_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            source = self._write(root, "globus_products.json",
                                 [{"product_id": "1", "name": "x", "price": 1}])
            raw = source.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    main(["--root", str(root), "--out", str(source)])
            self.assertEqual(caught.exception.code, 2)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
            self.assertEqual(source.read_bytes(), raw)

    def test_output_must_not_be_a_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            self._write(root, "globus_products.json", [{"product_id": "1", "name": "x", "price": 1}])
            checkpoint = root / "globus_checkpoint.jsonl"
            raw = '{"category": "Акции"}\n'.encode("utf-8")
            checkpoint.write_bytes(raw)
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    main(["--root", str(root), "--out", str(checkpoint)])
            self.assertEqual(caught.exception.code, 2)
            self.assertEqual(checkpoint.read_bytes(), raw)

    def test_output_must_not_be_a_hard_link_to_a_product(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            source = self._write(root, "globus_products.json",
                                 [{"product_id": "1", "name": "x", "price": 1}])
            alias = Path(temp) / "alias.json"
            try:
                os.link(source, alias)
            except (OSError, NotImplementedError):
                self.skipTest("hard links are not supported")
            raw = source.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    main(["--root", str(root), "--out", str(alias)])
            self.assertEqual(caught.exception.code, 2)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)

    def test_output_must_not_be_a_hard_link_to_a_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            self._write(root, "globus_products.json", [{"product_id": "1", "name": "x", "price": 1}])
            checkpoint = root / "globus_checkpoint.jsonl"
            raw = b'{"category": "A"}\n'
            checkpoint.write_bytes(raw)
            alias = Path(temp) / "alias.jsonl"
            try:
                os.link(checkpoint, alias)
            except (OSError, NotImplementedError):
                self.skipTest("hard links are not supported")
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    main(["--root", str(root), "--out", str(alias)])
            self.assertEqual(caught.exception.code, 2)
            self.assertEqual(checkpoint.read_bytes(), raw)

    def test_output_must_not_be_a_symbolic_link_to_a_product(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            source = self._write(root, "globus_products.json",
                                 [{"product_id": "1", "name": "x", "price": 1}])
            alias = Path(temp) / "alias.json"
            try:
                alias.symlink_to(source)
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links are not supported")
            raw = source.read_bytes()
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    main(["--root", str(root), "--out", str(alias)])
            self.assertEqual(source.read_bytes(), raw)

    @unittest.skipUnless(os.name == "nt", "Windows path case rules")
    def test_output_collision_is_case_insensitive_on_windows(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            source = self._write(root, "globus_products.json",
                                 [{"product_id": "1", "name": "x", "price": 1}])
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    main(["--root", str(root), "--out", str(source).upper()])
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)

    def test_report_records_sha256_of_the_source_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            source = self._write(root, "globus_products.json",
                                 [{"product_id": "1", "name": "x", "price": "79,99"}])
            out = Path(temp) / "out" / "samples.json"
            self.assertEqual(run_main(["--root", str(root), "--out", str(out)]), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            file_row = data["retailers"]["globus"]["files"][0]
            self.assertEqual(file_row["sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertEqual(file_row["bytes"], source.stat().st_size)

    def test_non_standard_json_constants_are_rejected_without_partial_report(self):
        for constant in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constant=constant), tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / "input"
                root.mkdir()
                source = root / "globus_products.json"
                source.write_text(f'[{{"product_id": "1", "name": "x", "price": {constant}}}]',
                                  encoding="utf-8")
                digest = hashlib.sha256(source.read_bytes()).hexdigest()
                out = Path(temp) / "out" / "samples.json"
                self.assertEqual(run_main(["--root", str(root), "--out", str(out)]), 2)
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
                data = json.loads(out.read_text(encoding="utf-8"), parse_constant=_reject_constant)
                self.assertEqual(len(data["file_errors"]), 1)
                self.assertIn("NonStandardJSONError", data["file_errors"][0]["error"])

    def test_corrupted_json_is_reported_and_inputs_stay_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            good = self._write(root, "globus_products.json",
                               [{"product_id": "1", "name": "x", "price": 1}])
            broken = root / "broken_products.json"
            broken.write_text("{not valid json", encoding="utf-8")
            before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (good, broken)}
            out = Path(temp) / "out" / "samples.json"
            self.assertEqual(run_main(["--root", str(root), "--out", str(out)]), 2)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(len(data["file_errors"]), 1)
            self.assertIn("broken_products.json", data["file_errors"][0]["file"])
            self.assertIn("globus", data["retailers"])
            for path, digest in before.items():
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, str(path))

    def test_snapshot_detects_change_between_before_and_after_fstat(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "source.json"
            path.write_text('{"ok": true}', encoding="utf-8")
            real = path.stat()
            stable = SimpleNamespace(st_size=real.st_size, st_mtime_ns=real.st_mtime_ns,
                                     st_ino=real.st_ino, st_dev=real.st_dev)
            changed = SimpleNamespace(st_size=real.st_size + 1, st_mtime_ns=real.st_mtime_ns + 1,
                                      st_ino=real.st_ino, st_dev=real.st_dev)
            with mock.patch.object(sample_module.os, "fstat", side_effect=[stable, changed]), \
                    mock.patch.object(sample_module.os, "stat", return_value=changed):
                with self.assertRaises(SourceChangedError):
                    read_source_snapshot(path)

    def test_snapshot_detects_replacement_at_path(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "source.json"
            path.write_text('{"ok": true}', encoding="utf-8")
            real = path.stat()
            stable = SimpleNamespace(st_size=real.st_size, st_mtime_ns=real.st_mtime_ns,
                                     st_ino=real.st_ino, st_dev=real.st_dev)
            replaced = SimpleNamespace(st_size=real.st_size, st_mtime_ns=real.st_mtime_ns,
                                       st_ino=real.st_ino + 1, st_dev=real.st_dev)
            with mock.patch.object(sample_module.os, "fstat", side_effect=[stable, stable]), \
                    mock.patch.object(sample_module.os, "stat", return_value=replaced):
                with self.assertRaises(SourceChangedError):
                    read_source_snapshot(path)

    def test_snapshot_detects_disappearing_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "source.json"
            path.write_text('{"ok": true}', encoding="utf-8")
            with mock.patch.object(sample_module.os, "stat", side_effect=FileNotFoundError("gone")):
                with self.assertRaises(SourceChangedError) as caught:
                    read_source_snapshot(path)
            self.assertIn("disappeared", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
