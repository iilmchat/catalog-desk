#!/usr/bin/env python3
"""Magnit S24 canonical pilot: validate source and write canonical JSONL only.

This stage does not open, copy, or modify any SQLite database.
Existing output files are never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from urllib.parse import urlparse

from s24.schema_v1 import PRICE_FIELDS, classify_asset_url  # noqa: E402

RETAILER = "magnit"
SOURCE_RETAILER_VALUE = "magnit"
EXPECTED_SOURCE_SHA256 = "a205c339ced35cbe868873239f4c49e8e4cde7818f6479a7e8da1c46c0b0b498"
EXPECTED_SOURCE_RECORDS = 21126
EXPECTED_STORE_CODE = "992301"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_file_state(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "sha256": sha256_file(path),
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "mtime_utc": datetime.fromtimestamp(
            stat.st_mtime, timezone.utc
        ).isoformat(),
    }


def iter_json_array(path: Path, chunk_size: int = 1024 * 1024) -> Iterator[dict[str, Any]]:
    """Incrementally parse a top-level JSON array."""
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        buffer = ""
        pos = 0
        eof = False
        started = False
        expect_value = True
        after_comma = False
        finished = False

        def refill() -> bool:
            nonlocal buffer, eof
            if eof:
                return False
            chunk = stream.read(chunk_size)
            if not chunk:
                eof = True
                return False
            buffer += chunk
            return True

        while not finished:
            while True:
                while pos < len(buffer) and buffer[pos].isspace():
                    pos += 1
                if pos < len(buffer) or eof:
                    break
                refill()

            if not started:
                if pos >= len(buffer) or buffer[pos] != "[":
                    raise ValueError("Magnit source root must be a JSON array")
                pos += 1
                started = True
                continue

            if expect_value:
                if pos < len(buffer) and buffer[pos] == "]":
                    if after_comma:
                        raise ValueError("Trailing comma in source JSON array")
                    pos += 1
                    finished = True
                    break
                if pos >= len(buffer) and eof:
                    raise ValueError("Unexpected EOF inside source JSON array")
                try:
                    value, end = decoder.raw_decode(buffer, pos)
                except json.JSONDecodeError:
                    if refill():
                        continue
                    raise
                if not isinstance(value, dict):
                    raise ValueError(
                        f"Source array item must be an object, got {type(value).__name__}"
                    )
                yield value
                pos = end
                expect_value = False
                after_comma = False
            else:
                if pos < len(buffer) and buffer[pos] == ",":
                    pos += 1
                    expect_value = True
                    after_comma = True
                elif pos < len(buffer) and buffer[pos] == "]":
                    pos += 1
                    finished = True
                elif pos >= len(buffer) and eof:
                    raise ValueError("Unexpected EOF after source JSON array item")
                elif pos >= len(buffer):
                    refill()
                else:
                    raise ValueError(f"Expected comma or closing bracket at character {pos}")

            if pos > 2 * chunk_size:
                buffer = buffer[pos:]
                pos = 0

        tail = buffer[pos:]
        while True:
            if tail.strip():
                raise ValueError("Unexpected content after source JSON array")
            if eof:
                break
            chunk = stream.read(chunk_size)
            if not chunk:
                break
            tail += chunk


def stable_record_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(
        record, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def classify_magnit_image_url(image_url: Any) -> str:
    parsed = urlparse(str(image_url)) if image_url else None
    magnit_image_hosts = {
        "images-foodtech.magnit.ru",
        "storage.yandexcloud.net",
        "img-dostavka.storage.yandexcloud.net",
    }
    if (
        parsed is not None
        and parsed.scheme in {"http", "https"}
        and parsed.hostname in magnit_image_hosts
        and parsed.path
    ):
        return "asset_candidate"
    return classify_asset_url(image_url)

def validate_magnit_source(
    path: Path,
    expected_sha256: str | None = EXPECTED_SOURCE_SHA256,
    expected_count: int | None = EXPECTED_SOURCE_RECORDS,
    enforce_reviewed_profile: bool = True,
) -> dict[str, Any]:
    path = path.resolve()
    before = source_file_state(path)
    if expected_sha256 and before["sha256"] != expected_sha256.lower():
        raise ValueError("Magnit source SHA-256 differs from the reviewed snapshot")

    ids: set[str] = set()
    id_types: dict[str, int] = {}
    price_counts = {field: 0 for field in PRICE_FIELDS}
    price_states: dict[str, int] = {}
    retailer_counts: dict[str, int] = {}
    store_counts: dict[str, int] = {}
    image_counts: dict[str, int] = {}
    image_classes: dict[str, int] = {}
    category_pair_mismatches = 0
    old_price_greater_count = 0
    old_price_present = 0
    null_image_count = 0
    record_count = 0
    sample_ids: list[str] = []

    for index, raw in enumerate(iter_json_array(path)):
        retailer = raw.get("retailer")
        retailer_counts[str(retailer)] = retailer_counts.get(str(retailer), 0) + 1
        store = raw.get("store_code")
        store_counts[str(store)] = store_counts.get(str(store), 0) + 1

        if retailer != SOURCE_RETAILER_VALUE:
            raise ValueError(f"Unexpected retailer at source index {index}: {retailer!r}")
        if "product_id" not in raw:
            raise ValueError(f"Missing product_id at source index {index}")
        external_id = raw["product_id"]
        if not isinstance(external_id, str) or not external_id.strip():
            raise ValueError(f"product_id must be a non-empty string at source index {index}")
        if external_id in ids:
            raise ValueError(f"Duplicate product_id {external_id!r} at source index {index}")
        ids.add(external_id)
        id_types["string"] = id_types.get("string", 0) + 1
        if len(sample_ids) < 5:
            sample_ids.append(external_id)

        for field in PRICE_FIELDS:
            if field in raw:
                price_counts[field] += 1
                value = raw[field]
                state = (
                    "null" if value is None else
                    "empty" if isinstance(value, str) and not value.strip() else
                    "value"
                )
                key = f"{field}:{state}"
                price_states[key] = price_states.get(key, 0) + 1

        if "old_price" in raw and raw["old_price"] is not None:
            old_price_present += 1
            try:
                if float(raw["old_price"]) > float(raw["price"]):
                    old_price_greater_count += 1
            except (TypeError, ValueError):
                pass

        if raw.get("category_id") != raw.get("category_slug"):
            category_pair_mismatches += 1

        image = raw.get("image_url")
        if image is None:
            null_image_count += 1
        else:
            image_counts["non_null"] = image_counts.get("non_null", 0) + 1
        classification = classify_magnit_image_url(image)
        image_classes[classification] = image_classes.get(classification, 0) + 1

        stable_record_hash(raw)
        record_count += 1

    if enforce_reviewed_profile:
        expected_prices = {
            field: (21126 if field in {"price", "old_price"} else 0)
            for field in PRICE_FIELDS
        }
        if (
            record_count != EXPECTED_SOURCE_RECORDS
            or len(ids) != EXPECTED_SOURCE_RECORDS
            or id_types != {"string": EXPECTED_SOURCE_RECORDS}
            or retailer_counts != {"magnit": EXPECTED_SOURCE_RECORDS}
            or store_counts != {EXPECTED_STORE_CODE: EXPECTED_SOURCE_RECORDS}
            or price_counts != expected_prices
            or category_pair_mismatches != 0
            or null_image_count != 1
            or old_price_present != 12185
            or old_price_greater_count != 12185
        ):
            raise ValueError(
                "Magnit source profile differs from reviewed snapshot: "
                f"records={record_count}, ids={len(ids)}, retailers={retailer_counts}, "
                f"stores={store_counts}, prices={price_counts}, "
                f"category_mismatches={category_pair_mismatches}, "
                f"null_images={null_image_count}, old_price_present={old_price_present}, "
                f"old_price_gt_price={old_price_greater_count}"
            )

    after = source_file_state(path)
    if before != after:
        raise RuntimeError("Magnit source file changed during validation")
    if expected_count is not None and record_count != expected_count:
        raise ValueError(f"Expected {expected_count} records, found {record_count}")

    return {
        "source_file": path.name,
        "source_path": str(path),
        "source_sha256": before["sha256"],
        "source_size_bytes": before["size_bytes"],
        "source_mtime_utc": before["mtime_utc"],
        "source_record_count": record_count,
        "expected_category_observation_count": 0,
        "expected_asset_observation_count": record_count,
        "unique_external_ids": len(ids),
        "duplicate_external_ids": record_count - len(ids),
        "external_id_types": id_types,
        "sample_external_ids": sample_ids,
        "retailer_values": retailer_counts,
        "store_code_values": store_counts,
        "price_field_presence_counts": price_counts,
        "price_field_state_counts": dict(sorted(price_states.items())),
        "expected_price_observation_count": sum(price_counts.values()),
        "old_price_present_count": old_price_present,
        "old_price_greater_than_price_count": old_price_greater_count,
        "category_id_slug_mismatch_count": category_pair_mismatches,
        "image_url_non_null_count": sum(image_counts.values()),
        "image_url_null_count": null_image_count,
        "image_url_classifications": image_classes,
    }


def canonical_magnit_document(
    raw: dict[str, Any],
    index: int,
    source_file_name: str,
    source_sha256: str,
) -> dict[str, Any]:
    if raw.get("retailer") != SOURCE_RETAILER_VALUE:
        raise ValueError(f"Unexpected retailer at source index {index}")
    raw_id = raw.get("product_id")
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise ValueError(f"Magnit product_id must be a non-empty string at source index {index}")

    canonical_image_class = classify_magnit_image_url(raw.get("image_url"))

    price_fields: dict[str, Any] = {}
    for field in PRICE_FIELDS:
        if field in raw:
            value = raw[field]
            state = (
                "null" if value is None else
                "empty" if isinstance(value, str) and not value.strip() else
                "value"
            )
            price_fields[field] = {
                "state": state,
                "raw_value": value,
                "semantic_role": "unclassified",
            }

    return {
        "contract": "catalog-desk.canonical-product",
        "schema_version": 1,
        "retailer": RETAILER,
        "source_retailer_value": SOURCE_RETAILER_VALUE,
        "identity": {
            "status": "resolved",
            "external_id": raw_id,
            "source_id_present": True,
            "source_id_raw": raw_id,
            "candidate": None,
        },
        "product": {
            "name": raw.get("name"),
            "brand": None,
        },
        "links": {
            "product_url_raw": raw.get("url"),
            "image_url_raw": raw.get("image_url"),
            "image_url_classification": canonical_image_class,
        },
        "categories": {
            "source_path": None,
            "source_slug": raw.get("category_slug"),
            "source_id": raw.get("category_id"),
            "source_name": None,
        },
        "commercial": {
            "unit_of_measure_raw": None,
            "currency": None,
        },
        "price_fields": price_fields,
        "observation": {
            "source_file": source_file_name,
            "source_file_sha256": source_sha256,
            "source_record_index": index,
            "source_record_sha256": stable_record_hash(raw),
            "scraped_at_raw": raw.get("scraped_at"),
        },
        "source_record_raw": raw,
    }


def canonical_lines(
    path: Path, source_file_name: str, source_sha256: str
) -> Iterator[bytes]:
    for index, raw in enumerate(iter_json_array(path)):
        doc = canonical_magnit_document(raw, index, source_file_name, source_sha256)
        yield (
            json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            + "\n"
        ).encode("utf-8")


def write_canonical_jsonl(
    source_path: Path,
    output_path: Path,
    profile: dict[str, Any],
) -> dict[str, Any]:
    source_path = source_path.resolve()
    output_path = output_path.resolve()
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite output file: {output_path}")
    if source_path == output_path:
        raise ValueError("Output path must differ from source path")

    count = 0
    digest = hashlib.sha256()
    # Exclusive creation: an existing file is never overwritten.
    with output_path.open("xb") as stream:
        for line in canonical_lines(
            source_path, source_path.name, profile["source_sha256"]
        ):
            stream.write(line)
            digest.update(line)
            count += 1

    if count != profile["source_record_count"]:
        raise RuntimeError(
            f"JSONL record count mismatch: wrote {count}, expected {profile['source_record_count']}"
        )
    if sha256_file(source_path) != profile["source_sha256"]:
        raise RuntimeError("Source file changed while canonical JSONL was written")

    return {
        "output_file": str(output_path),
        "output_record_count": count,
        "output_size_bytes": output_path.stat().st_size,
        "output_sha256": digest.hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-json", required=True, type=Path)
    parser.add_argument("--out-jsonl", required=True, type=Path)
    parser.add_argument("--allow-unreviewed-profile", action="store_true")
    args = parser.parse_args()

    try:
        profile = validate_magnit_source(
            args.source_json,
            expected_sha256=None if args.allow_unreviewed_profile else EXPECTED_SOURCE_SHA256,
            expected_count=None if args.allow_unreviewed_profile else EXPECTED_SOURCE_RECORDS,
            enforce_reviewed_profile=not args.allow_unreviewed_profile,
        )
        output = write_canonical_jsonl(args.source_json, args.out_jsonl, profile)
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    print("Retailer:", RETAILER)
    print("Source records:", profile["source_record_count"])
    print("Unique IDs:", profile["unique_external_ids"])
    print("Price observations:", profile["expected_price_observation_count"])
    print("JSONL records:", output["output_record_count"])
    print("JSONL SHA-256:", output["output_sha256"])
    print("JSONL:", output["output_file"])
    print("SQLite touched: no")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
