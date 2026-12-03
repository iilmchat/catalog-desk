# S24.9 — Dixy detail enrichment: локальная приёмка

**Дата:** 2026-12-03  
**Ветка:** `feat/s24-9-dixy-detail-enrichment-20261203`  
**PR:** [#20 — feat(s24): add Dixy detail enrichment stream](https://github.com/iilmchat/catalog-desk/pull/20)  
**Статус:** локальная приёмка пройдена; PR ожидает review/merge.

## 1. Локальные проверки

Все проверки выполнены в Windows/PowerShell из локального репозитория на feature branch.

| Проверка | Результат |
| :--- | ---: |
| `tests.test_s24_schema_migration` | 4 passed |
| `tests.test_s24_dixy_details` | 12 passed |
| `tests.test_s24_read_model` | 17 passed |
| Всего focused Python tests | **33 passed** |
| `node --check ui_v14/app.js` | PASS |

GitHub Actions run #267 на implementation head `63a04ec64d77a55200ad1fee12158935db26d1fe` также прошёл: full Python test suite, JS syntax, Perekrestok/Pyaterochka regression, DOM harness и Chromium smoke.

## 2. Disposable-DB pilot

Команда запускалась с рабочей SQLite в роли read-only source и новой папкой вывода в `%TEMP%`. Backup API создал отдельную SQLite-копию; миграция schema v2 → v3 и detail import выполнялись только на ней.

**Результат: `PILOT=PASS`.**

| Проверка | Фактический результат |
| :--- | ---: |
| Detail source records | 8,427 |
| Exact matches to existing Dixy confirmed products | 8,427 |
| Enriched records | 1,345 |
| Identity-only records | 7,082 |
| Duplicate/unmatched IDs | 0 |
| Repeat import | no-op; 0 новых detail observations |
| Base S24 catalogue table counts | unchanged |
| Legacy objects and row counts | unchanged |
| Source SQLite/WAL before/after | unchanged |
| Source JSON before/after | unchanged |
| SQLite `quick_check` | `ok` |
| Foreign-key violations | 0 |

Disposable DB: `%TEMP%\S24_9_dixy_detail_pilot_20261203_122859\dixy_detail_pilot.sqlite3`  
Pilot report: `%TEMP%\S24_9_dixy_detail_pilot_20261203_122859\dixy_detail_pilot_report.json`

Рабочая SQLite schema не мигрировалась; detail stream в неё не импортировался.

## 3. API acceptance

Сервер был запущен напрямую через `ThreadingHTTPServer` с `Handler`, с явной подменой `DB_PATH` на disposable DB. Функция `main()` не вызывалась, поэтому startup backup/legacy migration routines не запускались.

Использованный адрес: `http://127.0.0.1:8768/`

Проверки:
- `GET /api/health` — HTTP 200, `db=dixy_detail_pilot.sqlite3`, подтверждён правильный disposable DB path.
- `GET /api/s24/summary` — schema v3, семь retailers; прежние catalogue totals сохранились: 174,000 confirmed products и 180,884 observations.
- `GET /api/s24/catalog/135010` — detail stream доступен, enriched record вернулся с полями и import provenance.
- `GET /api/s24/catalog/129706` — detail stream доступен, identity-only record вернулся отдельно.
- `GET /` — HTTP 200, статическая UI-страница загружена.
- Read-model tests подтверждают SQLite `mode=ro`, `query_only=ON` и отказ write-запросов.

## 4. Визуальная браузерная приёмка

Проверены карточки на сервере `8768`, работающем только с disposable DB.

### Enriched: Colgate

- Dixy external ID: `2000582932`; catalog product ID: `135010`.
- Detail observation: `3962`; source record index: `3961`.
- UI показал detail name, описание, brand `Colgate`, SKU, исходную цену `179.9`, объявленную источником валюту `RUB`, breadcrumbs, source hash, import provenance и полный JSON.
- Основное catalogue title осталось в собственной секции истории каталога и не заменялось detail title.
- HTML entity text в описании отображался как исходные экранированные данные.

### Enriched: Fairy Platinum

- Dixy external ID: `2000591971`; catalog product ID: `135010` в API sample selection.
- Detail observation: `5439`; source record index: `5438`.
- UI показал описание (2,025 символов), brand `Fairy`, SKU, исходную цену `199.9`, declared currency `RUB`, breadcrumbs, rating `4.9`, 7 reviews, 2 stores, provenance и полный JSON.
- HTML-like source strings остались текстом; catalogue title не был заменён.

### Identity-only: Hinkali

- Dixy external ID: `2000071441`; catalog product ID: `129706`.
- Detail observation: `135`; source record index: `134`.
- UI явно показал состояние «Только ID / URL / дата» и пояснил отсутствие дополнительных detail fields.
- Raw JSON содержит только `retailer`, `product_id`, `url`, `scraped_at`; запись не представлена как enriched.

## 5. Итог и границы

S24.9 implementation, schema migration на копии, detail import, read-only API и browser UI приняты локально.

Вне выполненной приёмки остаются:
- merge PR #20 в `main`;
- любая отдельная миграция production SQLite schema v2 → v3;
- импорт detail snapshot в production SQLite.

**Production migration/import не выполнялись.** Для них потребуются отдельный reviewed backup, preflight и явное разрешение. Legacy `chain + SAP + PLU` и исходные catalogue/price/category/asset observations не изменялись.
