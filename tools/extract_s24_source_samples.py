#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only sampler for representative retailer product records (S24).

Reads *_products.json files, selects a small deterministic set of raw records,
and writes one JSON report. It never opens SQLite, uses the network, or changes
source files. An --out path that points at a discovered source file is rejected
before anything is written. Python 3.10+, standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator

ALIASES = {
    "auchan": ("auchan", "ашан"),
    "globus": ("globus", "глобус"),
    "dixy": ("dixy", "diksi", "дикси", "dixie"),
    "chizhik": ("chizhik", "chijik", "чижик"),
    "perekrestok": ("perekrestok", "перекресток", "перекрёсток"),
    "5ka": ("5ka", "pyaterochka", "пятерочка", "пятёрочка"),
}
ID_KEYS = ("product_id", "plu", "id", "sku", "offer_id")
DIRECT_PRICE_KEYS = ("price", "order_price", "promo_price", "salePrice", "discountPrice")
OTHER_PRICE_KEYS = ("price_min", "price_max", "old_price", "price_old")
NESTED_PRICE_KEYS = ("current", "price", "regular", "priceRegular", "discount", "discountPrice")
NESTED_PRIMARY_PRICE_KEYS = ("prices.current", "prices.price", "prices.discount", "prices.discountPrice")
NESTED_REFERENCE_PRICE_KEYS = ("prices.regular", "prices.priceRegular")
CHECKPOINT_PATTERN = "*checkpoint*"

# Accepted numeric grammar (kept identical in tools/audit_retailer_catalogs.py):
#   [+-]? ( grouped-integer | digits ) ( [.,] digits )?
# with an optional, explicitly allowed currency token before or after.
# Grouped integers separate groups of exactly three digits with a space,
# NBSP (\u00a0) or narrow NBSP (\u202f). Nothing else is accepted: no letters,
# percent signs, multiple separators or misplaced grouping.
_NUMBER_RE = re.compile(
    r"^(?P<sign>[+-])?"
    r"(?P<integer>\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)"
    r"(?:[.,](?P<fraction>\d+))?$"
)
_CURRENCY_RE = re.compile(r"(?:RUB\.?|RUR\.?|₽|руб\.?|р\.?)", re.IGNORECASE)


class SourceChangedError(OSError):
    """Raised when a source file changes while it is being read."""


class NonStandardJSONError(ValueError):
    """Raised for NaN/Infinity/-Infinity, which are not valid JSON."""


def _reject_json_constant(value: str) -> Any:
    raise NonStandardJSONError(f"non-standard JSON constant is not allowed: {value}")


def parse_json_document(data: bytes) -> Any:
    """Strictly parse JSON bytes (UTF-8 with optional BOM); NaN/Infinity fail."""
    return json.loads(data.decode("utf-8-sig"), parse_constant=_reject_json_constant)


def normalized_path(path: Path) -> str:
    """Absolute path with Windows case rules applied, for safe comparisons."""
    return os.path.normcase(os.path.realpath(os.fspath(path.expanduser())))


def paths_refer_to_same_file(first: Path, second: Path) -> bool:
    """True when both paths are textually equal or provably the same file.

    Existing paths are additionally compared by st_dev/st_ino, which detects
    hard links and symbolic links. If either path is missing, or the
    filesystem does not expose file identity, only the normalized text
    comparison is trusted: different strings are not proof of different files,
    but unavailable identity is not treated as a match either.
    """
    if normalized_path(first) == normalized_path(second):
        return True
    try:
        first_stat = os.stat(first)
        second_stat = os.stat(second)
    except OSError:
        return False
    if not first_stat.st_ino or not second_stat.st_ino:
        return False
    return (first_stat.st_dev, first_stat.st_ino) == (second_stat.st_dev, second_stat.st_ino)


def ensure_output_not_source(out: Path, files: list[Path]) -> None:
    """Reject an output path that would overwrite one of the discovered inputs."""
    for path in files:
        if paths_refer_to_same_file(out, path):
            raise ValueError(f"--out must not point at a source file: {path}")


def _file_identity(info: os.stat_result) -> tuple[int, int] | None:
    # st_ino/st_dev are zero on filesystems that do not expose file identity.
    return (info.st_dev, info.st_ino) if info.st_ino else None


