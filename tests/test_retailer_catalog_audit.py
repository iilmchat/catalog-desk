import hashlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import tools.audit_retailer_catalogs as audit_module
from tools.audit_retailer_catalogs import (
    SourceChangedError,
    as_identifier,
    audit_catalogs,
    identify_retailer,
    identifier_type,
    is_product_record,
    main as audit_main,
    normalized_path,
    parse_decimal,
    parse_timestamp,
    product_identifier,
    read_source_snapshot,
    walk_products,
)


def _reject_constant(value):
    raise AssertionError(f"non-standard JSON constant in output: {value}")


class RetailerCatalogAuditTests(unittest.TestCase):
    def test_retailer_aliases_are_explicit(self):
        self.assertEqual(identify_retailer("Ашан"), "auchan")
        self.assertEqual(identify_retailer("globus"), "globus")
        self.assertEqual(identify_retailer("Пятёрочка"), "5ka")
        self.assertIsNone(identify_retailer("unknown-store"))

    def test_string_identifier_preserves_leading_zeroes_and_suffix(self):
        record = {"product_id": "000000000000744634_ST", "name": "Чипсы"}
        self.assertEqual(product_identifier(record), "000000000000744634_ST")

    def test_walk_products_does_not_yield_nested_product_twice(self):
        nested = {"product_id": "A-1", "name": "Product", "metadata": {"id": "B", "name": "Nested"}}
        self.assertEqual(list(walk_products({"products": [nested]})), [nested])

    def test_walk_products_keeps_records_missing_an_identifier(self):
        row = {"retailer": "globus", "name": "No identifier", "price": 10}
        self.assertEqual(list(walk_products([row])), [row])

    def test_walk_products_keeps_records_missing_a_name(self):
        row = {"product_id": "42", "retailer": "globus", "price": 10}
        self.assertEqual(list(walk_products([row])), [row])

    def test_catalog_envelope_with_retailer_and_name_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "name": "Catalog wrapper", "products": [nested]}
        self.assertEqual(list(walk_products(envelope)), [nested])

    def test_catalog_envelope_without_name_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "products": [nested]}
        self.assertEqual(list(walk_products(envelope)), [nested])

    def test_product_detection_matrix(self):
        with_id = {"product_id": "1", "name": "Milk"}
        name_and_price = {"name": "Bread", "price": 10}
        id_and_context = {"product_id": "2", "price": 20}
        bare_name = {"retailer": "globus", "name": "wrapper"}
        self.assertEqual(list(walk_products([with_id])), [with_id])
        self.assertEqual(list(walk_products([name_and_price])), [name_and_price])
        self.assertEqual(list(walk_products([id_and_context])), [id_and_context])
        self.assertEqual(list(walk_products([bare_name])), [])

    def test_envelope_with_null_context_values_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "name": "Catalog wrapper",
                    "product_id": None, "price": None, "products": [nested]}
        self.assertEqual(list(walk_products(envelope)), [nested])

    def test_envelope_with_name_and_null_price_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "name": "Catalog wrapper",
                    "price": None, "products": [nested]}
        self.assertEqual(list(walk_products(envelope)), [nested])

    def test_envelope_with_empty_string_context_is_not_a_product(self):
        nested = {"product_id": "1", "name": "Milk", "price": 10}
        envelope = {"retailer": "globus", "name": "Catalog wrapper",
                    "price": "", "url": "", "products": [nested]}
        self.assertEqual(list(walk_products(envelope)), [nested])

    def test_invalid_non_empty_price_still_marks_a_product(self):
        row = {"name": "Broken price", "price": "not-a-number"}
        self.assertEqual(list(walk_products([row])), [row])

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
                self.assertEqual(is_product_record(record), expected)

    def test_empty_identifier_values_do_not_create_products(self):
        for value in (None, "", "   ", {}, []):
            with self.subTest(value=value):
                self.assertEqual(list(walk_products([{"name": "x", "product_id": value}])), [])

    def test_invalid_non_empty_identifier_keeps_record_for_diagnostics(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = [
                {"retailer": "globus", "name": "Dict ID", "product_id": {"bad": 1}, "price": 1},
                {"retailer": "globus", "name": "List ID", "product_id": ["x"], "price": 1},
                {"retailer": "globus", "name": "False ID", "product_id": False},
                {"retailer": "globus", "name": "None ID", "product_id": None},
                {"retailer": "globus", "name": "Empty ID", "product_id": ""},
                {"retailer": "globus", "name": "Empty dict ID", "product_id": {}},
                {"retailer": "globus", "name": "Valid ID", "product_id": "0001_ST", "price": 1},
            ]
            (root / "globus_products.json").write_text(json.dumps(payload), encoding="utf-8")
            summary = audit_catalogs([root], [], root / "out")
            self.assertEqual(summary["total_product_records"], 4)
            globus = next(row for row in summary["retailer_summary"] if row["retailer"] == "globus")
            self.assertEqual(globus["unique_ids"], 1)
            self.assertEqual(globus["duplicate_id_groups"], 0)
            anomalies = _read_csv(root / "out" / "anomalies.csv")
            self.assertTrue(any(row["anomaly"] == "boolean_product_id" for row in anomalies))
            self.assertEqual(sum(1 for row in anomalies
                                 if row["anomaly"] == "unsupported_product_id_type"), 2)

    def test_audit_reports_duplicates_prices_ranges_fields_and_unknowns(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            out = Path(temp) / "report"
            payload = [
                {"retailer": "globus", "product_id": "0001_ST", "name": "Chips", "price": 79.99,
                 "price_min": 79.99, "price_max": 87.99, "category_path": ["Акции", "Снеки"],
                 "scraped_at": "2026-11-26T23:28:23.998033+00:00"},
                {"retailer": "globus", "product_id": "0001_ST", "name": "Chips", "price": 79.99,
                 "category_path": ["Акции", "Снеки"], "scraped_at": "2026-11-27T00:00:00Z"},
                {"retailer": "mystery", "product_id": "x-1", "name": "No network", "price_min": 2, "price_max": 1},
                {"retailer": "globus", "name": "Missing ID", "price": 1},
            ]
            source = root / "globus_products.json"
            raw = json.dumps(payload, ensure_ascii=False, indent=2)
            source.write_text(raw, encoding="utf-8")

            summary = audit_catalogs([root], [], out)
            globus = next(row for row in summary["retailer_summary"] if row["retailer"] == "globus")
            unknown = next(row for row in summary["retailer_summary"] if row["retailer"] == "unknown")

            self.assertEqual(summary["total_product_records"], 4)
            self.assertEqual(globus["records"], 3)
            self.assertEqual(globus["unique_ids"], 1)
            self.assertEqual(globus["duplicate_id_groups"], 1)
            self.assertEqual(globus["records_with_primary_price"], 3)
            self.assertEqual(unknown["records"], 1)
            self.assertEqual(globus["missing_id"], 1)
            self.assertTrue(any(row["anomaly"] == "price_min_greater_than_price_max"
                                for row in _read_csv(out / "anomalies.csv")))
            self.assertEqual(source.read_text(encoding="utf-8"), raw, "source file must remain byte-for-byte untouched")
            self.assertEqual(_read_csv(out / "files.csv")[0]["sha256"],
                             hashlib.sha256(source.read_bytes()).hexdigest())
            for name in ("summary.json", "retailer_summary.csv", "field_coverage.csv", "field_types.csv",
                         "identifier_types.csv", "value_distributions.csv", "files.csv",
                         "categories.csv", "price_coverage.csv", "duplicate_ids.csv",
                         "cross_retailer_id_overlaps.csv", "anomalies.csv", "checkpoints.csv"):
                self.assertTrue((out / name).is_file(), name)

    def test_range_only_price_does_not_count_as_primary_current_price(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "dixy_products.json").write_text(json.dumps([
                {"retailer": "dixy", "product_id": "1", "name": "Jam", "price_min": 99, "price_max": 120}
            ]), encoding="utf-8")
            summary = audit_catalogs([root], [], root / "out")
            dixy = next(row for row in summary["retailer_summary"] if row["retailer"] == "dixy")
            self.assertEqual(dixy["records_with_primary_price"], 0)
            self.assertEqual(dixy["records_with_any_price"], 1)
            self.assertEqual(dixy["range_or_old_price_only"], 1)

    def test_checkpoint_jsonl_collects_nested_category_labels(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "globus_products.json").write_text("[]", encoding="utf-8")
            (root / "globus_checkpoint.jsonl").write_text(
                json.dumps({"category": "Акции", "rows": [{"категория": "Снеки"}]}, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            audit_catalogs([root], [], root / "out")
            rows = _read_csv(root / "out" / "checkpoints.csv")
            self.assertEqual(rows[0]["status"], "ok")
            self.assertEqual(rows[0]["parsed_records"], "1")
            self.assertEqual(rows[0]["malformed_lines"], "0")
            categories = json.loads(rows[0]["categories"])
            self.assertEqual(set(categories), {"Акции", "Снеки"})

    def test_checkpoint_jsonl_is_partial_when_a_line_is_corrupted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "globus_products.json").write_text("[]", encoding="utf-8")
            (root / "globus_checkpoint.jsonl").write_text(
                json.dumps({"category": "Акции"}, ensure_ascii=False) + "\n{broken json\n\n",
                encoding="utf-8",
            )
            audit_catalogs([root], [], root / "out")
            row = _read_csv(root / "out" / "checkpoints.csv")[0]
            self.assertEqual(row["status"], "partial")
            self.assertEqual(row["lines"], "2")
            self.assertEqual(row["parsed_records"], "1")
            self.assertEqual(row["malformed_lines"], "1")
            self.assertEqual(json.loads(row["categories"]), ["Акции"])

    def test_price_grammar_accepts_known_formats_and_rejects_garbage(self):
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
                self.assertEqual(parse_decimal(text), expected)
        self.assertEqual(str(parse_decimal("1234567890.12345678901234567890")),
                         "1234567890.12345678901234567890")
        for bad in ("12abc34", "", "   ", "1,234.56", "1 54,00", "79.99.99", "RUB",
                    "--5", "5-", "NaN", "Infinity", True, False, None,
                    float("nan"), float("inf")):
            with self.subTest(text=bad):
                self.assertIsNone(parse_decimal(bad))

    def test_negative_price_is_reported_as_non_positive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "dixy_products.json").write_text(json.dumps([
                {"retailer": "dixy", "product_id": "1", "name": "Negative", "price": "-5,00"},
            ]), encoding="utf-8")
            audit_catalogs([root], [], root / "out")
            anomalies = _read_csv(root / "out" / "anomalies.csv")
            self.assertTrue(any(row["anomaly"] == "non_positive_price" for row in anomalies))
            self.assertFalse(any(row["anomaly"] == "invalid_price_value" for row in anomalies))

    def test_identifier_diagnostics_use_primary_source_type(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = [
                {"retailer": "globus", "product_id": True, "name": "Boolean", "price": 1},
                {"retailer": "globus", "product_id": False, "name": "False", "price": 1},
                {"retailer": "globus", "product_id": None, "name": "None", "price": 1},
                {"retailer": "globus", "product_id": "", "name": "Empty", "price": 1},
                {"retailer": "globus", "product_id": 42, "name": "Integer", "price": 1},
                {"retailer": "globus", "product_id": 1.5, "name": "Float", "price": 1},
                {"retailer": "globus", "product_id": "0007_ST", "name": "String", "price": 1},
                {"retailer": "globus", "product_id": ["a"], "name": "List", "price": 1},
                {"retailer": "globus", "product_id": {"x": 1}, "name": "Dict", "price": 1},
                {"retailer": "globus", "product_id": [1], "sku": "0011_ST", "name": "List plus SKU", "price": 1},
                {"retailer": "globus", "product_id": "A", "id": "B", "name": "Two valid IDs", "price": 1},
            ]
            (root / "globus_products.json").write_text(json.dumps(payload), encoding="utf-8")
            summary = audit_catalogs([root], [], root / "out")
            types = {row["identifier_type"]: int(row["records"])
                     for row in _read_csv(root / "out" / "identifier_types.csv")
                     if row["retailer"] == "globus"}
            self.assertEqual(types["boolean"], 2)
            self.assertEqual(types["missing"], 1)
            self.assertEqual(types["string"], 3)
            self.assertEqual(types["integer"], 1)
            self.assertEqual(types["number"], 1)
            self.assertEqual(types["array"], 2)
            self.assertEqual(types["object"], 1)
            globus = next(row for row in summary["retailer_summary"] if row["retailer"] == "globus")
            self.assertEqual(globus["unique_ids"], 5)
            anomalies = _read_csv(root / "out" / "anomalies.csv")
            self.assertEqual(sum(1 for row in anomalies if row["anomaly"] == "boolean_product_id"), 2)
            self.assertEqual(sum(1 for row in anomalies if row["anomaly"] == "missing_product_id"), 1)
            self.assertTrue(any(row["anomaly"] == "invalid_primary_identifier" for row in anomalies))
            self.assertTrue(any(row["anomaly"] == "unsupported_product_id_type" for row in anomalies))
            self.assertTrue(any(row["anomaly"] == "conflicting_identifier_fields" for row in anomalies))
            duplicate_ids = [row["product_id"] for row in _read_csv(root / "out" / "duplicate_ids.csv")]
            self.assertFalse(any(value.startswith(("[", "{")) for value in duplicate_ids))

    def test_mixed_numeric_and_string_identifier_types_are_diagnosed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "globus_products.json").write_text(json.dumps([
                {"retailer": "globus", "product_id": 42, "name": "Numeric", "price": 1},
                {"retailer": "globus", "product_id": "42", "name": "String", "price": 1},
            ]), encoding="utf-8")
            audit_catalogs([root], [], root / "out")
            anomalies = _read_csv(root / "out" / "anomalies.csv")
            mixed = [row for row in anomalies if row["anomaly"] == "mixed_identifier_types"]
            self.assertEqual(len(mixed), 1)
            self.assertIn("integer", mixed[0]["detail"])
            self.assertIn("string", mixed[0]["detail"])

    def test_non_finite_and_complex_identifiers_are_rejected(self):
        for value in (True, False, None, "", "   ", float("nan"), float("inf"),
                      float("-inf"), ["a"], {"a": 1}, ("a",)):
            with self.subTest(value=value):
                self.assertIsNone(as_identifier(value))
        self.assertEqual(identifier_type(float("nan")), "number")
        self.assertEqual(identifier_type([1]), "array")
        self.assertEqual(identifier_type({"a": 1}), "object")
        self.assertEqual(as_identifier(42), "42")
        self.assertEqual(as_identifier(1.5), "1.5")
        self.assertEqual(as_identifier("0007_ST"), "0007_ST")

    def test_report_paths_never_overwrite_sources_or_checkpoints(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "summary.json"
            raw = json.dumps([{"retailer": "globus", "product_id": "1", "name": "x", "price": 1}])
            source.write_text(raw, encoding="utf-8")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                audit_catalogs([], [source], root)
            self.assertEqual(source.read_text(encoding="utf-8"), raw)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
            self.assertFalse((root / "retailer_summary.csv").exists())

            checkpoint = root / "checkpoints.csv"
            checkpoint.write_text('{"category": "Акции"}\n', encoding="utf-8")
            checkpoint_raw = checkpoint.read_bytes()
            with self.assertRaises(ValueError):
                audit_catalogs([root], [], root)
            self.assertEqual(checkpoint.read_bytes(), checkpoint_raw)

    def test_report_collision_through_hard_link(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            source = root / "globus_products.json"
            raw = json.dumps([{"retailer": "globus", "product_id": "1", "name": "x", "price": 1}]).encode("utf-8")
            source.write_bytes(raw)
            out = Path(temp) / "report"
            out.mkdir()
            alias = out / "summary.json"
            try:
                os.link(source, alias)
            except (OSError, NotImplementedError):
                self.skipTest("hard links are not supported")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                audit_catalogs([root], [], out)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
            self.assertFalse((out / "retailer_summary.csv").exists())

    def test_report_collision_through_symbolic_link(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            source = root / "globus_products.json"
            raw = json.dumps([{"retailer": "globus", "product_id": "1", "name": "x", "price": 1}]).encode("utf-8")
            source.write_bytes(raw)
            out = Path(temp) / "report"
            out.mkdir()
            alias = out / "categories.csv"
            try:
                alias.symlink_to(source)
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links are not supported")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                audit_catalogs([root], [], out)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)

    @unittest.skipUnless(os.name == "nt", "Windows path case rules")
    def test_normalized_paths_follow_windows_case_rules(self):
        self.assertEqual(normalized_path(Path("Report/SUMMARY.JSON")),
                         normalized_path(Path("report/summary.json")))

    def test_source_snapshot_hashes_exactly_the_bytes_read(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.json"
            raw = json.dumps({"retailer": "globus", "products": []}, ensure_ascii=False).encode("utf-8")
            path.write_bytes(raw)
            data, digest = read_source_snapshot(path)
            self.assertEqual(data, raw)
            self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
            self.assertEqual(path.read_bytes(), raw)

    def test_snapshot_detects_change_between_before_and_after_fstat(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "source.json"
            path.write_text('{"ok": true}', encoding="utf-8")
            real = path.stat()
            stable = SimpleNamespace(st_size=real.st_size, st_mtime_ns=real.st_mtime_ns,
                                     st_ino=real.st_ino, st_dev=real.st_dev)
            changed = SimpleNamespace(st_size=real.st_size + 1, st_mtime_ns=real.st_mtime_ns + 1,
                                      st_ino=real.st_ino, st_dev=real.st_dev)
            with mock.patch.object(audit_module.os, "fstat", side_effect=[stable, changed]), \
                    mock.patch.object(audit_module.os, "stat", return_value=changed):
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
            with mock.patch.object(audit_module.os, "fstat", side_effect=[stable, stable]), \
                    mock.patch.object(audit_module.os, "stat", return_value=replaced):
                with self.assertRaises(SourceChangedError):
                    read_source_snapshot(path)

    def test_snapshot_detects_disappearing_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "source.json"
            path.write_text('{"ok": true}', encoding="utf-8")
            with mock.patch.object(audit_module.os, "stat", side_effect=FileNotFoundError("gone")):
                with self.assertRaises(SourceChangedError) as caught:
                    read_source_snapshot(path)
            self.assertIn("disappeared", str(caught.exception))

    def test_parse_timestamp_normalises_to_utc(self):
        expected = datetime(2026, 11, 26, 23, 28, 23, tzinfo=timezone.utc)
        self.assertEqual(parse_timestamp("2026-11-26T23:28:23Z"), expected)
        self.assertEqual(parse_timestamp("2026-11-27T02:28:23+03:00"), expected)
        self.assertEqual(parse_timestamp("2026-11-26T23:28:23"), expected)
        for value in ("2026-11-26T23:28:23Z", "2026-11-27T02:28:23+03:00", "2026-11-26T23:28:23"):
            self.assertEqual(parse_timestamp(value).tzinfo, timezone.utc)
        self.assertIsNone(parse_timestamp(""))
        self.assertIsNone(parse_timestamp("not a date"))

    def test_naive_timestamp_policy_is_documented(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "globus_products.json").write_text("[]", encoding="utf-8")
            summary = audit_catalogs([root], [], root / "out")
            self.assertTrue(any("UTC" in note and "timezone" in note
                                for note in summary["interpretation_notes"]))

    def test_non_standard_json_constants_are_rejected(self):
        for constant in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constant=constant), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                source = root / "globus_products.json"
                raw = f'[{{"retailer": "globus", "product_id": "1", "name": "x", "price": {constant}}}]'
                source.write_text(raw, encoding="utf-8")
                digest = hashlib.sha256(source.read_bytes()).hexdigest()
                summary = audit_catalogs([root], [], root / "out")
                self.assertEqual(summary["total_product_records"], 0)
                self.assertEqual(len(summary["file_errors"]), 1)
                self.assertIn("NonStandardJSONError", summary["file_errors"][0]["error"])
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
                text = (root / "out" / "summary.json").read_text(encoding="utf-8")
                json.loads(text, parse_constant=_reject_constant)

    def _run_cli(self, root: Path, out: Path) -> int:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return audit_main(["--root", str(root), "--out-dir", str(out)])

    def test_cli_exit_code_for_a_valid_file_is_zero(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            (root / "globus_products.json").write_text(json.dumps([
                {"retailer": "globus", "product_id": "1", "name": "Milk", "price": 10},
            ]), encoding="utf-8")
            self.assertEqual(self._run_cli(root, Path(temp) / "out"), 0)

    def test_cli_exit_code_for_a_corrupted_file_is_two(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            (root / "globus_products.json").write_text("{not valid json", encoding="utf-8")
            self.assertEqual(self._run_cli(root, Path(temp) / "out"), 2)

    def test_cli_exit_code_for_valid_and_corrupted_files_is_two(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            (root / "globus_products.json").write_text(json.dumps([
                {"retailer": "globus", "product_id": "1", "name": "Milk", "price": 10},
            ]), encoding="utf-8")
            (root / "broken_products.json").write_text("{not valid json", encoding="utf-8")
            self.assertEqual(self._run_cli(root, Path(temp) / "out"), 2)

    def test_cli_exit_code_without_product_files_is_two(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "input"
            root.mkdir()
            self.assertEqual(self._run_cli(root, Path(temp) / "out"), 2)


def _read_csv(path):
    import csv
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


if __name__ == "__main__":
    unittest.main()
