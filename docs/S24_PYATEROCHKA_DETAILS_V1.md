# S24 — Pyaterochka product details contract v1

**Status:** implemented as a file-only validator/normalizer; validated against the four-product diagnostic snapshot.
**Contract:** `catalog-desk.pyaterochka-product-details`
**Contract version:** `schema_version = 1`
**Retailer key:** `5ka`
**Allowed product URL host:** `5ka.ru`

## 1. Scope and non-goals

The implementation in `s24/pyaterochka_details_v1.py` validates and normalizes Pyaterochka product-detail snapshots. It is deliberately file-only:

- it reads a JSON snapshot and returns a validation report plus normalized records;
- it does not import SQLite helpers, open a catalogue database, create or update products, run migrations, or write to the source snapshot;
- it keeps detail-page price evidence separate from base-catalogue price observations;
- it preserves condition text as unlinked evidence unless the source explicitly associates a condition with a particular price element.

The module's public entry points are:

- `validate_pyaterochka_detail_record(record, index)` — validates one v1 envelope and returns its normalized view;
- `validate_pyaterochka_detail_source(path)` — validates a JSON-array snapshot and returns the source report and normalized records.

## 2. Input envelope

Each source item is an object with these top-level sections:

| Field | Purpose |
|---|---|
| `schema_version` | Contract version; must be integer `1` (boolean is not accepted as integer `1`). |
| `contract` | Exact identifier `catalog-desk.pyaterochka-product-details`. |
| `retailer` | Exact retailer key `5ka`. |
| `identity` | Contains `external_id`, a non-empty string product identifier. Numeric coercion is not performed. |
| `observation` | Source-catalog provenance, source URL, raw catalogue timestamp, details timestamp, page-text quality and diagnostic counters. |
| `product` | Product metadata and detail-page content. |
| `price_evidence` | Main-product price elements and, where applicable, conservative fallback evidence. |
| `source_catalog_record_raw` | Original catalogue record retained in the envelope. The validator does not inspect its content. |
| `source_retailer_value` | Original source retailer value. The validator does not inspect it. |

The source root must be a JSON array. Product IDs must be unique within a snapshot. The validator checks the contract and retailer, the string identifier, timestamps with timezone information, the HTTPS product URL and consistency between the identity and product/observation URLs. The product URL must use the allowed host and identify the same external product.

The source validator reads the file once, computes SHA-256 over exactly those bytes and parses the JSON from the same bytes. It records size and modification time and checks that both are unchanged before and after the read; file identity (`st_dev`/`st_ino`) is not compared. The keyword-only parameters `expected_sha256` and `expected_count` can pin an approved snapshot's digest and record count. `observation.source_catalog_record_sha256` is validated as a 64-character SHA-256 hex digest, but it is not recomputed from `source_catalog_record_raw`.

## 3. Normalized validation report

`validate_pyaterochka_detail_source()` returns a report with the following observed top-level fields:

| Field | Meaning |
|---|---|
| `source_file` | Input filename. |
| `source_path` | Resolved source path. |
| `source_sha256` | SHA-256 of the source file. |
| `source_size_bytes` | Source file size. |
| `source_mtime_ns` | Source file modification time in nanoseconds. |
| `source_record_count` | Number of source records. |
| `unique_product_count` | Number of distinct validated product IDs. |
| `price_observation_count` | Number of normalized price observations. |
| `price_role_counts` | Counts grouped by `old`, `current`, `promotional`, and `unknown`. |
| `fallback_price_count` | Number of accepted fallback price observations. |
| `unlinked_condition_evidence_count` | Number of extracted condition-evidence items not attached to a price. |
| `records` | List of normalized product-detail records. |

The four-record diagnostic fixture was successfully read and validated in the diagnostic run. Its report contained four normalized records. The fixture is external to this repository (see section 6).

## 4. Normalized product-detail record

Each item in `records` has the following observed structure:

| Field | Meaning |
|---|---|
| `schema_version` | Contract version. |
| `contract` | Contract identifier. |
| `retailer` | `5ka`. |
| `external_product_id` | Exact external product ID as a string. |
| `source_catalog_file` | Name of the catalogue source file. |
| `source_catalog_record_sha256` | SHA-256 digest supplied for the matching source catalogue record. Format-validated only; not recomputed from `source_catalog_record_raw`. |
| `source_catalog_scraped_at_raw` | Original catalogue timestamp. |
| `source_catalog_scraped_at_utc` | Parsed UTC catalogue timestamp. |
| `details_scraped_at_raw` | Original detail-page collection timestamp. |
| `details_scraped_at_utc` | Parsed UTC detail-page timestamp. |
| `source_url` | Product detail-page URL. |
| `page_text_quality` | Collector's page-text quality classification. |
| `unscoped_page_image_count` | Diagnostic count of images found outside the product-scoped gallery. |
| `product` | Normalized product metadata. |
| `price_observations` | Zero or more normalized price observations. |
| `condition_evidence` | Condition text preserved independently of prices unless an explicit price link exists. |