def read_source_snapshot(path: Path) -> tuple[bytes, str]:
    """Read a source once and hash exactly the bytes that were read.

    Returns ``(bytes, sha256)``. Raises SourceChangedError when size,
    modification time or file identity differ before/after the read, or
    between fstat of the open handle and a fresh stat of the path. A JSON
    document must be parsed from the returned bytes, never re-read from disk.
    """
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        data = stream.read()
        after = os.fstat(stream.fileno())
    try:
        current = os.stat(path)
    except OSError as exc:
        raise SourceChangedError(f"source file disappeared while reading: {path}") from exc
    identity_after = _file_identity(after)
    identity_current = _file_identity(current)
    changed = (
        before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or _file_identity(before) != identity_after
        or len(data) != after.st_size
        or current.st_size != after.st_size
        or current.st_mtime_ns != after.st_mtime_ns
        or (identity_after is not None and identity_current is not None and identity_after != identity_current)
    )
    if changed:
        raise SourceChangedError(f"source file changed while reading: {path}")
    return data, hashlib.sha256(data).hexdigest()


def token(value: Any) -> str:
    return re.sub(r"[^a-zа-яё0-9]+", "", str(value or "").casefold())


def identify_retailer(value: Any) -> str | None:
    """Return the canonical retailer for an explicit source value, if known."""
    t = token(value)
    if not t:
        return None
    for retailer, names in ALIASES.items():
        if t in {token(x) for x in names}:
            return retailer
    return None


def retailer_from_filename(filename: str) -> str | None:
    stem = token(re.sub(r"_products$", "", Path(filename).stem, flags=re.I))
    for retailer, names in ALIASES.items():
        if stem in {token(x) for x in names}:
            return retailer
    return None


def retailer_for(value: Any, filename: str) -> str:
    """Resolve a retailer: explicit values strictly, filename only when absent.

    An explicitly stated but unknown retailer stays ``unknown``; it is never
    replaced by a retailer guessed from the filename.
    """
    if value is not None and str(value).strip():
        return identify_retailer(value) or "unknown"
    return retailer_from_filename(filename) or "unknown"


def identifier_value(value: Any) -> str | None:
    """Convert a supported scalar identifier to text; never call str() blindly.

    Strings keep leading zeroes and suffixes, integers are rendered explicitly,
    finite floats keep their exact text form. Boolean, complex, non-finite and
    container values are not identifiers.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(value) if math.isfinite(value) else None
    return None


def identifier(record: dict[str, Any]) -> str | None:
    for key in ID_KEYS:
        converted = identifier_value(record.get(key))
        if converted is not None:
            return converted
    return None


def is_meaningful(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


def has_context(record: dict[str, Any]) -> bool:
    """True when a product-context key holds a meaningful value.

    An invalid but non-empty price still counts: the record must be visible so
    it can be diagnosed later. ``None``, empty strings and empty containers do
    not create context.
    """
    return any(is_meaningful(record.get(k)) for k in
               ("url", "product_url", "image_url", "price", "prices",
                "category_path", "category_slug", "category_name"))


def has_id_field(record: dict[str, Any]) -> bool:
    """True when a raw ID field is non-empty, even if its type is unsupported.

    Such a record is kept for diagnostics; identifier() still rejects the value.
    """
    return any(is_meaningful(record.get(key)) for key in ID_KEYS)


def is_product(record: Any) -> bool:
    if not isinstance(record, dict):
        return False
    has_name = any(record.get(k) is not None and str(record.get(k)).strip() for k in ("name", "title"))
    has_identifier = identifier(record) is not None
    context = has_context(record)
    has_marker = has_id_field(record) or context
    return (has_name and has_marker) or (has_identifier and context)


def walk_products(node: Any, pointer: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    if isinstance(node, dict):
        if is_product(node):
            yield (pointer or "/"), node
            return
        for key, value in node.items():
            escaped = str(key).replace("~", "~0").replace("/", "~1")
            yield from walk_products(value, pointer + "/" + escaped)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk_products(value, pointer + "/" + str(index))


def _strip_currency(text: str) -> str:
    prefix = _CURRENCY_RE.match(text)
    if prefix:
        text = text[prefix.end():].strip()
    suffix = _CURRENCY_RE.search(text)
    if suffix and suffix.end() == len(text):
        text = text[:suffix.start()].strip()
    return text


def number(value: Any) -> Decimal | None:
    """Parse a price with the strict shared grammar, preserving Decimal digits."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            result = Decimal(str(value))
        except InvalidOperation:
            return None
        return result if result.is_finite() else None
    text = _strip_currency(str(value).strip())
    match = _NUMBER_RE.fullmatch(text)
    if not match:
        return None
    integer = re.sub(r"[ \u00a0\u202f]", "", match.group("integer"))
    fraction = match.group("fraction")
    normalized = f"{match.group('sign') or ''}{integer}" + (f".{fraction}" if fraction else "")
    try:
        result = Decimal(normalized)
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def price_values(record: dict[str, Any]) -> dict[str, Any]:
    """All supported top-level and nested price fields, mirroring the audit tool."""
    values = {key: record.get(key) for key in (*DIRECT_PRICE_KEYS, *OTHER_PRICE_KEYS) if key in record}
    prices = record.get("prices")
    if isinstance(prices, dict):
        for key in NESTED_PRICE_KEYS:
            if key in prices:
                values[f"prices.{key}"] = prices.get(key)
    return values


