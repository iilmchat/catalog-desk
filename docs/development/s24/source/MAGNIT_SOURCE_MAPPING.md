# Magnit source mapping — reviewed snapshot

**Snapshot:** `magnit_products.json`  
**Retailer key:** `magnit`  
**Reviewed source SHA-256:** `a205c339ced35cbe868873239f4c49e8e4cde7818f6479a7e8da1c46c0b0b498`  
**Rows:** 21,126  
**Observed `store_code`:** `992301`

## Identity

- `product_id` is a non-empty string for all 21,126 records.
- All 21,126 IDs are unique within this reviewed snapshot.
- The S24 external identity is the source `product_id`, scoped by `retailer_key=magnit`.
- `store_code=992301` is preserved as source context. Its geographic coverage, delivery zone, individual branch identity or representativeness for the entire Magnit network has not been independently established. Do not infer nationwide coverage from this snapshot.

## Store context

- The audited JSON contains only the source field `store_code` for store identity: all 21,126 records declare the string value `992301`; no address, city, region, coordinates, branch type or other store metadata is present in the file.
- The official Magnit trade-point directory identifies ТТ `992301` as `Краснодар 2 Дзержинского` and lists РЦ code `237000`.
- The Magnit catalog page selected with `shopCode=992301` displays the address `Краснодарский край, Краснодар г, им. Дзержинского ул, дом № 42`.
- This is external reference metadata, not a field copied from the product JSON. S24 exposes it only when retailer key, exact reviewed source SHA-256, 21,126-row import counts and the raw string `store_code` match the approved snapshot.
- The imported data represents one trade point only. Do not describe it as representative of the entire Magnit chain. No coordinates, opening hours, format or delivery-zone claims are inferred.

References: [Magnit trade-point directory](https://magnit.ru/np/landings/docs/otpusk/shops.pdf); [Magnit catalog page for ТТ 992301](https://magnit.ru/popular/2192114-vse-dorogi-vedut-k-prizam?shopCode=992301).

## Price fields

- `price` is present in all 21,126 records.
- `old_price` is present as a source field in all 21,126 records; 12,185 values are non-null and 8,941 are null.
- The importer stores `price` and `old_price` as separate raw price observations (42,252 total).
- Currency is not declared by the reviewed source contract. No RUB currency or current/regular/promo role is inferred; semantic role remains unclassified.

## Category fields

- `category_id` and `category_slug` are preserved as source metadata; the reviewed pilot found no mismatches between the two fields.
- The source has no reviewed category path/name observations. The S24 import therefore creates zero category observations for Magnit.
- Do not convert ID/slug into a human-readable category or breadcrumb without a separate source mapping.

## Media

- 21,125 records have a non-null `image_url`; one record has no image URL.
- URLs are classified as image/asset candidates by a local heuristic. All imported assets remain `unverified`.
- The pilot and production workflow do not download or independently verify image bytes.

## Persisted snapshot and import

The dedicated pilot validates the source hash, record count, unique string IDs, retailer/store values, price-field presence/state, category ID/slug relationship and image presence. The separate production workflow verifies the existing six-retailer baseline, creates and checks a SQLite Backup API backup, imports only Magnit atomically, validates final counts and legacy fingerprint, and supports an idempotent no-op rerun.

See [S24_MAGNIT_ONLY_PRODUCTION_IMPORT.md](../S24_MAGNIT_ONLY_PRODUCTION_IMPORT.md) and [TODO.md](../../../../TODO.md) for the import gate and remaining store-context question.