### 4.1 Product object

The observed `product` keys are:

- `name`
- `brand`
- `product_url`
- `image_url`
- `image_gallery` — list of objects with `url`, `alt`, and `position`
- `composition`
- `nutrition`
- `attributes`
- `rating`
- `details_text`

Nullable fields remain nullable. An unavailable brand, composition or nutrition value must not be filled by inference. Gallery order is retained through `position`.

### 4.2 Price observation object

The observed `price_observations` item fields are:

| Field | Meaning |
|---|---|
| `observation_index` | Stable position/index within this product's extracted price evidence. |
| `value` | Normalized monetary value represented as a decimal string. |
| `currency` | Currency code; the diagnostic sample uses `RUB`. |
| `price_role` | `old`, `current`, `promotional`, or `unknown`, derived conservatively from the source label/evidence. |
| `condition` | Explicitly linked price condition, otherwise `null`. |
| `source_label` | Original nearby source label, where present. |
| `source_context` | Original nearby text context, where present. |
| `evidence_type` | Main scoped DOM evidence or accepted structured fallback evidence. |
| `visual_visibility_confirmed` | Whether visual layout visibility was actually confirmed. |
| `parts_match` | Whether the collected monetary parts agree. |
| `fallback_scope` | Scope used when a fallback was accepted. |
| `fallback_basis` | Evidence basis for the fallback. |
| `fallback_confidence` | Confidence classification for the fallback. |

Main scoped prices and fallback prices are represented in the same normalized observation collection, while preserving the evidence type and visibility status. A fallback is not treated as visually confirmed merely because structured metadata and DOM text parts exist.

## 5. Price interpretation rules demonstrated by the four-product sample

The four-product diagnostic fixture contains the following cases:

| Product ID | Product | Detail evidence | Contract interpretation |
|---|---|---|---|
| `3410715` | Лото Десятое Королевство | No heading-scoped main price; one exact-product metadata value and unique DOM ruble/kopeck parts agree at 1,549 RUB. Layout boxes were zero-sized. | Accept only through the conservative fallback path; keep `visual_visibility_confirmed = false`. This is structured metadata plus unique DOM evidence, not a visually verified price. |
| `4314537` | Сметана Parmalat Comfort | One main scoped price: 169.99 RUB, label `Цена`. | One `current` price observation. |
| `4442429` | Машинка для стрижки волос Rowenta | One main scoped price: 6,999.99 RUB, label `Цена`. Page-wide price nodes are numerous, so the heading-scoped main-product evidence is the relevant evidence. | One `current` main-product price observation; do not use unrelated page-wide/recommendation price nodes. |
| `4415801` | Творожок детский Агуша | Two main scoped prices: 41.99 RUB with label `Старая цена`; 37.79 RUB with label `Цена`. Detail text separately contains repeated `% от 4 шт` text. | Preserve 41.99 as `old` and 37.79 as `current`. Preserve `% от 4 шт` as unlinked condition evidence: the fixture does not prove that the condition belongs specifically to 37.79. |

### 5.1 Fallback acceptance

The v1.1 validator applies conservative safeguards to fallback evidence:

- fallback is not accepted together with a main heading-scoped price;
- fallback requires an explicit diagnostic result that no heading-scoped main price was found;
- fallback evidence must meet the exact-product URL/ID and uniqueness/matching checks represented in the source diagnostics;
- the visual visibility flag remains false when non-zero layout boxes were not confirmed.

A fallback value must not overwrite the source catalogue's base `price_min` or `price_max`. It is a separate detail-page observation with a distinct evidence basis.

### 5.2 Price roles and conditions

A source label such as `Старая цена` supports the `old` role; `Цена` supports `current` in the tested cases. Role assignment must remain conservative. The existence of a nearby or repeated quantity badge does not by itself prove that a particular price is conditional. Conditions remain separate until the collector provides a direct association (for example, a scoped DOM relationship between the badge and the price element).

## 6. Four-product diagnostic validation and test status

The following checks have been run from the project on 2026-12-04:

| Test group | Result |
|---|---:|
| `tests.test_s24_pyaterochka_details` | 17 collected: 16 passed, 1 skipped (no `PYATEROCHKA_DETAILS_FIXTURE`) |
| `tests.test_s24_dixy_details` | 12 passed |
| `tests.test_s24_schema_migration` | 4 passed |
| **Total** | **32 passed, 1 skipped** |

The four-product real snapshot is **not included in this repository** and is not a required fixture for a normal test run. Without `PYATEROCHKA_DETAILS_FIXTURE` the opt-in test is skipped; if the variable is set but the file is missing, the test fails. The snapshot used for the earlier diagnostic run was:

`D:\Temp\catalog-desk\pyaterochka_s24_details_probe_v2_6_merged.json`

The existing Dixy detail tests and S24 schema migration tests also passed. These are test results only; they do not establish that a Pyaterochka database import path is implemented. Schema v4 exists (see section 7), but this validator is not connected to it.

## 7. Database schema context