def price_facts(record: dict[str, Any]) -> dict[str, Any]:
    values = price_values(record)
    present_direct = [key for key in (*DIRECT_PRICE_KEYS, *NESTED_PRIMARY_PRICE_KEYS)
                      if key in values and number(values[key]) is not None]
    pmin = number(values.get("price_min")) if "price_min" in values else None
    pmax = number(values.get("price_max")) if "price_max" in values else None
    any_price = any(number(value) is not None for value in values.values())
    if pmin is not None and pmax is not None:
        bounds = "equal_bounds" if pmin == pmax else "unequal_bounds"
    elif pmin is not None or pmax is not None:
        bounds = "one_sided_bound"
    else:
        bounds = None
    reference_keys = ("old_price", "price_old", *NESTED_REFERENCE_PRICE_KEYS)
    return {
        "direct_price_fields": present_direct,
        "has_any_price": any_price,
        "bounds_kind": bounds,
        "has_old_or_reference_price": any(number(values.get(key)) is not None for key in reference_keys),
    }


def select_samples(entries: list[dict[str, Any]], maximum: int) -> list[dict[str, Any]]:
    """Select at most *maximum* samples, distributing reasons fairly across files.

    Each entry is a dict with file, sha256, pointer, index and record. Baseline
    samples come from every file first; every following reason is taken from
    the file with the fewest selected samples, so one large file cannot
    automatically exclude representative records from the other files while
    slots are free.

    Limitation: when there are more files than ``maximum``, only the earliest
    files (in discovery order) receive baseline samples. Later files cannot be
    represented until the limit allows it; the result stays deterministic and
    never exceeds ``maximum``.
    """
    if maximum < 1:
        return []
    per_file: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        per_file.setdefault(entry["file"], []).append(entry)
    file_order = list(per_file)
    chosen: list[dict[str, Any]] = []
    chosen_keys: set[tuple[str, str]] = set()
    chosen_per_file: Counter[str] = Counter()

    def add(entry: dict[str, Any], reason: str) -> None:
        key = (entry["file"], entry["pointer"])
        if key in chosen_keys:
            for sample in chosen:
                if (sample["source_file"], sample["source_record_locator"]) == key:
                    if reason not in sample["sample_reasons"]:
                        sample["sample_reasons"].append(reason)
                    break
            return
        if len(chosen) >= maximum:
            return
        chosen.append({
            "source_file": entry["file"],
            "source_file_sha256": entry["sha256"],
            "source_record_locator": entry["pointer"],
            "record_index_in_walk": entry["index"],
            "sample_reasons": [reason],
            "source_record": entry["record"],
        })
        chosen_keys.add(key)
        chosen_per_file[entry["file"]] += 1

    for file in file_order:
        if per_file[file]:
            add(per_file[file][0], "first_record_baseline")

    targets = [
        ("identified_id", lambda r: identifier(r) is not None),
        ("identity_pending_no_id", lambda r: identifier(r) is None),
        ("direct_price_field", lambda r: bool(price_facts(r)["direct_price_fields"])),
        ("equal_price_bounds", lambda r: price_facts(r)["bounds_kind"] == "equal_bounds"),
        ("unequal_price_bounds", lambda r: price_facts(r)["bounds_kind"] == "unequal_bounds"),
        ("missing_price", lambda r: not price_facts(r)["has_any_price"]),
        ("old_or_promo_price", lambda r: price_facts(r)["has_old_or_reference_price"]
         or any(number(r.get(k)) is not None for k in ("promo_price", "discount_percent"))),
    ]
    for reason, predicate in targets:
        if len(chosen) >= maximum:
            break
        best: tuple[tuple[int, int, int], dict[str, Any]] | None = None
        for file_index, file in enumerate(file_order):
            for entry_index, entry in enumerate(per_file[file]):
                if (entry["file"], entry["pointer"]) in chosen_keys:
                    continue
                if not predicate(entry["record"]):
                    continue
                rank = (chosen_per_file[file], file_index, entry_index)
                if best is None or rank < best[0]:
                    best = (rank, entry)
        if best is not None:
            add(best[1], reason)
    return chosen


