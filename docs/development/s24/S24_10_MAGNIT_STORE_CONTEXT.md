# S24.10 — Magnit store context

**State:** implementation and Windows/API/browser acceptance completed 2026-12-03; PR #21 merged into `main` on 2026-12-03 (`235ceba659de8ced0e084201f340ee2b2eef531b`).
**Base before PR:** `main` at `96b287d1fe6ee8d51b6f4007481f3700853cd914`. **Merged main:** `235ceba659de8ced0e084201f340ee2b2eef531b`.
**Source snapshot:** `magnit_products.json`, 21,126 records, SHA-256 `a205c339ced35cbe868873239f4c49e8e4cde7818f6479a7e8da1c46c0b0b498`.

## 1. Source audit

The local read-only audit on 2026-12-03 confirmed:
- 21,126 records and the pinned reviewed SHA-256.
- `store_code` is present in all 21,126 records, always as the string `992301`.
- No other store/location fields were found: no address, city, region, coordinates, branch type, warehouse or delivery-zone key.
- The source file remained unchanged; SQLite was not opened.

## 2. Public reference mapping

The external store context is kept distinct from the raw product source:

| Field | Value | Evidence |
| :--- | :--- | :--- |
| Source field | `store_code` | Local source audit |
| Trade-point code | `992301` | Local source audit; official Magnit directory |
| Trade-point name | Краснодар 2 Дзержинского | Official Magnit trade-point directory |
| Address | Краснодарский край, Краснодар г, им. Дзержинского ул, дом № 42 | Magnit catalog page with `shopCode=992301` |
| Regional-center code | `237000` | Official Magnit trade-point directory |

References: [Magnit trade-point directory](https://magnit.ru/np/landings/docs/otpusk/shops.pdf) and [Magnit catalog page selected for `shopCode=992301`](https://magnit.ru/popular/2192114-vse-dorogi-vedut-k-prizam?shopCode=992301).

No coordinates, opening hours, store format, delivery radius or nationwide coverage are inferred.

## 3. Implementation boundary

- Keep the existing raw `store_code` exactly as supplied in each observation's `raw_record_json`.
- Add a read-only, source-hash-pinned metadata resolver for the exact reviewed Magnit snapshot only.
- Expose context in the S24 retailer summary, import journal and Magnit source-observation detail.
- Bind the label to retailer key `magnit`, exact source SHA-256, 21,126 source/committed rows and a raw string value `992301`. Unknown hashes, non-string codes, other codes and incomplete imports return no resolved context.
- The context is import/snapshot metadata, not product identity, product attribute, price meaning or a second retailer.
- No SQLite schema migration, production database write, product observation rewrite, network lookup at runtime or Magnit source import is part of this task.

## 4. Acceptance

- [x] Unit tests cover exact source/hash/count/store-code binding and unknown/mismatched values.
- [x] Read model exposes the same context from summary/import list and per-observation detail; non-Magnit rows remain unmapped.
- [x] Read-only API uses the existing `mode=ro` / `query_only=ON` model; the focused immutability test confirms database bytes remain unchanged during reads.
- [x] Browser observation detail shows store code, name, address, regional-center code, source references and the explicit single-store scope note.
- [x] Original raw JSON, source `store_code` value and retailer-scoped product identity remain unchanged.
- [x] Windows local tests, isolated API smoke and browser acceptance passed; GitHub Actions run #276 passed for implementation head `18123a725c380f6ff71ef6b46ddd5dc5885a4af7`; post-merge `main` CI run #279 (`47111037122`) also completed successfully on merge commit `235ceba659de8ced0e084201f340ee2b2eef531b`.

See [MAGNIT_SOURCE_MAPPING.md](source/MAGNIT_SOURCE_MAPPING.md) for the audited source mapping.

### Local acceptance record (2026-12-03)

- Focused Windows checks: 3 store-context tests + 19 S24 read-model tests + 16 Magnit pilot regression tests = **38 passed**; `node --check ui_v14/app.js` and `git diff --check` passed.
- Production SQLite was opened read-only to create an isolated temporary copy using SQLite backup. Source quick check was `ok`, foreign-key violations were 0, and SHA-256 of the production DB/WAL/SHM set was unchanged across copy creation.
- The isolated server was started directly with `Handler` on port 8769, with `DB_PATH` redirected to the temporary copy; `main()` and migration routines were bypassed. Health, summary, import journal, observation detail, confirmed-product detail, index and app.js returned successfully.
- API assertions covered Magnit import #7 (21,126 committed rows), store context for code `992301`, non-Magnit isolation, observation #159759/product #152875, and raw source value preservation.
- Browser acceptance: observation #180884 / confirmed product #174000 displayed the store name, address, regional-center code, source field/type, exact snapshot SHA/count/date, reference links and single-store scope warning.
- No production migration, import, source rewrite or image download was performed.

### Post-merge verification

- PR #21: merged 2026-12-03; merge commit `235ceba659de8ced0e084201f340ee2b2eef531b`.
- GitHub Actions run #279 (`47111037122`) on `main` completed with conclusion `success`.
