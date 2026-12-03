# S24.9 — Dixy detail enrichment stream

**State:** implementation and local acceptance completed 2026-12-03 on `feat/s24-9-dixy-detail-enrichment-20261203`; PR #20 awaits review/merge. Acceptance report: [S24_9_DIXY_DETAIL_ENRICHMENT_ACCEPTANCE_20261203.md](S24_9_DIXY_DETAIL_ENRICHMENT_ACCEPTANCE_20261203.md).  
**Source audit:** user-run read-only audit, 2026-12-03  
**Main baseline:** `5db53b17ed2f1179805a04fdec85d771a8178b45` (PR #19 merged)

## 1. Audited source snapshot

Files were read from `D:\\Temp\\catalog-desk`. The audit did not open SQLite or modify either source file.

| Source | Rows | SHA-256 |
|---|---:|---|
| `dixy_details.json` | 8,427 | `f9eaed39ecc91eb3dadd2ee203bfa5482b4f52dba5d00355bbb7c923509a85ab` |
| `dixy_products.json` | 15,311 | `8295a61ee1da54ff27638dac2c0d592f1eef59a2caa8362b964af12e1d765777` |

The detail file is a root JSON array of objects. All 8,427 `product_id` values are non-empty strings and unique. Every detail ID has an exact string match in the 8,427 confirmed string IDs in the Dixy catalogue; there are no unmatched IDs on either side. The approved join is exact `product_id` string equality only; no coercion, URL parsing, fuzzy matching, candidate promotion or cross-retailer matching.

All rows identify `retailer=dixy`, all observed page hosts are `dixy.ru`, and all 8,427 `scraped_at` values parsed as timestamps. The observed timestamp range is 2026-11-27 through 2026-12-02.

## 2. Actual detail coverage

The file contains 8,427 identity/URL/timestamp records, but only 1,345 contain the additional detail fields. The remaining 7,082 records have no `name`, `description`, `brand`, `sku`, `price`, `price_currency` or `breadcrumbs` key. They must not be counted or described as enriched product details.

| Field | Observed values |
|---|---:|
| `name`, `description`, `sku`, `price_currency`, `breadcrumbs` | key/value present in 1,345 rows |
| `brand` | 1,121 non-empty strings; 224 null |
| `price` | 1,195 numeric values; 150 null |
| `price_currency` | source value `RUB` in 1,345 rows |
| `breadcrumbs` | 1,343 arrays of length 1; 2 arrays of length 2 |
| `rating` and `reviews_count` | 207 rows; rating is a string, reviews_count an integer |
| `stores_count` | 1,118 integers |

All 1,345 non-empty descriptions are strings: minimum 20 chars, median 269, maximum 2,025; 1,149 exceed 100 chars.

There are 19 IDs where detail `name` differs byte-for-byte from the catalogue name. The inspected examples include HTML entity text such as `&amp;` where the catalogue has `&`. Do not replace the catalogue name with detail `name`, silently HTML-decode, or mutate either raw source value. Display both values with their source labels when needed.

## 3. Storage and identity contract

- Treat `dixy_details.json` as a detail-enrichment stream, **not an eighth retailer catalogue**.
- Add a separately versioned S24 schema migration (v2 → v3) with independent detail-import metadata and immutable detail observations. Detail observations reference an existing `(retailer_key='dixy', catalog_product_id)`; they never create catalogue products.
- Preserve source filename, SHA-256, source record count, import time/status, source row index, raw `product_id` type/value, `scraped_at` raw/parsed/status and the entire `raw_record_json`.
- The import records all 8,427 source rows so the snapshot's coverage is auditable. A deterministic status distinguishes rows with detail fields (1,345) from identity/URL/timestamp-only rows (7,082).
- New detail snapshots may add later observations for the same catalogue product. Uniqueness/idempotency is scoped to retailer + source hash and source row index; a retry of the same approved file is a no-op.
- The raw detail fields stay separate from `retailer_product_observations`, `retailer_product_price_observations`, category observations and asset observations. In particular, a detail `price` is not silently merged into the catalogue price history.
- Preserve missing keys, nulls, empty strings, JSON types, source name, source descriptions, breadcrumbs, declared `price_currency` and HTML entities as supplied. The source declares `RUB`; this may be displayed as source metadata, but no promotional/regular semantic role is inferred from `price`.
- The current catalogue title/name and identity remain authoritative for the confirmed catalogue product. Detail fields are a parallel source view with their own timestamp and provenance.

## 4. UI and API contract

- Extend the existing confirmed-product read model with a separate Dixy detail-history section; existing catalogue observation history remains unchanged.
- Show whether the latest detail record is enriched or identity-only. Do not render an empty detail-only record as though fields had been enriched.
- For enriched records, show the source detail name, description, brand, SKU, price and declared currency, breadcrumbs, rating/review count and store count only when the original keys/values support them.
- Show source file/hash/import status/time/row index, detail scrape timestamp and an expandable complete raw detail JSON.
- Read routes remain GET-only and SQLite connections remain `mode=ro` plus `query_only=ON`. No URL/image fetches.

## 5. Implementation and acceptance boundaries

1. Pin the detail source hash and 8,427 row count; verify file state before and after preflight/import.
2. Reject wrong retailer, missing/non-string/empty IDs, duplicate IDs, malformed records, invalid timestamps and any ID not present in the Dixy catalogue. Do not coerce IDs.
3. Exercise the v2 → v3 migration and full detail import only against disposable database copies. Confirm repeat import no-op, counts (8,427 total / 1,345 enriched / 7,082 identity-only), foreign-key check, quick_check and unchanged legacy fingerprint.
4. Extend unit tests for source validation, ID matching, raw preservation, null/missing distinction, idempotency, read-only detail history and schema compatibility.
5. Extend the product detail UI and manual QA on multiple Dixy examples.
6. Update `TODO.md`, `docs/TODO_SPRINTS.md`, `docs/KNOWN_ISSUES.md` where applicable, `CHANGELOG.md` and S24 documentation in the same PR.

**Out of scope:** production SQLite migration/import, changing the existing Dixy catalogue observations, creating new confirmed products, identity promotion, semantic price normalization, external network access, image verification, new retailer adapters, or changes to the legacy chain/SAP/PLU model. Any production migration/import requires a separately reviewed backup, preflight and explicit authorization.

## 6. Local acceptance result (2026-12-03)

Implementation tests, disposable pilot and local browser acceptance passed. See [S24_9_DIXY_DETAIL_ENRICHMENT_ACCEPTANCE_20261203.md](S24_9_DIXY_DETAIL_ENRICHMENT_ACCEPTANCE_20261203.md) for exact test counts, pilot results and the manually checked product IDs.

Production database migration/import remains explicitly out of scope and was not performed.