def discover_input_files(root: Path, pattern: str) -> tuple[list[Path], list[Path]]:
    """Return (product files, all input files including checkpoint files)."""
    products = sorted(p.resolve() for p in root.rglob(pattern) if p.is_file())
    inputs = set(products)
    inputs.update(p.resolve() for p in root.rglob(CHECKPOINT_PATTERN) if p.is_file())
    return products, sorted(inputs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract small read-only raw samples for S24 adapter design.")
    parser.add_argument("--root", type=Path, required=True, help="Root directory containing *_products.json")
    parser.add_argument("--out", type=Path, required=True, help="Output JSON path")
    parser.add_argument("--pattern", default="*_products.json")
    parser.add_argument("--max-per-retailer", type=int, default=8)
    args = parser.parse_args(argv)
    if args.max_per_retailer < 1 or args.max_per_retailer > 20:
        parser.error("--max-per-retailer must be between 1 and 20")
    root = args.root.expanduser().resolve()
    if not root.is_dir():
        parser.error(f"root directory does not exist: {root}")

    files, input_files = discover_input_files(root, args.pattern)
    try:
        ensure_output_not_source(args.out, input_files)
    except ValueError as exc:
        parser.error(str(exc))
    output: dict[str, Any] = {
        "contract": "catalog-desk.s24-source-samples",
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "read_only": True,
        "sqlite_accessed": False,
        "network_accessed": False,
        "source_files_modified": False,
        "root": str(root),
        "files_found": len(files),
        "file_errors": [],
        "retailers": {},
    }
    entries_by_retailer: dict[str, list[dict[str, Any]]] = {}
    for path in files:
        try:
            data, digest = read_source_snapshot(path)
            document = parse_json_document(data)
        except SourceChangedError as exc:
            output["file_errors"].append({"file": str(path), "error": f"SourceChangedError: {exc}"})
            continue
        except (OSError, UnicodeError, json.JSONDecodeError, NonStandardJSONError) as exc:
            output["file_errors"].append({"file": str(path), "error": f"{type(exc).__name__}: {exc}"})
            continue
        records = list(walk_products(document))
        top_retailer = document.get("retailer") if isinstance(document, dict) else None
        file_default = retailer_for(top_retailer, path.name)
        grouped: dict[str, list[dict[str, Any]]] = {}
        for index, (pointer, record) in enumerate(records):
            explicit = record.get("retailer")
            retailer = retailer_for(explicit, path.name) if explicit is not None and str(explicit).strip() else file_default
            grouped.setdefault(retailer, []).append({
                "file": str(path),
                "sha256": digest,
                "pointer": pointer,
                "index": index,
                "record": record,
            })
        if not grouped:
            grouped[file_default] = []
        for retailer, entries in grouped.items():
            bucket = output["retailers"].setdefault(retailer, {"files": [], "record_count": 0, "samples": []})
            bucket["files"].append({"name": path.name, "sha256": digest, "bytes": len(data), "records": len(entries)})
            bucket["record_count"] += len(entries)
            entries_by_retailer.setdefault(retailer, []).extend(entries)

    for retailer, entries in entries_by_retailer.items():
        output["retailers"][retailer]["samples"] = select_samples(entries, args.max_per_retailer)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    total_samples = sum(len(v["samples"]) for v in output["retailers"].values())
    print(f"Files: {len(files)}; retailers: {len(output['retailers'])}; samples: {total_samples}; errors: {len(output['file_errors'])}")
    print(f"Output: {args.out.resolve()}")
    return 0 if files and not output["file_errors"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
