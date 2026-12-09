#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only structural audit for multi-retailer *_products.json exports.

The tool never opens SQLite, never makes network requests, and never modifies
source catalog/checkpoint files. Only report files are written to --out-dir.
Compatible with Python 3.10+ and the standard library only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

RETAILERS = {
    "auchan": ("auchan", "ашан"),
    "globus": ("globus", "глобус"),
    "dixy": ("dixy", "diksi", "дикси", "dixie"),
    "chizhik": ("chizhik", "chijik", "чижик"),
    "perekrestok": ("perekrestok", "перекресток", "перекрёсток"),
    "5ka": ("5ka", "pyaterochka", "пятерочка", "пятёрочка"),
}

ID_KEYS = ("product_id", "plu", "id", "sku", "offer_id")
NAME_KEYS = ("name", "title")
PRIMARY_PRICE_KEYS = ("price", "order_price", "promo_price", "salePrice", "discountPrice")
OTHER_PRICE_KEYS = ("old_price", "price_old", "price_min", "price_max")
ALL_PRICE_KEYS = PRIMARY_PRICE_KEYS + OTHER_PRICE_KEYS

REPORT_FILENAMES = (
    "summary.json",
    "retailer_summary.csv",
    "field_coverage.csv",
    "field_types.csv",
    "identifier_types.csv",
    "value_distributions.csv",
    "files.csv",
    "categories.csv",
    "price_coverage.csv",
    "duplicate_ids.csv",
    "cross_retailer_id_overlaps.csv",
    "anomalies.csv",
    "checkpoints.csv",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalise_token(value: Any) -> str:
    return re.sub(r"[^a-zа-яё0-9]+", "", str(value or "").casefold())


def identify_retailer(value: Any) -> str | None:
    token = normalise_token(value)
    if not token:
        return None
    for retailer, aliases in RETAILERS.items():
        if token in {normalise_token(alias) for alias in aliases}:
            return retailer
    return None


def retailer_from_path(path: Path) -> str | None:
    # Exact alias token matching avoids accidental matches in unrelated names.
    stem = re.sub(r"_products$", "", path.stem, flags=re.IGNORECASE)
    parts = [normalise_token(part) for part in (*path.parts, stem)]
    for retailer, aliases in RETAILERS.items():
        known = {normalise_token(alias) for alias in aliases}
        if any(part in known for part in parts):
            return retailer
    return None


def as_identifier(value: Any) -> str | None:
    """Convert a supported scalar identifier to text; never call str() blindly.

    Strings keep leading zeroes and suffixes, integers are rendered explicitly,
    finite floats keep their exact text form. Boolean, non-finite and container
    values are not identifiers.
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


def primary_identifier(record: dict[str, Any]) -> tuple[str | None, Any]:
    """Return the first non-null identifier field in the source, before conversion."""
    for key in ID_KEYS:
        if key in record and record.get(key) is not None:
            return key, record.get(key)
    return None, None


def identifier_type(value: Any) -> str:
    """Classify a raw identifier value, keeping Boolean distinct from missing."""
    if value is None:
        return "missing"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def identifier_source_type(record: dict[str, Any]) -> str:
    """Type of the raw field that product_identifier() actually uses."""
    for key in ID_KEYS:
        value = record.get(key)
        if as_identifier(value) is not None:
            return identifier_type(value)
    return "missing"


def product_identifier(record: dict[str, Any]) -> str | None:
    for key in ID_KEYS:
        if key in record:
            value = as_identifier(record.get(key))
            if value is not None:
                return value
    return None


def product_name(record: dict[str, Any]) -> str | None:
    for key in NAME_KEYS:
        value = record.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def is_product_record(node: dict[str, Any]) -> bool:
    """Recognise a product row even when its identifier or name is missing.

    A bare ``retailer`` key is not a product marker: catalog envelopes often
    carry it together with a name, and treating them as products would stop the
    walk before their nested product rows. Context keys count only when their
    value is meaningful; an invalid but non-empty price still counts so the
    record can be diagnosed later.
    """
    markers = {
        "product_id", "plu", "id", "sku", "offer_id",
        "url", "product_url", "image_url", "price", "prices",
        "category_path", "category_slug", "category_name",
    }
    non_id_markers = markers - set(ID_KEYS)
    has_identifier = product_identifier(node) is not None
    has_name = product_name(node) is not None
    has_context = any(is_meaningful(node.get(key)) for key in non_id_markers)
    has_marker = any(is_meaningful(node.get(key)) for key in markers)
    return (has_name and has_marker) or (has_identifier and has_context)


def walk_products(node: Any) -> Iterable[dict[str, Any]]:
    """Yield product-like dictionaries once, without descending into a product."""
    if isinstance(node, dict):
        if is_product_record(node):
            yield node
            return
        for value in node.values():
            yield from walk_products(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk_products(value)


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


def ensure_reports_do_not_overwrite_sources(out_dir: Path, sources: Iterable[Path]) -> None:
    """Reject any planned report path that would overwrite source data."""
    source_list = list(sources)
    for name in REPORT_FILENAMES:
        report = out_dir / name
        for source in source_list:
            if paths_refer_to_same_file(report, source):
                raise ValueError(f"report file {report} would overwrite source data {source}")


class SourceChangedError(OSError):
    """Raised when a source file changes while it is being read."""


class NonStandardJSONError(ValueError):
    """Raised for NaN/Infinity/-Infinity, which are not valid JSON."""


def _reject_json_constant(value: str) -> Any:
    raise NonStandardJSONError(f"non-standard JSON constant is not allowed: {value}")


def parse_json_document(data: bytes) -> Any:
    """Strictly parse JSON bytes (UTF-8 with optional BOM); NaN/Infinity fail."""
    return json.loads(data.decode("utf-8-sig"), parse_constant=_reject_json_constant)


def _file_identity(info: os.stat_result) -> tuple[int, int] | None:
    # st_ino/st_dev are zero on filesystems that do not expose file identity.
    return (info.st_dev, info.st_ino) if info.st_ino else None


def file_size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None


def read_source_snapshot(path: Path) -> tuple[bytes, str]:
    """Read a source once and hash exactly the bytes that were read.

    Returns ``(bytes, sha256)``. Raises SourceChangedError when size,
    modification time or file identity differ before/after the read, or
    between fstat of the open handle and a fresh stat of the path. The JSON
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


def is_meaningful(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


# Accepted numeric grammar (kept identical in tools/extract_s24_source_samples.py):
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


def _strip_currency(text: str) -> str:
    prefix = _CURRENCY_RE.match(text)
    if prefix:
        text = text[prefix.end():].strip()
    suffix = _CURRENCY_RE.search(text)
    if suffix and suffix.end() == len(text):
        text = text[:suffix.start()].strip()
    return text


def parse_decimal(value: Any) -> Decimal | None:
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


def nested_price_values(record: dict[str, Any]) -> dict[str, Any]:
    values = {key: record.get(key) for key in ALL_PRICE_KEYS if key in record}
    prices = record.get("prices")
    if isinstance(prices, dict):
        for key in ("current", "price", "regular", "priceRegular", "discount", "discountPrice"):
            if key in prices:
                values[f"prices.{key}"] = prices.get(key)
    return values


def has_primary_price(record: dict[str, Any]) -> bool:
    values = nested_price_values(record)
    for key in PRIMARY_PRICE_KEYS:
        if key in values and parse_decimal(values[key]) is not None:
            return True
    for key in ("prices.current", "prices.price", "prices.discount", "prices.discountPrice"):
        if key in values and parse_decimal(values[key]) is not None:
            return True
    return False


def has_any_price(record: dict[str, Any]) -> bool:
    return any(parse_decimal(value) is not None for value in nested_price_values(record).values())


def parse_timestamp(value: Any) -> datetime | None:
    """Parse an ISO timestamp and always return it in UTC.

    A timestamp without an explicit timezone is interpreted as UTC, not as
    local time. If real sources ever use naive local time, that must be raised
    as a separate question rather than guessed here.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def category_label(record: dict[str, Any]) -> str | None:
    path = record.get("category_path")
    if isinstance(path, list):
        parts = [str(x).strip() for x in path if x is not None and str(x).strip()]
        if parts:
            return " > ".join(parts)
    elif isinstance(path, str) and path.strip():
        return path.strip()
    for key in ("category_name", "category", "category_slug"):
        value = record.get(key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            return str(value).strip()
    return None


def discover_product_files(roots: list[Path], explicit_files: list[Path], pattern: str) -> list[Path]:
    found: set[Path] = set()
    for file_path in explicit_files:
        path = file_path.expanduser().resolve()
        if path.is_file():
            found.add(path)
    for root in roots:
        resolved = root.expanduser().resolve()
        if resolved.is_file():
            if resolved.match(pattern):
                found.add(resolved)
            continue
        if resolved.is_dir():
            found.update(p.resolve() for p in resolved.rglob(pattern) if p.is_file())
    return sorted(found)


def discover_checkpoint_files(roots: list[Path], pattern: str) -> list[Path]:
    found: set[Path] = set()
    for root in roots:
        resolved = root.expanduser().resolve()
        if resolved.is_file() and fnmatch_name(resolved.name, pattern):
            found.add(resolved)
        elif resolved.is_dir():
            found.update(p.resolve() for p in resolved.rglob(pattern) if p.is_file())
    return sorted(found)


def fnmatch_name(name: str, pattern: str) -> bool:
    # Kept tiny and explicit; supports normal shell-style checkpoint patterns.
    import fnmatch
    return fnmatch.fnmatch(name.casefold(), pattern.casefold())


def collect_checkpoint_categories(node: Any, categories: set[str]) -> None:
    """Collect raw category labels from common checkpoint structures."""
    if isinstance(node, dict):
        for key in ("category", "category_name", "category_slug", "категория"):
            value = node.get(key)
            if isinstance(value, (str, int, float)) and str(value).strip():
                categories.add(str(value).strip())
            elif isinstance(value, dict):
                label = value.get("name") or value.get("title") or value.get("slug")
                if label is not None and str(label).strip():
                    categories.add(str(label).strip())
        path = node.get("category_path")
        if isinstance(path, list):
            label = " > ".join(str(part).strip() for part in path if part is not None and str(part).strip())
            if label:
                categories.add(label)
        for value in node.values():
            if isinstance(value, (dict, list)):
                collect_checkpoint_categories(value, categories)
    elif isinstance(node, list):
        for value in node:
            collect_checkpoint_categories(value, categories)


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: csv_value(row.get(key)) for key in fields})


def csv_value(value: Any) -> Any:
    if isinstance(value, (list, dict, tuple, set)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return value


def audit_catalogs(
    roots: list[Path],
    explicit_files: list[Path],
    out_dir: Path,
    pattern: str = "*_products.json",
    checkpoint_pattern: str = "*checkpoint*",
) -> dict[str, Any]:
    files = discover_product_files(roots, explicit_files, pattern)
    checkpoints = discover_checkpoint_files(roots, checkpoint_pattern)
    out_dir = out_dir.expanduser().resolve()
    ensure_reports_do_not_overwrite_sources(out_dir, [*files, *checkpoints])
    out_dir.mkdir(parents=True, exist_ok=True)

    retailer_records: Counter[str] = Counter()
    retailer_ids: dict[str, set[str]] = defaultdict(set)
    retailer_id_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    identifier_source_types: dict[tuple[str, str], set[str]] = defaultdict(set)
    field_presence: Counter[tuple[str, str]] = Counter()
    field_non_null: Counter[tuple[str, str]] = Counter()
    field_types: Counter[tuple[str, str, str]] = Counter()
    identifier_types: Counter[tuple[str, str]] = Counter()
    value_counts: Counter[tuple[str, str, str]] = Counter()
    category_counts: Counter[tuple[str, str]] = Counter()
    price_counts: Counter[str] = Counter()
    date_values: dict[str, list[datetime]] = defaultdict(list)
    anomalies: list[dict[str, Any]] = []
    file_rows: list[dict[str, Any]] = []
    file_hash_counts: Counter[str] = Counter()
    file_errors: list[dict[str, Any]] = []
    cross_retailer_ids: dict[str, set[str]] = defaultdict(set)
    total_records = 0

    for path in files:
        try:
            data, sha = read_source_snapshot(path)
            document = parse_json_document(data)
            records = list(walk_products(document))
        except SourceChangedError as exc:
            file_errors.append({"file": str(path), "error": f"SourceChangedError: {exc}"})
            file_rows.append({"file": str(path), "bytes": None, "sha256": None, "records": 0,
                              "retailer": "unreadable", "status": "error"})
            continue
        except (OSError, UnicodeError, json.JSONDecodeError, NonStandardJSONError) as exc:
            file_errors.append({"file": str(path), "error": f"{type(exc).__name__}: {exc}"})
            file_rows.append({"file": str(path), "bytes": file_size(path),
                              "sha256": None, "records": 0, "retailer": "unreadable", "status": "error"})
            continue

        file_hash_counts[sha] += 1
        top_retailer = identify_retailer(document.get("retailer")) if isinstance(document, dict) else None
        path_retailer = retailer_from_path(path)
        file_retailers: Counter[str] = Counter()
        file_record_count = len(records)
        total_records += file_record_count

        for index, record in enumerate(records):
            record_retailer_value = record.get("retailer")
            if is_meaningful(record_retailer_value):
                # An explicit but unsupported retailer must stay unknown; do not
                # silently override source data from the directory or filename.
                retailer = identify_retailer(record_retailer_value) or "unknown"
            elif isinstance(document, dict) and is_meaningful(document.get("retailer")):
                retailer = top_retailer or "unknown"
            else:
                retailer = path_retailer or "unknown"
            identifier = product_identifier(record)
            name = product_name(record)
            retailer_records[retailer] += 1
            file_retailers[retailer] += 1
            primary_key, primary_raw = primary_identifier(record)
            id_type = identifier_type(primary_raw)
            identifier_types[(retailer, id_type)] += 1
            for key, value in record.items():
                field_name = str(key)
                field_presence[(retailer, field_name)] += 1
                value_type = ("null" if value is None else "boolean" if isinstance(value, bool) else
                              "string" if isinstance(value, str) else
                              "integer" if isinstance(value, int) else
                              "number" if isinstance(value, float) else
                              "array" if isinstance(value, list) else
                              "object" if isinstance(value, dict) else type(value).__name__)
                field_types[(retailer, field_name, value_type)] += 1
                if is_meaningful(value):
                    field_non_null[(retailer, field_name)] += 1
                if field_name in {"uom", "package_type", "price_style", "currency", "currency_code", "category_slug"} and is_meaningful(value):
                    rendered = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False) if isinstance(value, (dict, list)) else str(value)
                    value_counts[(retailer, field_name, rendered)] += 1

            if id_type == "boolean":
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "boolean_product_id",
                                  "detail": f"{primary_key}={primary_raw!r}"})
            elif id_type == "number":
                if isinstance(primary_raw, float) and not math.isfinite(primary_raw):
                    anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                      "product_id": identifier, "anomaly": "non_finite_product_id",
                                      "detail": f"{primary_key}={primary_raw!r}"})
                else:
                    anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                      "product_id": identifier, "anomaly": "unusual_product_id_type",
                                      "detail": id_type})
            elif id_type in {"array", "object"} or id_type not in {"string", "integer", "missing"}:
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "unsupported_product_id_type",
                                  "detail": f"{primary_key}={id_type}"})
            elif primary_raw is not None and as_identifier(primary_raw) is None:
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "invalid_primary_identifier",
                                  "detail": f"{primary_key}={primary_raw!r}"})
            valid_id_fields = [(key, value) for key in ID_KEYS
                               if (value := as_identifier(record.get(key))) is not None]
            if len({value for _, value in valid_id_fields}) > 1:
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "conflicting_identifier_fields",
                                  "detail": ", ".join(f"{key}={value!r}" for key, value in valid_id_fields)})
            if identifier is None:
                if id_type == "missing":
                    anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                      "product_id": None, "anomaly": "missing_product_id", "detail": None})
            else:
                retailer_ids[retailer].add(identifier)
                retailer_id_groups[(retailer, identifier)].append({"name": name, "file": str(path), "index": index})
                if retailer != "unknown":
                    cross_retailer_ids[identifier].add(retailer)
                source_type = identifier_source_type(record)
                previous_types = identifier_source_types[(retailer, identifier)]
                if previous_types and source_type not in previous_types:
                    anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                      "product_id": identifier, "anomaly": "mixed_identifier_types",
                                      "detail": f"{identifier!r}: {','.join(sorted(previous_types | {source_type}))}"})
                previous_types.add(source_type)
            if name is None:
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "missing_name", "detail": None})

            if has_primary_price(record):
                price_counts[(retailer, "primary_price")] += 1
            if has_any_price(record):
                price_counts[(retailer, "any_price_field")] += 1
            if not has_any_price(record):
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "missing_any_price", "detail": None})
            elif not has_primary_price(record):
                price_counts[(retailer, "range_or_old_price_only")] += 1

            pmin = parse_decimal(record.get("price_min")) if "price_min" in record else None
            pmax = parse_decimal(record.get("price_max")) if "price_max" in record else None
            if pmin is not None and pmax is not None and pmin > pmax:
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "price_min_greater_than_price_max",
                                  "detail": f"{pmin}>{pmax}"})
            for key, value in nested_price_values(record).items():
                parsed_price = parse_decimal(value)
                if is_meaningful(value) and parsed_price is None:
                    anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                      "product_id": identifier, "anomaly": "invalid_price_value",
                                      "detail": f"{key}={value!r}"})
                elif parsed_price is not None and parsed_price <= 0:
                    anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                      "product_id": identifier, "anomaly": "non_positive_price",
                                      "detail": f"{key}={value!r}"})

            category = category_label(record)
            if category:
                category_counts[(retailer, category)] += 1
            else:
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "missing_category", "detail": None})

            timestamp = parse_timestamp(record.get("scraped_at"))
            if timestamp:
                date_values[retailer].append(timestamp)
            elif record.get("scraped_at") is not None:
                anomalies.append({"retailer": retailer, "file": str(path), "record_index": index,
                                  "product_id": identifier, "anomaly": "invalid_scraped_at", "detail": str(record.get("scraped_at"))})

        file_retailer_label = ",".join(sorted(file_retailers)) if file_retailers else (top_retailer or path_retailer or "unknown")
        file_rows.append({"file": str(path), "bytes": len(data), "sha256": sha,
                          "records": file_record_count, "retailer": file_retailer_label,
                          "status": "ok"})

    retailer_names = sorted(set(retailer_records) | {"auchan", "globus", "dixy", "chizhik", "perekrestok", "5ka", "unknown"})
    retailer_summary: list[dict[str, Any]] = []
    for retailer in retailer_names:
        total = retailer_records[retailer]
        ids = retailer_ids[retailer]
        groups = [(rid, rows) for (chain, rid), rows in retailer_id_groups.items() if chain == retailer and len(rows) > 1]
        duplicate_extra = sum(len(rows) - 1 for _, rows in groups)
        date_list = date_values.get(retailer, [])
        retailer_summary.append({
            "retailer": retailer,
            "records": total,
            "unique_ids": len(ids),
            "missing_id": sum(1 for row in anomalies if row["retailer"] == retailer and row["anomaly"] == "missing_product_id"),
            "duplicate_id_groups": len(groups),
            "duplicate_extra_rows": duplicate_extra,
            "records_with_primary_price": price_counts[(retailer, "primary_price")],
            "records_with_any_price": price_counts[(retailer, "any_price_field")],
            "range_or_old_price_only": price_counts[(retailer, "range_or_old_price_only")],
            "distinct_category_labels": sum(1 for chain, _ in category_counts if chain == retailer),
            "valid_scraped_at": len(date_list),
            "scraped_at_min_utc": min(date_list).isoformat() if date_list else None,
            "scraped_at_max_utc": max(date_list).isoformat() if date_list else None,
        })

    field_rows = []
    for (retailer, field), present in sorted(field_presence.items()):
        total = retailer_records[retailer]
        field_rows.append({"retailer": retailer, "field": field, "present_count": present,
                           "present_pct": round(100 * present / total, 2) if total else 0,
                           "non_empty_count": field_non_null[(retailer, field)],
                           "non_empty_pct": round(100 * field_non_null[(retailer, field)] / total, 2) if total else 0})

    field_type_rows = [{"retailer": retailer, "field": field, "value_type": value_type, "count": count}
                       for (retailer, field, value_type), count in sorted(field_types.items())]
    identifier_type_rows = [{"retailer": retailer, "identifier_type": id_type, "records": count}
                            for (retailer, id_type), count in sorted(identifier_types.items())]
    value_distribution_rows = [{"retailer": retailer, "field": field, "value": value, "records": count}
                               for (retailer, field, value), count in sorted(value_counts.items())]

    duplicate_rows = []
    for (retailer, identifier), rows in sorted(retailer_id_groups.items()):
        if len(rows) > 1:
            duplicate_rows.append({"retailer": retailer, "product_id": identifier,
                                   "occurrences": len(rows),
                                   "distinct_names": len({r["name"] for r in rows if r["name"]}),
                                   "files": sorted({r["file"] for r in rows})})

    category_rows = [{"retailer": chain, "category": category, "product_rows": count}
                     for (chain, category), count in sorted(category_counts.items())]
    price_rows = [{"retailer": retailer, "metric": metric, "records": count,
                   "pct_of_retailer": round(100 * count / retailer_records[retailer], 2) if retailer_records[retailer] else 0}
                  for (retailer, metric), count in sorted(price_counts.items())]
    shared_id_rows = [{"product_id": identifier, "retailers": sorted(chains), "retailer_count": len(chains)}
                      for identifier, chains in sorted(cross_retailer_ids.items()) if len(chains) > 1]

    checkpoint_rows = []
    for path in checkpoints:
        entry = {"file": str(path), "bytes": file_size(path), "retailer_hint": retailer_from_path(path),
                 "format": path.suffix.lower(), "lines": None, "parsed_records": None,
                 "malformed_lines": None, "categories": None, "status": "not_parsed"}
        suffix = path.suffix.lower()
        # Checkpoints may be JSONL; record category coverage and line accounting.
        if suffix in {".jsonl", ".ndjson"}:
            try:
                data, _ = read_source_snapshot(path)
                text = data.decode("utf-8-sig")
            except SourceChangedError as exc:
                entry.update({"status": "error", "error": f"SourceChangedError: {exc}"})
            except (OSError, UnicodeError) as exc:
                entry.update({"status": "error", "error": str(exc)})
            else:
                lines = parsed = malformed = 0
                categories: set[str] = set()
                for line in text.splitlines():
                    if not line.strip():
                        continue
                    lines += 1
                    try:
                        item = json.loads(line, parse_constant=_reject_json_constant)
                    except (json.JSONDecodeError, NonStandardJSONError):
                        malformed += 1
                        continue
                    parsed += 1
                    collect_checkpoint_categories(item, categories)
                # ok only when every non-empty line parsed; partial when some did.
                status = "ok" if malformed == 0 else ("partial" if parsed else "error")
                entry.update({"lines": lines, "parsed_records": parsed,
                              "malformed_lines": malformed, "categories": sorted(categories),
                              "status": status})
        elif suffix == ".json":
            try:
                data, _ = read_source_snapshot(path)
                item = parse_json_document(data)
                categories: set[str] = set()
                collect_checkpoint_categories(item, categories)
                count = len(list(walk_products(item)))
                entry.update({"lines": count, "categories": sorted(categories), "status": "ok"})
            except SourceChangedError as exc:
                entry.update({"status": "error", "error": f"SourceChangedError: {exc}"})
            except (OSError, UnicodeError, json.JSONDecodeError, NonStandardJSONError) as exc:
                entry.update({"status": "error", "error": str(exc)})
        checkpoint_rows.append(entry)

    warnings = []
    if not files:
        warnings.append(f"No files matched product pattern: {pattern}")
    if retailer_records.get("unknown"):
        warnings.append(f"{retailer_records['unknown']} records have unknown retailer; no default retailer was assigned.")
    if file_errors:
        warnings.append(f"{len(file_errors)} product file(s) could not be parsed.")
    repeated_hashes = sum(1 for _, count in file_hash_counts.items() if count > 1)
    if repeated_hashes:
        warnings.append(f"{repeated_hashes} SHA-256 value(s) are shared by multiple files.")

    summary = {
        "audit_version": 1,
        "generated_at_utc": utc_now(),
        "read_only": True,
        "sqlite_accessed": False,
        "network_accessed": False,
        "source_files_modified": False,
        "roots": [str(p.expanduser().resolve()) for p in roots],
        "explicit_files": [str(p.expanduser().resolve()) for p in explicit_files],
        "product_pattern": pattern,
        "checkpoint_pattern": checkpoint_pattern,
        "product_files_found": len(files),
        "product_files_parsed": sum(1 for row in file_rows if row.get("status") == "ok"),
        "checkpoint_files_found": len(checkpoints),
        "total_product_records": total_records,
        "retailer_summary": retailer_summary,
        "cross_retailer_external_id_overlap_groups": len(shared_id_rows),
        "warnings": warnings,
        "file_errors": file_errors,
        "interpretation_notes": [
            "unique_ids are unique only within the retailer namespace; IDs are not evidence that products match across retailers.",
            "primary_price means a direct current/order/promo price field or supported nested current price; price_min/max alone are range-only.",
            "any_price_field includes current, promotional, range and old-price fields; it does not prove a current purchasable price.",
            "category labels are raw source labels; distinct labels do not prove complete category-tree coverage.",
            "record-level field coverage is based on top-level keys; nested price fields are additionally inspected for price semantics.",
            "timestamps without an explicit timezone are interpreted as UTC; every parsed timestamp is normalised to UTC.",
        ],
    }

    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    write_csv(out_dir / "retailer_summary.csv", retailer_summary, list(retailer_summary[0].keys()))
    write_csv(out_dir / "field_coverage.csv", field_rows, ["retailer", "field", "present_count", "present_pct", "non_empty_count", "non_empty_pct"])
    write_csv(out_dir / "field_types.csv", field_type_rows, ["retailer", "field", "value_type", "count"])
    write_csv(out_dir / "identifier_types.csv", identifier_type_rows, ["retailer", "identifier_type", "records"])
    write_csv(out_dir / "value_distributions.csv", value_distribution_rows, ["retailer", "field", "value", "records"])
    write_csv(out_dir / "files.csv", file_rows, ["file", "bytes", "sha256", "records", "retailer", "status"])
    write_csv(out_dir / "categories.csv", category_rows, ["retailer", "category", "product_rows"])
    write_csv(out_dir / "price_coverage.csv", price_rows, ["retailer", "metric", "records", "pct_of_retailer"])
    write_csv(out_dir / "duplicate_ids.csv", duplicate_rows, ["retailer", "product_id", "occurrences", "distinct_names", "files"])
    write_csv(out_dir / "cross_retailer_id_overlaps.csv", shared_id_rows, ["product_id", "retailers", "retailer_count"])
    write_csv(out_dir / "anomalies.csv", anomalies, ["retailer", "file", "record_index", "product_id", "anomaly", "detail"])
    write_csv(out_dir / "checkpoints.csv", checkpoint_rows, ["file", "bytes", "retailer_hint", "format", "lines", "parsed_records", "malformed_lines", "categories", "status", "error"])
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only audit of retailer *_products.json catalog files.")
    parser.add_argument("--root", action="append", type=Path, default=[], help="Directory to search recursively (repeatable).")
    parser.add_argument("--file", action="append", type=Path, default=[], help="Explicit product JSON file (repeatable).")
    parser.add_argument("--pattern", default="*_products.json", help="Product file glob, default: *_products.json")
    parser.add_argument("--checkpoint-pattern", default="*checkpoint*", help="Checkpoint glob, default: *checkpoint*")
    parser.add_argument("--out-dir", type=Path, default=Path("catalog_audit_report"), help="Directory for reports only.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.root and not args.file:
        args.root = [Path.cwd()]
    try:
        summary = audit_catalogs(args.root, args.file, args.out_dir, args.pattern, args.checkpoint_pattern)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Product files: {summary['product_files_parsed']}/{summary['product_files_found']}")
    print(f"Product records: {summary['total_product_records']}")
    print(f"Checkpoint files: {summary['checkpoint_files_found']}")
    print(f"Report directory: {args.out_dir.expanduser().resolve()}")
    for warning in summary["warnings"]:
        print(f"WARNING: {warning}", file=sys.stderr)
    complete = (summary["product_files_found"] > 0
                and summary["product_files_parsed"] == summary["product_files_found"]
                and not summary["file_errors"])
    return 0 if complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
