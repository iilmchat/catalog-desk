# Changelog

## [Unreleased] — S24 multi-retailer catalogue workspace

### S23 — девять сетей и внешние api-snapshot (2026-12-04)
- В `catalog_config.py` зарегистрированы девять сетей — `5ka`, `perekrestok`,
  `auchan`, `globus`, `dixy`, `chizhik`, `verny`, `magnit`, `tvoydom`;
  домены, SAP, хосты фото, маркеры `source` и папки данных.
- `chain_from_source()` понимает маркеры `*-api-snapshot` всех сетей и
  псевдонимы доменов (`verno-dostavka.ru` → `verny`).
- `exports.source` и `exports.collection_mode` — происхождение снимка видно
  в базе, а не только в исходном JSON.
- CD-ADR-007: внешние `api-snapshot` из проекта `grocery` разрешены отдельно
  от DOM-правила ADR-001.
- README, TODO и GET_STARTED описывают девять сетей и импорт снимков
  `grocery`; добавлен пример `--chain magnit`.
- Тесты реестра сетей и импорта проверяют новые маркеры и сохранение
  происхождения.
- Приняты снимки семи новых сетей: 225 132 товара, 226 557 наблюдений цен,
  757 файлов; дублей, сирот и NULL-цен нет, `integrity_check` — ok.
- Числовые категории Магнита и Твоего дома заменены человекочитаемыми:
  Магнит — 273 категории (278 ID из 279), Твой дом — 28 верхнеуровневых
  (502 раздела из 558). Оба снимка переимпортированы после резервной копии
  `pre_names`; 159 товаров без распознанного раздела — в «Прочее».

### S24.10 — Magnit store context (реализация, локальная приёмка и merge PR #21 завершены)
- Read-only mapping for the reviewed Magnit snapshot identifies source `store_code=992301` as the trade point «Краснодар 2 Дзержинского», address `Краснодарский край, Краснодар г, им. Дзержинского ул, дом № 42`, regional-center code `237000`.
- Context is bound to the exact reviewed source SHA-256/count and raw string store code; it is reference metadata, not a product field. The snapshot represents one trade point, not the whole Magnit chain.
- No schema migration or production SQLite write is part of S24.10.

### Verified (local acceptance, 2026-12-03)
- Windows focused checks: 3 store-context + 19 S24 read-model + 16 Magnit pilot regression tests = **38 passed**; `node --check ui_v14/app.js` and `git diff --check` passed.
- Production SQLite quick check was `ok`, foreign-key violations were 0; a temporary SQLite backup was created. Production DB/WAL/SHM SHA-256 fingerprints were unchanged across copy creation.
- Direct isolated server startup used `Handler` with `DB_PATH` redirected to the disposable copy, bypassing `main()` and migrations. Health, S24 summary, imports, observation detail, confirmed-product detail and static UI routes were verified.
- API checks: Magnit import #7 is committed with 21,126 rows; store context resolves only for Magnit and exact source code `992301`; the raw source value is preserved. Summary/import/observation/product history routes passed.
- Browser Source Trace acceptance: observation #180884 / confirmed product #174000 displayed source field/type, store code, name, address, regional-center code, reviewed snapshot SHA/count/date, reference links and explicit single-store scope note.
- GitHub Actions run #276 passed for implementation head `18123a725c380f6ff71ef6b46ddd5dc5885a4af7`; post-merge `main` CI run #279 (`47111037122`) passed on merge commit `235ceba659de8ced0e084201f340ee2b2eef531b`.
- PR #21 merged on 2026-12-03. No production migration/import, source rewrite or image download occurred.

### S24.9 — Dixy detail enrichment stream (реализация и локальная приёмка завершены; PR #20 merged в main)
- Добавлена отдельная S24 schema v3 migration с detail-import journal и неизменяемыми detail observations; исходные catalogue observations и price/category tables не переписываются.
- Добавлены source validator и disposable-DB pilot: точный string-ID join только с существующими Dixy products, hash/count pinning, import idempotency, FK/quick_check и сравнение legacy/base S24 counts.
- Read-only product detail model и UI получили отдельную историю Dixy detail observations с provenance и raw JSON; отсутствующие поля не восстанавливаются, основной каталоговый заголовок не заменяется.
- Production SQLite migration/import не запускались и требуют отдельного backup/preflight/явного разрешения.

