"""Validation and normalization for Pyaterochka product-detail snapshots (S24).

This module is deliberately file-only: it does not import SQLite helpers, open a
catalogue database, perform migrations, or write to the source snapshot.

Contract input:
    catalog-desk.pyaterochka-product-details, schema_version=1

The normalized output keeps detail-price evidence separate from base-catalogue
price observations. It also keeps quantity-condition text unlinked unless the
source explicitly associates that condition with an individual price element.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

CONTRACT = "catalog-desk.pyaterochka-product-details"
SCHEMA_VERSION = 1
RETAILER = "5ka"
ALLOWED_HOSTS = frozenset({"5ka.ru"})

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_EXTERNAL_ID_PATH_RE = re.compile(r"--([^/]+?)/?$")
_QUANTITY_CONDITION_RE = re.compile(
    r"(?<!\w)(?:%\s*)?от\s*(\d+)\s*шт\.?",
    flags=re.IGNORECASE,
)
_WHITESPACE_RE = re.compile(r"\s+")


class PyaterochkaDetailContractError(ValueError):
    """Raised when a Pyaterochka detail record violates the v1 contract."""


def _fail(index: int, field: str, message: str) -> None:
    raise PyaterochkaDetailContractError(
        f"Pyaterochka detail record {index}, {field}: {message}"
    )


def _nonempty_string(value: Any, index: int, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(index, field, "must be a non-empty string")
    return value


def _optional_string(value: Any, index: int, field: str) -> str | None:
    if value is not None and not isinstance(value, str):
        _fail(index, field, "must be a string or null")
    return value


def _parse_timestamp(value: Any, index: int, field: str) -> tuple[str, str]:
    raw = _nonempty_string(value, index, field)
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        _fail(index, field, "must be a valid ISO-8601 timestamp")
    if parsed.tzinfo is None:
        _fail(index, field, "must include a timezone offset")
    utc_value = parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")
    return raw, utc_value


def _validate_https_url(value: Any, index: int, field: str) -> str:
    url = _nonempty_string(value, index, field)
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        _fail(index, field, "must be an absolute HTTPS URL without credentials or fragment")
    return url


def _parse_decimal(value: Any, index: int, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        _fail(index, field, "must be a finite non-negative decimal")
    try:
        parsed = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        _fail(index, field, "must be a finite non-negative decimal")
    if not parsed.is_finite() or parsed < 0:
        _fail(index, field, "must be a finite non-negative decimal")
    return parsed


def _format_money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.01")), ".2f")


def _price_from_parts(rubles_text: Any, kopecks_text: Any, index: int, field: str) -> Decimal:
    rubles = _nonempty_string(rubles_text, index, f"{field}.rubles_text")
    kopecks = _nonempty_string(kopecks_text, index, f"{field}.kopecks_text")
    normalized_rubles = rubles.replace("\u00a0", " ").replace("\u202f", " ")
    normalized_rubles = re.sub(r"\s+", "", normalized_rubles)
    if not normalized_rubles.isdigit():
        _fail(index, f"{field}.rubles_text", "must contain digits and optional grouping spaces")
    if not re.fullmatch(r"\d{2}", kopecks.strip()):
        _fail(index, f"{field}.kopecks_text", "must contain exactly two digits")
    return Decimal(int(normalized_rubles)) + Decimal(int(kopecks.strip())) / Decimal(100)


def _price_role(label: str) -> str:
    normalized = _WHITESPACE_RE.sub(" ", label.strip().casefold())
    if "стар" in normalized:
        return "old"
    if any(word in normalized for word in ("акци", "скид", "промо")):
        return "promotional"
    if normalized == "цена" or normalized.startswith("цена "):
        return "current"
    return "unknown"


def _validate_scalar_mapping(
    value: Any, index: int, field: str, *, allow_null: bool = True
) -> dict[str, Any] | None:
    if value is None and allow_null:
        return None
    if not isinstance(value, dict):
        _fail(index, field, "must be an object" + (" or null" if allow_null else ""))
    for key, item in value.items():
        if not isinstance(key, str) or not key.strip():
            _fail(index, field, "object keys must be non-empty strings")
        if item is not None and isinstance(item, (dict, list, tuple, set)):
            _fail(index, f"{field}.{key}", "must be a scalar or null")
        if isinstance(item, float) and (item != item or item in (float("inf"), float("-inf"))):
            _fail(index, f"{field}.{key}", "must be finite")
    return value


def _validate_product(product: Any, source_url: str, index: int) -> dict[str, Any]:
    if not isinstance(product, dict):
        _fail(index, "product", "must be an object")

    _nonempty_string(product.get("name"), index, "product.name")
    product_url = _validate_https_url(product.get("product_url"), index, "product.product_url")
    if product_url != source_url:
        _fail(index, "product.product_url", "must exactly match observation.source_url")

    image_url = product.get("image_url")
    if image_url is not None:
        _validate_https_url(image_url, index, "product.image_url")
    _optional_string(product.get("brand"), index, "product.brand")
    _optional_string(product.get("composition"), index, "product.composition")
    _optional_string(product.get("details_text"), index, "product.details_text")

    gallery = product.get("image_gallery")
    if not isinstance(gallery, list):
        _fail(index, "product.image_gallery", "must be an array")
    seen_gallery_urls: set[str] = set()
    for gallery_index, image in enumerate(gallery):
        field = f"product.image_gallery[{gallery_index}]"
        if not isinstance(image, dict):
            _fail(index, field, "must be an object")
        image_url_value = _validate_https_url(image.get("url"), index, f"{field}.url")
        if image_url_value in seen_gallery_urls:
            _fail(index, field, "duplicate image URL")
        seen_gallery_urls.add(image_url_value)
        _optional_string(image.get("alt"), index, f"{field}.alt")
        position = image.get("position")
        if isinstance(position, bool) or not isinstance(position, int) or position < 1:
            _fail(index, f"{field}.position", "must be a positive integer")

    nutrition = _validate_scalar_mapping(product.get("nutrition"), index, "product.nutrition")
    attributes = _validate_scalar_mapping(product.get("attributes"), index, "product.attributes")
    rating = _validate_scalar_mapping(product.get("rating"), index, "product.rating")
    if rating is not None and "count" in rating:
        count = rating["count"]
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            _fail(index, "product.rating.count", "must be a non-negative integer")

    return product


def _validate_main_prices(price_evidence: dict[str, Any], index: int) -> list[dict[str, Any]]:
    main_prices = price_evidence.get("main_product_visible_prices")
    if not isinstance(main_prices, list):
        _fail(index, "price_evidence.main_product_visible_prices", "must be an array")

    mismatch = price_evidence.get("main_product_price_parts_mismatch")
    if not isinstance(mismatch, bool):
        _fail(index, "price_evidence.main_product_price_parts_mismatch", "must be boolean")
    if mismatch:
        _fail(index, "price_evidence.main_product_price_parts_mismatch", "conflicting ruble/kopeck parts are not accepted")

    observations: list[dict[str, Any]] = []
    for price_index, price in enumerate(main_prices):
        field = f"price_evidence.main_product_visible_prices[{price_index}]"
        if not isinstance(price, dict):
            _fail(index, field, "must be an object")
        value = _price_from_parts(
            price.get("rubles_text"), price.get("kopecks_text"), index, field
        )
        label = _optional_string(price.get("label_text"), index, f"{field}.label_text")
        context = _optional_string(price.get("context_text"), index, f"{field}.context_text")
        if not context or not any(symbol in context for symbol in ("₽", "руб", "RUB")):
            _fail(index, f"{field}.context_text", "must provide explicit RUB currency context")

        for html_field in ("rubles_html", "kopecks_html"):
            _optional_string(price.get(html_field), index, f"{field}.{html_field}")

        observations.append({
            "observation_index": price_index,
            "value": _format_money(value),
            "currency": "RUB",
            "price_role": _price_role(label or ""),
            "condition": None,
            "source_label": label,
            "source_context": context,
            "evidence_type": "main_product_visible_dom",
            "visual_visibility_confirmed": True,
            "parts_match": True,
        })
    return observations


def _validate_fallback_price(
    price_evidence: dict[str, Any],
    external_id: str,
    source_url: str,
    index: int,
) -> dict[str, Any] | None:
    fallback = price_evidence.get("fallback_product_price")
    if fallback is None:
        if price_evidence.get("fallback_product_price_scope") is not None:
            _fail(index, "price_evidence.fallback_product_price_scope", "must be null when fallback price is null")
        return None
    if not isinstance(fallback, dict):
        _fail(index, "price_evidence.fallback_product_price", "must be an object or null")

    value = _parse_decimal(fallback.get("value"), index, "price_evidence.fallback_product_price.value")
    if not isinstance(fallback.get("currency"), str) or fallback["currency"] != "RUB":
        _fail(index, "price_evidence.fallback_product_price.currency", "must be RUB")
    for key in ("basis", "confidence"):
        _nonempty_string(fallback.get(key), index, f"price_evidence.fallback_product_price.{key}")

    visual = fallback.get("visual_visibility_confirmed")
    if not isinstance(visual, bool):
        _fail(index, "price_evidence.fallback_product_price.visual_visibility_confirmed", "must be boolean")

    parts_value = _price_from_parts(
        fallback.get("rubles_text"), fallback.get("kopecks_text"), index,
        "price_evidence.fallback_product_price",
    )
    if parts_value != value.quantize(Decimal("0.01")):
        _fail(index, "price_evidence.fallback_product_price", "value does not match ruble/kopeck DOM parts")

    scope = _nonempty_string(
        price_evidence.get("fallback_product_price_scope"), index,
        "price_evidence.fallback_product_price_scope",
    )
    if scope != "fallback_exact_url_unique_meta_and_dom_price_parts":
        _fail(
            index, "price_evidence.fallback_product_price_scope",
            "unsupported fallback scope",
        )
    diagnostics = price_evidence.get("fallback_diagnostics")
    if not isinstance(diagnostics, dict):
        _fail(index, "price_evidence.fallback_diagnostics", "must be an object for fallback evidence")
    if diagnostics.get("source_url_matches") is not True:
        _fail(index, "price_evidence.fallback_diagnostics.source_url_matches", "must be true")
    if diagnostics.get("product_id_in_actual_path") is not True:
        _fail(index, "price_evidence.fallback_diagnostics.product_id_in_actual_path", "must be true")
    if diagnostics.get("product_id") != external_id:
        _fail(index, "price_evidence.fallback_diagnostics.product_id", "must match identity.external_id")
    if diagnostics.get("actual_url") != source_url or diagnostics.get("expected_source_url") != source_url:
        _fail(index, "price_evidence.fallback_diagnostics", "actual and expected URLs must match observation.source_url")
    if diagnostics.get("visual_visibility_confirmed") is not visual:
        _fail(index, "price_evidence.fallback_diagnostics.visual_visibility_confirmed", "must agree with fallback price")

    checks = diagnostics.get("checks")
    required_checks = (
        "no_heading_scoped_main_price",
        "exact_source_product_url_and_id",
        "exactly_one_price_meta_in_document",
        "exactly_one_ruble_dom_node",
        "exactly_one_kopeck_dom_node",
        "exactly_one_rub_currency_node",
        "parsed_meta_price_is_finite",
        "parsed_dom_price_is_finite",
        "meta_and_dom_prices_match",
    )
    if not isinstance(checks, dict):
        _fail(index, "price_evidence.fallback_diagnostics.checks", "must be an object")
    failed_checks = [key for key in required_checks if checks.get(key) is not True]
    if failed_checks:
        _fail(index, "price_evidence.fallback_diagnostics.checks", f"failed checks: {failed_checks}")

    for diagnostic_field in ("parsed_meta_price", "parsed_dom_price"):
        diagnostic_value = _parse_decimal(
            diagnostics.get(diagnostic_field), index,
            f"price_evidence.fallback_diagnostics.{diagnostic_field}",
        )
        if diagnostic_value.quantize(Decimal("0.01")) != value.quantize(Decimal("0.01")):
            _fail(index, f"price_evidence.fallback_diagnostics.{diagnostic_field}", "does not match fallback price")

    return {
        "observation_index": 0,
        "value": _format_money(value),
        "currency": "RUB",
        "price_role": "unknown",
        "condition": None,
        "source_label": None,
        "source_context": None,
        "evidence_type": "structured_meta_and_unique_dom_fallback",
        "visual_visibility_confirmed": visual,
        "parts_match": True,
        "fallback_scope": scope,
        "fallback_basis": fallback["basis"],
        "fallback_confidence": fallback["confidence"],
    }


def _extract_unlinked_condition_evidence(details_text: str | None) -> list[dict[str, Any]]:
    if not details_text:
        return []
    grouped: dict[int, dict[str, Any]] = {}
    for match in _QUANTITY_CONDITION_RE.finditer(details_text):
        quantity = int(match.group(1))
        raw_text = _WHITESPACE_RE.sub(" ", match.group(0)).strip()
        entry = grouped.setdefault(
            quantity, {"occurrences": 0, "raw_text_variants": []}
        )
        entry["occurrences"] += 1
        if raw_text not in entry["raw_text_variants"]:
            entry["raw_text_variants"].append(raw_text)
    return [
        {
            "condition_type": "quantity_threshold_text",
            "quantity_threshold": quantity,
            "unit": "item",
            "raw_text": values["raw_text_variants"][0],
            "raw_text_variants": values["raw_text_variants"],
            "occurrences": values["occurrences"],
            "association_status": "unlinked",
            "price_observation_index": None,
            "source_field": "product.details_text",
        }
        for quantity, values in sorted(grouped.items())
    ]


def validate_pyaterochka_detail_record(
    record: Any, index: int = 0
) -> dict[str, Any]:
    """Validate one v1 envelope and return a non-destructive normalized view."""
    if not isinstance(record, dict):
        _fail(index, "record", "must be an object")
    if record.get("contract") != CONTRACT:
        _fail(index, "contract", f"must equal {CONTRACT!r}")
    schema_version = record.get("schema_version")
    if type(schema_version) is not int or schema_version != SCHEMA_VERSION:
        _fail(index, "schema_version", f"must be integer {SCHEMA_VERSION}")
    if record.get("retailer") != RETAILER:
        _fail(index, "retailer", f"must equal {RETAILER!r}")

    identity = record.get("identity")
    if not isinstance(identity, dict):
        _fail(index, "identity", "must be an object")
    external_id = _nonempty_string(identity.get("external_id"), index, "identity.external_id")

    observation = record.get("observation")
    if not isinstance(observation, dict):
        _fail(index, "observation", "must be an object")
    source_file = _nonempty_string(
        observation.get("source_catalog_file"), index, "observation.source_catalog_file"
    )
    record_digest = _nonempty_string(
        observation.get("source_catalog_record_sha256"), index,
        "observation.source_catalog_record_sha256",
    ).lower()
    if not _SHA256_RE.fullmatch(record_digest):
        _fail(index, "observation.source_catalog_record_sha256", "must be a 64-character SHA-256 hex digest")
    catalog_scraped_raw, catalog_scraped_utc = _parse_timestamp(
        observation.get("source_catalog_scraped_at_raw"), index,
        "observation.source_catalog_scraped_at_raw",
    )
    detail_scraped_raw, detail_scraped_utc = _parse_timestamp(
        observation.get("details_scraped_at"), index, "observation.details_scraped_at"
    )
    source_url = _validate_https_url(
        observation.get("source_url"), index, "observation.source_url"
    )
    parsed_url = urlsplit(source_url)
    if parsed_url.hostname not in ALLOWED_HOSTS:
        _fail(index, "observation.source_url", f"host must be one of {sorted(ALLOWED_HOSTS)}")
    if parsed_url.query:
        _fail(index, "observation.source_url", "query parameters are not accepted in canonical product URLs")
    decoded_path = unquote(parsed_url.path)
    suffix_match = _EXTERNAL_ID_PATH_RE.search(decoded_path)
    if not suffix_match or suffix_match.group(1) != external_id:
        _fail(index, "observation.source_url", "URL path must end with --<external_id>/")
    page_quality = _nonempty_string(
        observation.get("page_text_quality"), index, "observation.page_text_quality"
    )
    unscoped_images = observation.get("unscoped_page_image_count")
    if isinstance(unscoped_images, bool) or not isinstance(unscoped_images, int) or unscoped_images < 0:
        _fail(index, "observation.unscoped_page_image_count", "must be a non-negative integer")

    product = _validate_product(record.get("product"), source_url, index)
    price_evidence = record.get("price_evidence")
    if not isinstance(price_evidence, dict):
        _fail(index, "price_evidence", "must be an object")
    _nonempty_string(
        price_evidence.get("main_product_price_scope"), index,
        "price_evidence.main_product_price_scope",
    )

    prices = _validate_main_prices(price_evidence, index)
    fallback = _validate_fallback_price(price_evidence, external_id, source_url, index)
    if fallback is not None and prices:
        _fail(
            index, "price_evidence.fallback_product_price",
            "fallback is only accepted when no heading-scoped main price is present",
        )
    if fallback is not None:
        # The fallback is a separate evidence path, not a replacement for any
        # base-catalogue price and not proof of visual visibility.
        fallback = dict(fallback)
        fallback["observation_index"] = len(prices)
        prices.append(fallback)

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": CONTRACT,
        "retailer": RETAILER,
        "external_product_id": external_id,
        "source_catalog_file": source_file,
        "source_catalog_record_sha256": record_digest,
        "source_catalog_scraped_at_raw": catalog_scraped_raw,
        "source_catalog_scraped_at_utc": catalog_scraped_utc,
        "details_scraped_at_raw": detail_scraped_raw,
        "details_scraped_at_utc": detail_scraped_utc,
        "source_url": source_url,
        "page_text_quality": page_quality,
        "unscoped_page_image_count": unscoped_images,
        "product": product,
        "price_observations": prices,
        "condition_evidence": _extract_unlinked_condition_evidence(product.get("details_text")),
    }


def validate_pyaterochka_detail_source(
    path: str | Path,
    *,
    expected_sha256: str | None = None,
    expected_count: int | None = None,
) -> dict[str, Any]:
    """Validate a JSON array snapshot and return a report plus normalized records.

    No database connection is accepted or opened. The source file is read once
    and its size and modification time are checked before and after the read to
    detect concurrent modification. File identity (st_dev/st_ino) is not
    compared, so an atomic replacement with identical size and mtime could go
    undetected.
    """
    source_path = Path(path).resolve()
    if not source_path.is_file():
        raise FileNotFoundError(source_path)

    before = source_path.stat()
    payload = source_path.read_bytes()
    after = source_path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise RuntimeError("Pyaterochka detail source changed while being read")

    digest = hashlib.sha256(payload).hexdigest()
    if expected_sha256 is not None:
        if not isinstance(expected_sha256, str) or not _SHA256_RE.fullmatch(expected_sha256.lower()):
            raise ValueError("expected_sha256 must be a 64-character SHA-256 hex digest")
        if digest != expected_sha256.lower():
            raise ValueError("Pyaterochka detail source SHA-256 differs from expected value")

    try:
        records = json.loads(payload.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid Pyaterochka detail JSON source: {exc}") from None
    if not isinstance(records, list):
        raise ValueError("Pyaterochka detail source root must be a JSON array")
    if not all(isinstance(record, dict) for record in records):
        raise ValueError("Every Pyaterochka detail source array item must be an object")
    if expected_count is not None and len(records) != expected_count:
        raise ValueError(
            f"Expected {expected_count} Pyaterochka detail rows, found {len(records)}"
        )

    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, record in enumerate(records):
        item = validate_pyaterochka_detail_record(record, index)
        external_id = item["external_product_id"]
        if external_id in seen_ids:
            _fail(index, "identity.external_id", f"duplicate product ID {external_id!r}")
        seen_ids.add(external_id)
        normalized.append(item)

    price_roles = {"old": 0, "current": 0, "promotional": 0, "unknown": 0}
    fallback_count = 0
    condition_evidence_count = 0
    for item in normalized:
        for price in item["price_observations"]:
            price_roles[price["price_role"]] += 1
            fallback_count += price["evidence_type"] == "structured_meta_and_unique_dom_fallback"
        condition_evidence_count += len(item["condition_evidence"])

    return {
        "source_file": source_path.name,
        "source_path": str(source_path),
        "source_sha256": digest,
        "source_size_bytes": before.st_size,
        "source_mtime_ns": before.st_mtime_ns,
        "source_record_count": len(records),
        "unique_product_count": len(seen_ids),
        "price_observation_count": sum(len(item["price_observations"]) for item in normalized),
        "price_role_counts": price_roles,
        "fallback_price_count": fallback_count,
        "unlinked_condition_evidence_count": condition_evidence_count,
        "records": normalized,
    }
