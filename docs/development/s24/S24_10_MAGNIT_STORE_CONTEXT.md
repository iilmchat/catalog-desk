# S24.10 — Magnit store context

**State:** implementation on `feat/s24-10-magnit-store-context-20261203`; local acceptance pending.  
**Base:** `main` at `96b287d1fe6ee8d51b6f4007481f3700853cd914`.  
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

- [ ] Unit tests cover exact source/hash/count/store-code binding and unknown/mismatched values.
- [ ] Read model exposes the same context from summary/import list and per-observation detail; non-Magnit rows remain unmapped.
- [ ] Read-only API leaves SQLite bytes unchanged.
- [ ] UI shows store code, name, address, regional-center code and source references, with an explicit single-store scope note.
- [ ] Existing raw JSON and catalog product identities remain unchanged.
- [ ] Windows local tests and browser acceptance pass; CI is green.

See [MAGNIT_SOURCE_MAPPING.md](source/MAGNIT_SOURCE_MAPPING.md) for the audited source mapping.