### Verified (local acceptance, 2026-12-03)
- Windows focused checks: 4 schema migration tests + 12 Dixy detail tests + 17 S24 read-model tests = 33 passed; `node --check ui_v14/app.js` passed.
- Disposable pilot: 8,427 detail observations; 1,345 enriched; 7,082 identity-only; all 8,427 IDs matched existing Dixy confirmed products; repeat import was a no-op; FK=0; `quick_check=ok`; legacy fingerprint unchanged; source SQLite/WAL and source JSON unchanged.
- Direct local acceptance server used only the disposable schema-v3 DB (not the working production DB); API health, S24 summary, enriched and identity-only product detail routes and static UI returned successfully.
- Browser acceptance: Colgate `2000582932` and Fairy `2000591971` showed source fields/provenance/raw JSON separately from catalogue history; Hinkali `2000071441` remained explicitly `identity_only`. Catalogue titles were not replaced; raw HTML entity strings remained escaped text.
- GitHub Actions run #267 passed for implementation head `63a04ec64d77a55200ad1fee12158935db26d1fe`. Documentation acceptance update is recorded in this PR; its resulting CI run must pass before merge.

### S24.8 — расширенная карточка подтверждённого товара
- Карточка раскрывает сведения последнего снимка, provenance импорта, отдельные price/category/asset observations, identity candidates и полный исходный JSON.
- История каждого наблюдения разворачивается отдельно; исходные значения и статусы показываются без нормализации цены/валюты и без подтверждения URL изображений.
- Используется существующий read-only detail endpoint; изменения схемы и записи в SQLite не требуются.

### S24.7 — каталог
- Добавлены динамические списки сетей, категорий и брендов на основе S24 read model; бренды фильтруются точным совпадением без объединения товаров разных сетей.
- Каталог получил быстрый поиск с debounce, выбор размера страницы 25/50/100 и сортировку по количеству наблюдений.
- Все новые запросы остаются GET-only и используют SQLite `mode=ro` / `query_only=ON`.

