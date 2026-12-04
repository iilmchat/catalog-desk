# S24.6 local catalogue workspace acceptance — 2026-12-02

## Scope

Manual acceptance of the merged S24 workspace in `main` after PR #16. The test used the user's local working database `pyaterochka_catalog_v9.sqlite3`, schema v2, with the seven retailer imports already committed.

The server was started directly with `ThreadingHTTPServer(("127.0.0.1", 8767), app.Handler)`. This intentionally bypassed `main()`, startup backups and legacy auto-migration helpers. No import, migration, identity promotion, image download or POST mutation was run during this acceptance.

## Local data snapshot observed

| Metric | Result |
| :--- | ---: |
| Schema version | 2 |
| Committed imports | 7 |
| Confirmed products | 174,000 |
| Source observations | 180,884 |
| Resolved observations | 174,000 |
| Pending observations | 6,884 |
| Invalid observations | 0 |
| Price observations | 809,935 |
| Category observations | 324,760 |
| Asset observations | 180,884 |
| Identity candidates | 6,593 |
| Verified assets | 0 |

Magnit: 21,126 confirmed products and observations, 42,252 price observations, zero category observations and 21,126 unverified asset observations.

These are counts observed in this local database on the acceptance date; they are not constants or expected totals for every deployment.

## Automated local checks

- `python -m unittest tests.test_s24_read_model -v`: 12 tests passed.
- `node --check ui_v14/app.js`: passed.
- `GET /api/health`: HTTP 200.
- `GET /api/s24/summary`: HTTP 200; schema v2 and seven retailers.
- `GET /api/s24/catalog?retailer=all&page=1&page_size=5&sort=recent`: HTTP 200; returns 10 rows because catalogue page size is clamped to a minimum of 10.
- Magnit catalogue filter: HTTP 200; total 21,126.
- `GET /api/s24/catalog/147231`: HTTP 200; confirmed product and source observation history present.
- `GET /api/s24/catalog/174000`: HTTP 200; Magnit confirmed product detail present.
- `GET /api/s24/compare?ids=174000,147231`: HTTP 200; returns Magnit and Perekrestok products; `manual_selection=true`, `cross_retailer_identity_confirmed=false`.
- Dixy pending/unverified candidate filter: HTTP 200; 6,593 matching observations.
- Legacy compatibility: `/api/stores` returned two legacy chains; Perekrestok dashboard and product list remained accessible (3,396 matching legacy products; first page returned 10).
- Static resources: `/`, `/static/app.js` and `/static/style.css` all returned HTTP 200. Observed response body character counts: 38,834; 74,085; 43,652 respectively.

## Visual acceptance

The user opened the local UI in a graphical browser and confirmed: **«Все ОК»**. The visual acceptance covered the S24 workspace after the catalogue, product detail and manual comparison API checks.

## Data interpretation retained

- Source price fields remain separate and unclassified; no currency or promotional meaning is inferred.
- Asset URLs remain `unverified`; the UI does not fetch image bytes.
- Dixy URL candidates remain unverified; no identity resolution is performed.
- The selected cross-retailer comparison does not assert that the two products are the same item.
- Legacy store selector remains limited to Pyaterochka and Perekrestok and is not the S24 retailer selector.

## Limits of this acceptance

This was a focused local API/static-resource smoke plus user-confirmed visual review, not a full repository test run or a database fingerprint audit. SQLite SHA-256/WAL hashes were not recorded before and after this specific session. The server was launched without startup migration routines, and the tested S24 read model uses read-only SQLite connections. Future acceptance runs should capture database/WAL fingerprints when an explicit no-write proof is required.
