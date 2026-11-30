# S24.6 — read-only multi-retailer catalog UI

## Scope

S24 is a parallel catalog model for seven retailer sources: Auchan (`auchan`), Globus (`globus`), Dixy (`dixy`), Chizhik (`chizhik`), Perekrestok (`perekrestok`), Pyaterochka (`5ka`) and Magnit (`magnit`). It is not an extension of the legacy `chain + SAP + PLU` model.

The S24 workspace is a read-only view of the S24 schema. New installations use schema v2; the read model remains compatible with v1 during a controlled migration rollout. It does not create tables, migrate data, import JSON, download images, resolve identity candidates, or enqueue enrichment.

## Read-only contract

- `s24/read_model_v1.py` is the UI query layer for S24 tables.
- Connections use SQLite URI `mode=ro` and `PRAGMA query_only=ON`.
- The read model checks that all nine S24 tables exist and that `schema_version` is either `1` or `2`; unavailable schema returns `available=false`. New storage and importer code require v2.
- The HTTP routes are GET-only:
  - `GET /api/s24/summary`
  - `GET /api/s24/products?retailer=all&identity_status=all&q=&page=1&page_size=25`
  - `GET /api/s24/observations/{observation_id}`
  - `GET /api/s24/imports?limit=50`
- No S24 POST or mutation route is registered. The S24 interface does not expose import or identity-resolution actions.

## UI sections

1. **S24 summary:** seven retailer rows, confirmed product counts, observations, resolved/pending/invalid identities, price/category/asset observations and candidates.
2. **Import journal:** source filename, abbreviated SHA-256, source/committed record counts, import status and timestamp.
3. **Observation browser:** retailer and identity filters, text search, pagination; rows represent source observations and are not collapsed into product rows.
4. **Observation detail:** raw source JSON, source/import metadata, raw price fields, category observations, asset classifications and identity candidates.

## Data interpretation

- Stable product identity is `(retailer_key, external_product_id)`; identical IDs across retailers are separate identities.
- Pending observations have no stable catalog product and remain visible as pending.
- Dixy URL candidates remain unverified/collision metadata; the UI cannot promote them.
- Price fields remain separate by source field name. `semantic_role` and `currency_status` are displayed as stored; values are not normalized to rubles or given current/regular/promo meanings.
- Category slug/id are metadata; they do not become breadcrumb/category-name observations.
- Image URL classification is heuristic only. Only `verified_image` represents a checked image. URLs are shown as links and never fetched by the UI.
- Legacy `catalog_config.py`, legacy selector, importer and enrichment queues remain for Pyaterochka/Perekrestok only.

## Verified smoke

The historical S24.5 disposable-database HTTP/API smoke report is [S24_5_UI_SMOKE_20261127.md](S24_5_UI_SMOKE_20261127.md). It records the six-source test baseline at that time; it does not constitute a Magnit production import or browser acceptance for the expanded source set.

## Tests

- `tests/test_s24_read_model.py`: schema-unavailable behavior, aggregate counts, filters, related observations, import metadata, raw payload and read-only connection write rejection.
- Full repository test command: `python -m unittest discover -s tests -p "test_*.py" -v`.
- Manual/browser acceptance: [MANUAL_TESTING_GUIDE.md](../../qa/MANUAL_TESTING_GUIDE.md), section 8.

## Current source boundaries

The S24 v2 storage/import contract supports the six established source snapshots plus the reviewed Magnit snapshot (21,126 records). This code change does not run a production import: Magnit must not be displayed as imported until a separately authorized apply completes. Verny and Tvoydom remain outside this source set. The later Pyaterochka file with 7,134 records is a different snapshot from the committed 5,643-record baseline. `dixy_details.json` is a separate detail stream, not an additional catalog.