### Added
- S24 confirmed-product catalogue: retailer/text/category filters, sorting, pagination, per-product detail with observation history and manual comparison of 2–6 selected products (PR #16).
- Read-only GET routes for confirmed catalogue, product detail and manual comparison; candidate-status filtering in the observation browser.
- Magnit schema v2 integration and a separate guarded Magnit-only production import workflow over the verified six-retailer baseline (PR #13–#15).
- Source mapping for the reviewed Magnit snapshot and a dated local API/UI acceptance report for the seven-source workspace.
- S23 DOM/payload regression harness: LinkeDOM (PR #9) and real Chromium smoke on captured pages (PR #10).
- Field-level extraction provenance in `_catalog_meta` for captured fields, including source URL, capture time and extraction method (PR #11).
- Refresh-token regression tests for repeatable read-only claims, TTL expiry, concurrent record guards and token consumption after successful writes (PR #11).

### Fixed
- Loopback API request validation now checks peer, Host and Origin and rejects unbounded/invalid POST bodies; valid POST bodies must be bounded UTF-8 JSON objects with `application/json` (PR #11).
- Provenance imports now retain `collection_mode`, `source_url` and `captured_at` from the source snapshot for both single refresh and regular detail import (PR #11).

### Changed
- S24 source set is now seven retailers: Auchan, Globus, Dixy, Chizhik, Perekrestok, Pyaterochka and Magnit.
- Legacy `chain + SAP + PLU` remains separate and continues to serve the Pyaterochka/Perekrestok collection workflow.
- Product identity remains retailer-scoped. Manual cross-retailer comparison does not infer identity matches.
- Raw source price fields, currency status, semantic role and asset verification state remain unchanged; no inferred currency, price meaning or verified image is introduced by the UI.
- Documentation and QA checklists distinguish the six-source 2026-11-27 smoke baseline from the seven-source local acceptance on 2026-12-02.

### Verified
- PR #16 GitHub Actions CI passed; local `tests.test_s24_read_model`: 12 tests passed; `node --check ui_v14/app.js` passed.
- Local acceptance against the working SQLite database: S24 summary/catalog/Magnit/detail/compare/Dixy candidate filter returned HTTP 200; legacy stores/dashboard/products remained available; `/`, `/static/app.js`, `/static/style.css` returned HTTP 200.
- User confirmed visual acceptance of the S24 workspace on 2026-12-02.
- Observed local DB totals at acceptance: 7 committed imports, 174,000 confirmed products, 180,884 observations, 809,935 price observations, 324,760 category observations, 180,884 asset observations, 6,593 identity candidates and 0 verified assets. These are a dated environment snapshot, not hard-coded application constants.
- The acceptance server was started directly with `Handler`, bypassing normal startup migration routines. No import or migration command was run during acceptance. The full evidence is in [S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md](docs/development/s24/S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md).

### Remaining
- CD-024/CD-025 remain open for additional real/captured Perekrestok description/composition states and field-level live validation.
- S24 follow-ups: review the 7,134-row Pyaterochka snapshot, then plan Verny and Tvoydom adapters. Magnit store context (S24.10) and Dixy detail stream (S24.9) are implemented and locally accepted. See [TODO.md](TODO.md).

Все значимые изменения проекта фиксируются в этом файле. Формат — [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/), версионирование — [Semantic Versioning](https://semver.org/lang/ru/).

## [17.0.0] — 2026-11-26

**Тема:** V17 — качество применимых данных; S23 — надёжность DOM-сбора и браузерная регрессия.

### Verified
- Ручной smoke test одноразового обновления выполнен на реальных карточках: Пятёрочка PLU `4275044` и Перекрёсток PLU `4414429`. В обоих случаях userscript подтвердил обновление; массовая очередь не затронута. Это подтверждает путь single-refresh и отсутствие побочного запуска batch, но не заменяет отдельную проверку каждого сохранённого поля и состояний раскрытия описания.

### Added
- Playwright/Chromium smoke harness для captured pages обеих сетей: настоящий browser DOM/layout/innerText, computed visibility и раскрытие скрытого описания кликом. Тесты полностью offline и не вызывают локальный API, userscript batch или single-refresh.

### Added
- DOM-backed regression harness на LinkeDOM и captured HTML fixtures обеих сетей: проверка userscript payload, изоляции product-screen, секций description/composition, скрытых блоков и исключения рекомендаций/отзывов. Harness запускается в CI; layout и `innerText` моделируются shim-функциями, это не полноценный браузерный движок.

### Fixed
- Извлечение описания Пятёрочки останавливается на следующей секции карточки, а не только на кнопке «Показать полностью»; состав извлекается только из самостоятельной подписи секции.
- Перекрёсток не принимает скрытый `[data-qa="product-description"]` за видимое описание; парсеры обеих сетей используют построчные границы состава без ASCII `\b`.

### Changed
- Сверена документация V17/S23 с фактическим состоянием `main` после merge PR #8: V17 отмечен завершённым, решение о dedicated-column SQLite migration явно отложено, статусы CD-024/CD-025 и покрытие обеих сетей уточнены.
- Проведён аудит PR #7: изменения пересекаются с актуальными userscript из PR #8; предложенный текстовый поиск описания Перекрёстка не переносится из-за риска захвата скрытого/SEO-текста. PR #7 не используется как источник для merge; его тестовый DOM stub заменяется полноценным DOM harness в S23.

### Added
- Сокращённые DOM regression-фикстуры, сформированные по переданным HTML-снимкам обеих сетей: Перекрёсток PLU 4414429 и Пятёрочка PLU 4275044; добавлены Python-тесты `product-screen`, breadcrumbs, цены, фото, состава и характеристик.
- Для userscript Пятёрочки добавлено ограничение сбора узлом `[data-qa="product-screen"]`; рекомендации и внешняя разметка страницы не попадают в текст карточки. Из видимого блока «Описание» извлекается фактическое описание.

### Changed
- Таксономия Перекрёстка учитывает реальную категорию «Для Нового года» как `non_food`.
- На сохранённой странице Пятёрочки доступна только цепочка «Главная / Каталог / товар» без явной категории. Классификация остаётся `unknown`; заголовок «Агар ... пищевой» намеренно не используется как доказательство класса.

### Verified
- DOM-тесты подтверждают для ёлочки: цена 1399.99 RUB, фото, состав «Полиэтилен, джут.», вес 0.37 кг, бренд Маркет, страна Китай и атрибут «Срок хранения: не ограничен».
- DOM-тесты подтверждают для агара: цена 134.99 RUB, фото, БЖУ 0.4 / 0.0 / 0.0 и 174.0 ккал, описание, состав, вес 0.007 кг, срок 365 дней, условия хранения и бренд Dr. Bakers.

### Added
- Базовая модель качества каталога V17: классы food / pet_food / non_food / unknown, применимость атрибутов отдельно от результата извлечения и расчёт полноты по обязательным применимым полям.
- Для непродовольственных карточек общий блок «Состав» направляется в материалы, а не в пищевые ингредиенты; неизвестная классификация сохраняет текст для проверки.
- Документирована политика: `docs/PRODUCT_DATA_QUALITY.md`; добавлены unit- и integration-тесты для пищевых, непродовольственных и неизвестных товаров.
- Карточка товара показывает полноту применимых данных, класс товара, материалы и статус «БЖУ не применимо» для non-food.

### Changed
- Userscripts Перекрёстка и Пятёрочки определяют класс по breadcrumbs / категории, не по одному названию; передают applicability и семантический тип состава. Для Пятёрочки добавлены Cyrillic-safe границы парсинга БЖУ и состава. Парсер состава Перекрёстка также использует границы целых подписей, чтобы не обрезать слова вроде «древесина» по подстроке «вес».
- Импорт одиночных и пакетных detail JSON сохраняет метаданные в зарезервированном `attributes_json._catalog_meta`, не требуя миграции SQLite.
- Поиск пищевых ингредиентов и сахара ограничен подтверждёнными food / pet_food; материалы non-food и неразмеченные legacy-составы не интерпретируются как ингредиенты.


### Added
- Реальная DOM-фикстура карточки Перекрёстка PLU 4406119 и regression tests для названия, бренда, цены, изображений, БЖУ, атрибутов, отсутствующего состава и исключения рекомендаций.
- Node.js regression test helper-функций userscript Перекрёстка; тест запускается в GitHub Actions.

### Fixed
- Парсер БЖУ Перекрёстка: заменены ASCII-ориентированные границы слова `\\b`, которые не распознавали русские подписи после чисел и сдвигали значения; добавлен тест на фактический порядок текста DOM.

### Changed
- Userscript Перекрёстка предпочитает `[data-qa="product-screen"]` как корень товара; рекомендации и карусели за пределами этого узла не попадают в `details_text` и поиск изображений.
- Атрибуты карточки извлекаются из повторяющихся `[data-qa="product-detail-attribute"]`; скрытая SEO meta description не используется как фактическое описание товара.

### Verified
- Сохранённая карточка Перекрёстка содержит название, бренд, цену 369.99 RUB, три image nodes, nutrition (52.7 kcal, proteins 1.2 g, fats 0.3 g, carbs 11.2 g) и 11 характеристик.
- В HTML-фикстуре отсутствуют состав и отдельное фактическое описание; SEO meta description повторяет маркетинговый заголовок и намеренно не считается описанием.

### Remaining
- CD-024 частично подтверждён: состав/описание не представлены в этой карточке; для полного закрытия нужны фикстуры страниц, где эти секции реально доступны/свёрнуты.
- CD-025 частично реализован для Перекрёстка; требуется DOM-покрытие Пятёрочки и интеграционная проверка формирования payload.

### Verified
- После релиза V16.1.0 проверено одиночное обновление одной карточки Пятёрочки (PLU 4275044, SAP 35XY) и одной карточки Перекрёстка (PLU 4406119, SAP XSEO): запись деталей и снимка истории созданы; массовые очереди и batch-state не затронуты.
- Локальная регрессия перед этой проверкой: 100 Python-тестов прошли; синтаксис четырёх userscript проверен Node.js; SHA-256 рабочей SQLite-базы до/после тестов совпал.

### Known limitations
- Проверка одной карточки Перекрёстка выявила, что `description` сейчас отправляется как `null`; `composition` не извлечён из проверенной страницы, а `details_text` требует более строгого отсечения блоков отзывов/рекомендаций. См. CD-024.
- Автотесты userscript пока проверяют синтаксис и статические маркеры, но не воспроизводят DOM карточек; см. CD-025.

## [V16.1.0] — 2026-11-26

### Added
- В массовой очереди показывается распределение карточек по полноте: 100%, 80%, 60%, 40%, 20% и 0%.
- Карточку товара можно открыть нажатием на её строку или название в массовой очереди.

### Changed
- Сводные показатели «Обработано», «Ожидают» и общий прогресс рассчитываются по фактическому наличию записи в `product_details`; статусы действий очереди остаются отдельными.

## [V16.0.0] — 2026-11-26

### Added
- Одиночное обновление сведений из карточки товара по одноразовому токену, привязанному к `chain + SAP + PLU`.
- Отдельный импорт одного снимка в `product_details`, историю деталей, журнал импортов и галерею; массовая очередь и batch-состояние не меняются.
- Userscript V16 для обеих сетей: одиночный режим и прежний пакетный режим с чтением только видимого DOM.

### Fixed
- Прогресс категорий рассчитывается по наличию записи `product_details`, а не по статусу задачи массовой очереди.
- Файлы одиночных снимков хранятся в подпапке `_single_refresh`, не попадающей в общий импорт JSON.

## [V15.1.0] — 2026-11-25

### Fixed
- Основной импорт отклоняет неверный SAP, смешанные сети и URL, принадлежащий другой сети.
- Userscript Перекрёстка адресует batch status/fail явно к `chain=perekrestok`; состояние пакетной обработки разделено по сетям.
- Существующее пакетное состояние V14 переносится в новую таблицу без потери текущей карточки.
- Миграция V9→V10 сохраняет составной внешний ключ `(chain, sap_code, plu)` и проверяет `PRAGMA foreign_key_check`.

### Changed
- Планировщик обозначен как реестр ручных DOM-выгрузок; он не запускает браузер или сбор автоматически.
- Добавлены тесты изоляции очередей, валидации SAP/доменов и внешних ключей.
- Добавлен GitHub Actions CI для Python-тестов и синтаксиса userscript.

### Added
- (записи добавляются в каждом коммите с кодом)

## [V15.0] — 2026-11-25

**Тема:** Catalog Desk становится многомагазинной системой: Пятёрочка + Перекрёсток в одной базе с историей, качеством данных и локальным API.

### Added
- Документация по образцу PriceScope: `README.md`, `GET_STARTED.md`, `TODO.md`,
  `docs/` (хаб, реестр `CD-XXX`, TODO_KI, TODO_SPRINTS, RULES, ARCHITECTURE,
  RELEASES, ADR, дизайн V15, пользовательское руководство и QA-чеклист).
- Git-репозиторий: `.gitignore`, `.gitattributes`, `.editorconfig` — код и документация
  версионируются, база/выгрузки/фотографии исключены.
- S15: `catalog_config.py` — реестр сетей `5ka`/`perekrestok` (домены, префиксы URL,
  хосты фото, SAP, `source`-маркеры, пути); `catalog_migrations.py` — миграция V9→V10
  с добавлением `chain`, расширением ключей и одноразовым бэкапом; 6 новых тестов
  (`test_catalog_config_v15.py`).

### Added
- S16: контракт Export v2 (`schema_version=2`, `chain`) с чтением v1; сеть определяется
  по явному полю, затем по домену URL, затем по маркеру `source`; `--chain` и
  `--input-dir` в импортёре; колонка «Сеть» во всех листах Excel и в CSV;
  2 новых теста (`test_import_v2_v15.py`).

### Changed
- Зафиксирован план V15: многомагазинная модель, конфиг магазинов, импорт
  Перекрёстка, качество данных (состав/БЖУ), аналитика и сравнение.
- Импорт Перекрёстка проверен на реальной выгрузке: 432 товара под `perekrestok/XSEO`,
  111 старых цен, 110 PLU пересекаются с Пятёрочкой без перезаписи.
- Пути выгрузок/фото, Referer и хосты фото в импортёре берутся из конфига сети;
  для неосновной сети создаются `catalog_<chain>_v10.xlsx/.csv/_report.json`.
- S17: сервер принимает `chain` во всех основных роутах; очередь, карточка,
  поиск, избранное, аналитика, дашборд и история цен фильтруются по сети;
  `_batch_pick_next()` выбирает товары по префиксу URL сети; `batch_record()` и
  `import_pending_details()` принимают SAP обеих сетей и пишут `chain`;
  загрузка JSON и дозагрузка фото работают по папкам сетей; 2 новых теста
  (`test_server_multi_store_v15.py`).

### Changed
- `EXPECTED_SAP` заменён на проверку «SAP разрешён для сети»; состояние пакета
  получило поле `current_chain`.
- Подмена `BASE_DIR` в тестах теперь уважается всеми путями сетей.
- S18: переключатель сети в шапке (`/api/stores`), `chain` во всех запросах UI
  (GET-параметр и POST-тело), динамические подписи/логотип, сравнение одного PLU
  между сетями (`/api/compare`); интерфейс обновлён до V15.0 без копирования `ui_v14`.
  Тест реестра и сравнения добавлен, 75 тестов зелёные.
- S19: bookmarklet'ы `pr_export_*` и `pr_batch_enrichment_v15.user.js` для
  `perekrestok.ru`: `chain='perekrestok'`, новые `source`-маркеры, SAP из
  `localStorage` с fallback `XSEO`, guard `pr-v15-*`, ссылки в интерфейсе;
  3 теста на маркеры/домены и синтаксис JS, 78 тестов зелёные.
- S20: серверное восстановление состава и описания из `details_text`, индикатор
  полноты (8 полей + источник сведений), проверка противоречий массы/объёма,
  кнопка «Повторно загрузить карточку»; одноразовая миграция `quality_repair_v15`;
  4 теста на карточке 24139, 82 теста зелёные.
- S21: `/api/search` (условия «без сахара», «белки больше N», «жиры меньше N»,
  «срок хранения больше N», «содержит …», бренд, цена), `/api/ingredients`
  с эвристиками и оговоркой про анализ текста, `/api/compare-table` с ценой за кг;
  новый раздел «Поиск по составу» в интерфейсе; 83 теста зелёные.
- S22: журнал ошибок `operation_errors`, расписание `daily_runs`, бэкап по кнопке,
  версионированный локальный API `/api/v1/*` с обязательной сетью, панель
  автоматизации в «Сборе и импортах»; 84 теста зелёные.
- `catalog_ui_server_v14.py` и `import_5ka_catalog_v9.py` применяют миграцию V10
  при старте/импорте; `ON CONFLICT` переведены на ключи с `chain`.
- `EXPECTED_SAP` берётся из конфига сети по умолчанию вместо литерала `35XY`.

## [14.0] — 2026-11-24

**Тема:** пакетное обогащение карточек через userscript и контроль качества БЖУ/галерей.

### Added
- `5ka_batch_enrichment_v14.user.js`: последовательное открытие карточек, лимит
  1–200, пауза 12–60 сек, останов при CAPTCHA, продолжение пакета.
- Восстановление БЖУ из `details_text` при обоих порядках («3.5 Белки» и «Белки 3.5»),
  игнорирование знаменателя «на 100 г/мл».
- Очистка галерей от фотографий рекомендательных блоков, отбор по `alt` и позиции.
- Одноразовый бэкап базы перед миграцией: `pyaterochka_catalog_v9.pre_v14_backup.sqlite3`.
- Возврат неполных старых карточек в очередь обогащения.
- Интерфейс: панель пакетного режима, прогресс, кнопки «Начать/Пауза/Продолжить».

### Fixed
- Сдвинутые значения БЖУ в старых снимках исправляются при старте сервера.
- Старые detail-ссылки на рекомендательные фотографии удаляются один раз.

### Known limitations
- Только одна сеть: `SAP 35XY`, домен `5ka.ru`, маркеры `source` с префиксом `5ka`.
- Detail-карточки с другим SAP отклоняются импортом.
- Состав и описание могут отсутствовать, даже если видны на странице (CD-003, CD-005).
- новая сеть требует изменений кода, а не только конфигурации.

## [9.0] — 2026-11-24

**Тема:** накопительная SQLite-база и история цен.

### Added
- `import_5ka_catalog_v9.py`: дедупликация выгрузок по SHA-256, разделение
  `captured_at` и `imported_at`, события первого появления и изменений,
  Excel (9 листов) и CSV.
- Таблицы `products`, `price_history`, `product_categories`, `exports`.

## [7.0] — 2026-11-24

**Тема:** первые DOM-only bookmarklet'ы и экспорт в Excel.

### Added
- Экспорт категорий, текущей страницы и карточки товара из видимого DOM.
- `import_5ka_exports_v7.py`, `pyaterochka_prices_v7.xlsx/.csv`.


[Unreleased]: https://github.com/iilmchat/catalog-desk/compare/v17.0.0...HEAD
[17.0.0]: https://github.com/iilmchat/catalog-desk/releases/tag/v17.0.0
[V16.1.0]: https://github.com/iilmchat/catalog-desk/compare/v15.0...v16.1.0
[V15.0]: https://github.com/iilmchat/catalog-desk/releases/tag/v15.0
[V14.0]: https://github.com/iilmchat/catalog-desk/releases/tag/v14.0
[V9]: https://github.com/iilmchat/catalog-desk/releases/tag/v9
[V7]: https://github.com/iilmchat/catalog-desk/releases/tag/v7