**Historical v3 state.** The S24 detail tables in schema v3 had retailer `CHECK` constraints allowing only `dixy` in both `retailer_product_detail_imports` and `retailer_product_detail_observations`, and the schema validation routine enforced the same Dixy-only constraint. For that v3 state the Pyaterochka file contract must not be sent to the Dixy database writer or inserted into those tables as-is.

**Current v4 state.** Schema v4 is implemented and integrated into `s24/schema_v1.py` (`SCHEMA_VERSION = 4`). Its shared detail stream accepts all seven registered retailers, including `5ka`, and the v3-to-v4 migration rebuilds the two original detail tables while preserving existing Dixy rows, IDs, indexes, triggers and foreign keys. The production SQLite database has **not** been migrated to v4.

The Pyaterochka Detail Validator remains a file-only validator: it is not connected to schema v4, no production writer persists its normalized records, and the existence of the v4 tables does not create an integration path for it.

The existing migration tests confirm that v2-to-v3 creates detail tables without changing catalogue rows, and that tested migration paths preserve rows, IDs, sequences, indexes, triggers and foreign keys.

## 8. Proposed direction for a future shared details stream (design only)

This section is a design proposal, not implemented code or an approved migration.

### 8.1 Source adapters and shared persistence

Keep source-specific adapters/validators separate:

- Pyaterochka adapter validates the `catalog-desk.pyaterochka-product-details` envelope and produces normalized records;
- Dixy adapter keeps its own source validation and exact catalogue identity matching;
- a future shared persistence layer accepts already validated, normalized detail records and applies common transaction/idempotency rules.

This avoids retailer-specific conditionals spreading through a single parser and avoids weakening each source's validation rules.

### 8.2 Existing-product-only identity rule

A detail observation must resolve to exactly one already-confirmed catalogue product for the same retailer and exact external ID. A details import must never create a catalogue product, resolve a pending identity, or silently coerce an external ID.

### 8.3 Suggested persisted data groups

The future schema should consider these distinct concerns:

1. **Detail import manifest** — retailer, source filename/hash/size/mtime, timestamps, record counts and staged/committed status.
2. **Immutable detail observations** — exact catalogue product link, external ID, source URL/timestamps and unmodified source JSON (and, if useful, a separately versioned normalized JSON representation).
3. **Detail price observations** — one row per price evidence item, linked to a detail observation; value, currency, role, optional explicitly linked condition, source label/context, evidence type, visibility flag and fallback provenance.
4. **Condition evidence** — separately stored text/evidence locator when the condition cannot be reliably attached to one price. A nullable price-observation link may be populated only when the source explicitly establishes the association.
5. **Detail gallery assets** — preserve ordered detail-page image URLs separately from base-catalogue assets until a dedicated reconciliation/verification policy exists.

The base catalogue's `retailer_product_price_observations` must remain semantically separate from detail-page price evidence. The latter must not silently overwrite or be merged into source `price_min`/`price_max` observations.

### 8.4 Migration requirements

Because SQLite cannot directly alter an existing `CHECK` constraint, a migration that generalizes the current Dixy-only detail tables will likely need a controlled table rebuild. The migration design and tests must explicitly preserve:

- existing Dixy detail import IDs and observation IDs;
- all import and observation rows and raw JSON;
- uniqueness and foreign-key relationships;
- indexes and immutability triggers;
- `sqlite_sequence` state where relevant;
- existing catalogue products and all legacy row counts.

The allowed retailer set must be explicit and validated, not unrestricted. The exact migration version and DDL should be chosen only after inspecting the full current schema and migration framework.

### 8.5 Idempotency and immutability

A repeat import of the same `(retailer_key, source_sha256)` should be a verified no-op only when the committed manifest counts and stored observation counts agree. A partial or inconsistent prior import must fail closed. Detail observations and their price/condition evidence should be append-only; corrections should arrive as a new source snapshot/observation rather than mutating historical evidence.

### 8.6 Safe rollout sequence

1. Approve the shared logical model and field semantics.
2. Write migration DDL and migration tests against disposable databases only.
3. Add common persistence code and retailer adapters without invoking a production database.
4. Run existing Dixy, Pyaterochka and full S24 test suites.
5. Run a disposable pilot that proves repeat-import no-op, immutability, exact identity matching, and preservation of all existing catalogue counts.
6. Only after a separate explicit approval, prepare production backup/preflight/apply/verification steps.

## 9. Explicitly not done

As of this document:

- no Pyaterochka detail records have been imported into SQLite;
- no production database has been opened or modified by the Pyaterochka v1.1 validator;
- at the time of the diagnostic run no S24 schema migration beyond v3 existed; schema v4 has since been implemented and integrated in `s24/schema_v1.py`, but it has not been applied to the production SQLite database;
- no shared multi-retailer details writer for normalized Pyaterochka records exists; the v4 tables do not connect this validator to production;
- no source collector changes or expanded detail snapshot have been approved;
- no files have been staged or committed to Git as part of this documentation step.
