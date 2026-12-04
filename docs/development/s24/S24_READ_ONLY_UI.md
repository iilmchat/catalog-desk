# S24 — read-only multi-retailer catalogue workspace

## Scope and current state

S24 is a parallel catalog model for seven retailer sources: Auchan (`auchan`), Globus (`globus`), Dixy (`dixy`), Chizhik (`chizhik`), Perekrestok (`perekrestok`), Pyaterochka (`5ka`) and Magnit (`magnit`). It is independent of the legacy `chain + SAP + PLU` model, which remains limited to the Pyaterochka/Perekrestok workflows.

The working S24 database accepted on 2026-12-02 contains seven committed imports, 174,000 confirmed products and 180,884 source observations. These are observed counts for that local database snapshot, not constants built into the application. Details and verification evidence: [S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md](S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md).

## Database profile

The server is bound to exactly one SQLite file per process. The S24 profile is
started on port 8767 with the existing database:

```powershell
.\run_catalog_ui_s24.ps1
# or
python catalog_ui_server_v14.py --database "C:\...\pyaterochka_catalog_v9.sqlite3" `
  --profile-key s24 --profile-name "S24" --port 8767
```

An explicit `--database` path is validated before the server starts. A missing
or invalid file fails with exit code 2 and does not create an empty SQLite
database. Startup backups and migrations are disabled by default; use
`--migrate` once for an old schema. `/api/health` reports the absolute database
path, filename, access mode, connection status, legacy/S24 schema versions and
the data-backed networks.

A separate Grocery database can run at the same time on port 8768 with
`--read-only`. It has no S24 tables, so `/api/s24/*` returns 404 there and the
S24 section is hidden in the UI. See [docs/PROFILES.md](../../PROFILES.md) for
both profiles and their limitations.

## Read-only contract

- `s24/read_model_v1.py` is the UI query layer for S24 tables.
- Connections use SQLite URI `mode=ro` and `PRAGMA query_only=ON`.
- The read model checks the nine base S24 tables and supports schema v1/v2/v3. Schema v3 adds the independent Dixy detail-import and detail-observation tables; schema v1/v2 catalog reads remain supported. The production catalogue baseline remains schema v2 until a separately approved migration.
- No S24 route imports JSON, downloads images, resolves identity candidates, changes source observations or enqueues enrichment.
- S24 comparison is a caller-selected view only; it never confirms that products from different retailers are the same item.
- The HTTP routes are GET-only:
  - `GET /api/s24/summary`
  - `GET /api/s24/catalog/facets?retailer=all&limit=250` — ограниченные списки брендов и категорий с количеством товаров из последних подтверждённых наблюдений.
  - `GET /api/s24/catalog?retailer=all&q=&category=&brand=&sort=recent&page=1&page_size=50` — точный фильтр бренда; сортировка также поддерживает `observations`.
  - `GET /api/s24/catalog/{catalog_product_id}`
  - `GET /api/s24/compare?ids={id1},{id2}` — 2–6 confirmed product IDs
  - `GET /api/s24/products?retailer=all&identity_status=all&candidate_status=all&q=&page=1&page_size=25`
  - `GET /api/s24/observations/{observation_id}`
  - `GET /api/s24/imports?limit=50`
- No S24 POST/mutation route is registered. Import and identity promotion are not available from the S24 UI.

## UI sections

1. **S24 summary:** seven retailer rows; confirmed products, observations, identity states, price/category/asset counts and candidate totals.
2. **Confirmed-product catalogue:** one row per retailer-scoped confirmed identity; retailer options come from S24 summary; category/brand options come from bounded live facets for the selected retailer; search, exact brand filter, category filter, sorting by recent/name/brand/ID/observation count and page size 25/50/100.
3. **Expanded product detail:** retailer-scoped product identity and last-observation fields (brand, UOM, source category slug/ID and links); per-observation source/import provenance (external-ID evidence, timestamps, filename/hash/import status and row index); separate raw price fields and their stored parse/quality/semantic/currency metadata; category observations; asset URLs with classification and verification status; identity candidates; field-by-field source payload and expandable full raw JSON. Each observation is independently collapsible. Values are rendered as stored and are not normalized or promoted to inferred facts. Under schema v3, Dixy products may also expose a separate detail-enrichment history with its own import provenance, raw fields and scrape timestamps. Identity-only detail rows are labelled as such and are not counted as enriched.
4. **Manual comparison:** side-by-side view for 2–6 manually selected products. The response explicitly reports `cross_retailer_identity_confirmed=false`.
5. **Observation browser:** retailer, identity-status and candidate-status filters, text search and pagination. Pending observations remain separate from confirmed products.
6. **Observation detail:** raw source JSON, import metadata, raw price values, category observations, asset classifications and identity candidates.
7. **Import journal:** source filename/hash, source and committed record counts, status and timestamp.

The catalogue read model clamps `page_size` to 10–100. A smaller requested value is normalized to 10.

## Data interpretation and safeguards

- Stable product identity is `(retailer_key, external_product_id)`; an identical external ID in another retailer is a different identity.
- Pending observations have no stable catalog product and remain pending.
- Dixy URL candidates are unverified candidate metadata; the UI cannot promote them.
- Price fields remain separate by source field name. `semantic_role` and `currency_status` are displayed as stored; values are not normalized to rubles or assigned current/regular/promo meanings.
- Category slug/ID metadata does not become a breadcrumb/category-name observation.
- Image URL classification is heuristic. Only `verified_image` represents a checked image. URLs are shown as links and never fetched by this UI.
- No automatic cross-retailer matching, cheapest-price ranking or price normalization is inferred.
- Legacy `catalog_config.py`, selector, importer and enrichment queues remain for Pyaterochka/Perekrestok only.

## Source boundaries

- Six initial source snapshots (Auchan, Globus, Dixy, Chizhik, Perekrestok, Pyaterochka) are pinned in [SOURCE_SNAPSHOT_MANIFEST.json](source/SOURCE_SNAPSHOT_MANIFEST.json).
- Magnit is a separately reviewed snapshot and is imported via the dedicated guarded workflow documented in [S24_MAGNIT_ONLY_PRODUCTION_IMPORT.md](S24_MAGNIT_ONLY_PRODUCTION_IMPORT.md). The source mapping records `store_code=992301`; geographic/store coverage is not inferred from that code.
- Verny and Tvoydom are not part of the current seven-source baseline.
- The later Pyaterochka file with 7,134 records differs from the imported 5,643-record baseline and requires separate review before any import.
- `dixy_details.json` is a detail stream, not an eighth catalog source. The audited snapshot contains 8,427 unique string IDs with exact matches to the Dixy catalogue; only 1,345 rows have additional detail fields and 7,082 are identity/URL/timestamp-only. Its storage is separate from catalogue observations and it never creates products. The source snapshot is pinned in [S24_9_DIXY_DETAIL_ENRICHMENT.md](S24_9_DIXY_DETAIL_ENRICHMENT.md).

## Tests and acceptance

- Focused read-model tests: `python -m unittest tests.test_s24_read_model -v`.
- Database profile/isolation tests: `python -m unittest test_database_profiles -v`.
- Dixy detail validation/import/migration tests: `python -m unittest tests.test_s24_dixy_details tests.test_s24_schema_migration -v`.
- Disposable Dixy pilot CLI: `python tools/s24_dixy_detail_pilot.py --source-db <existing-sqlite> --detail-json <dixy_details.json> --out-dir <new-empty-directory>`. The source DB is opened read-only and all migration/import writes target only the disposable copy.
- Full repository suite: `python -m unittest discover -s tests -p "test_*.py" -v`.
- Manual acceptance checklist: [MANUAL_TESTING_GUIDE.md](../../qa/MANUAL_TESTING_GUIDE.md), section 8.
- Local browser/API acceptance: [S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md](S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md).
- Historical six-source disposable-DB smoke: [S24_5_UI_SMOKE_20261127.md](S24_5_UI_SMOKE_20261127.md).
