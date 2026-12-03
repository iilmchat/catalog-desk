# Чек-лист ручной приёмки Catalog Desk V17 / S24

Запуск: `start_ui_v14.bat`, браузер `http://127.0.0.1:8767`.
Автотесты: `python -m unittest discover -p "test_*.py"`.

---

## 1. Smoke (обязательный перед коммитом)

- [ ] `/api/health` → `ok=true`, `db=pyaterochka_catalog_v9.sqlite3`, `version=16.1.0-dev`.
- [ ] Бэкап `*.pre_v14_backup.sqlite3` создан при первом запуске.
- [ ] «Обзор» показывает ненулевые счётчики товаров, цен, фото.
- [ ] «Каталог»: поиск по названию и PLU, сортировка, пагинация.
- [ ] «Аналитика»: SVG-график строится, топы не пусты.
- [ ] Карточка товара: цена, фото, БЖУ, снимки, история цен.
- [ ] Экспорт Excel/CSV скачивается и открывается.

## 2. Импорт выгрузки

- [ ] Загрузить новый JSON категории → появится запись в «Экспорты».
- [ ] Повтор той же записи → `new=0`, дублей нет.
- [ ] Две выгрузки одной категории в разные даты → 2 наблюдения цены.
- [ ] Изменение цены → запись в «Изменения» с верными старой/новой ценой.
- [ ] Импорт Пятёрочки с SAP `XSEO` отклоняется до записи в БД.
- [ ] Импорт Перекрёстка с SAP `35XY` отклоняется до записи в БД.
- [ ] URL категории/товара другой сети отклоняется.
- [ ] Файл со смешанными `chain` внутри списка товаров отклоняется.

## 3. Пакетное обогащение

- [ ] userscript Пятёрочки и userscript Перекрёстка установлены отдельно и действуют только на своих доменах.
- [ ] Вызов status/fail из userscript Перекрёстка всегда содержит `chain=perekrestok`.
- [ ] Пакет из 2 товаров: оба импортированы, `processed_count=2`.
- [ ] Пауза/возобновление сохраняет текущий PLU.
- [ ] Достижение лимита → «Продолжить» начинает новый пакет.
- [ ] подмена PLU в-userscript → запись отклонена.
- [ ] CAPTCHA → `paused_reason` заполнен, запись не отправляется.

## 4. Одиночное обновление V16

- [ ] Открыть карточку товара в Catalog Desk и нажать «Обновить сведения».
- [ ] Проверить, что userscript получает одноразовый token и сверяет сеть, SAP, PLU и точный URL.
- [ ] Убедиться, что создаются/обновляются `product_details` и снимок `product_detail_history`.
- [ ] Проверить, что `enrichment_tasks`, `enrichment_task_events` и `enrichment_batch_states` не меняются.
- [ ] Повторно использовать тот же token → запрос отклоняется.
- [ ] Подменить URL/PLU/chain → запрос отклоняется; CAPTCHA → запись не отправляется.
- [ ] Прогнать отдельно для Пятёрочки и Перекрёстка.

## 5. Качество данных

- [ ] Карточка с составом: `composition` заполнен, галерея без фото рекомендаций.
- [ ] Для карточки Перекрёстка проверить, что отзывы/рекомендации не попали в `details_text`, а отсутствующие на странице состав/описание не подменяются выдуманными значениями.
- [ ] Карточка 24139 из тестовой выгрузки Перекрёстка (после V15):
  состав восстановлен, БЖУ = 284.0 / 14.5 / 23.0 / 4.1.
- [ ] Неполная карточка видна в «Очереди обновления».
- [ ] «Старая цена 399 99 ₽ Цена 299 99 ₽» → скидка -25% распознана.

## 6. Перекрёсток (после S15–S19)

- [ ] Выбор сети «Перекрёсток» меняет KPI и таблицу.
- [ ] Каталожный JSON с `chain=perekrestok`, `sap=XSEO`: 432 товара, цены распознаны.
- [ ] PLU 24139 из обеих сетей не перезаписывают друг друга.
- [ ] Detail-экспорт с SAP из localStorage импортируется в ту же карточку.
- [ ] userscript работает на `www.perekrestok.ru`, CAPTCHA останавливает пакет.
- [ ] «Повторно загрузить карточку» открывает домен выбранной сети.

## 7. Регрессия перед релизом

- [ ] V14-база открывается без миграционных ошибок и создаёт резервную копию.
- [ ] После миграции `PRAGMA foreign_key_check` возвращает пустой результат.
- [ ] У таблицы `product_categories` FK ссылается на составной ключ `products(chain, sap_code, plu)`.
- [ ] Можно одновременно включить независимые пакетные состояния двух сетей.
- [ ] Старые снимки `product_detail_history` не потеряны.
- [ ] Фото из `photos5ka/` отображаются в карточке.
- [ ] 110 совпадающих PLU в двух сетях различаются по «Сети».

## 8. S24 multi-retailer read-only workspace (schema v2, семь источников)

Автоматические проверки read model: `python -m unittest tests.test_s24_read_model -v`.
Полный набор: `python -m unittest discover -s tests -p "test_*.py" -v`.

- [ ] Открыть «S24 · Каталоги»; legacy переключатель SAP остаётся только с Пятёрочкой и Перекрёстком.
- [ ] Сводка показывает семь сетей: Auchan, Globus, Dixy, Chizhik, Perekrestok, Pyaterochka и Magnit.
- [ ] Количество confirmed products отдельно от observations; pending и invalid не считаются подтверждёнными товарами.
- [ ] Каталог подтверждённых товаров: варианты сети берутся из S24 summary; фильтры бренда/категории — из актуальных фасетов выбранной сети.
- [ ] Быстрый поиск по названию/бренду/внешнему ID, точный фильтр бренда и фильтр категории дают ожидаемые результаты.
- [ ] Сортировки recent/name/brand/id/observations, размер страницы 25/50/100, переходы назад/вперёд и сброс фильтров работают без потери выбранных товаров.
- [ ] Карточка товара показывает retailer-scoped ID, последнюю запись и историю observations.
- [ ] Ручное сравнение 2–6 выбранных товаров сохраняет порядок выбора и явно оставляет cross-retailer identity unconfirmed.
- [ ] Observation browser: фильтры по сети, identity status и candidate status меняют выдачу; пагинация не дублирует/не пропускает строки.
- [ ] Дикси: pending observations видны отдельно; URL candidates показаны как unverified/collision и не продвигаются автоматически.
- [ ] Детали observation показывают исходный raw JSON, source hash, поля цены, категорий, assets и кандидатов.
- [ ] `price_min` / `price_max` и другие price fields остаются раздельными; нет автоматически добавленной валюты/символа ₽ или смысловой метки regular/promo.
- [ ] `category_slug` не превращается в category path/name.
- [ ] Asset URL с `image_candidate` отображается как непроверенная ссылка; нет автоматической загрузки или встраивания фото.
- [ ] GET `/api/s24/summary`, `/api/s24/catalog`, `/api/s24/catalog/{id}`, `/api/s24/compare`, `/api/s24/products`, `/api/s24/observations/{id}`, `/api/s24/imports` отвечают без ошибок.
- [ ] Отсутствующая S24-схема даёт понятный ответ `available=false`; UI не пытается создать/мигрировать таблицы.
- [ ] POST на `/api/s24/*` не имеет маршрута записи; импорт из S24 UI невозможен.
- [ ] Подключение read model использует SQLite URI `mode=ro` и `PRAGMA query_only=ON`; попытка SQL DELETE через read connection завершается ошибкой.
- [ ] SHA-256 основного файла SQLite до/после серии GET-запросов совпадает; `PRAGMA quick_check` и `foreign_key_check` — без ошибок.

## 9. S24 локальная acceptance (reference result 2026-12-02)

- [x] Пользователь подтвердил визуальное открытие S24 workspace, каталога, карточки и сравнения.
- [x] Acceptance report: [S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md](../development/s24/S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md).
- [x] Локальный тестовый прогон: 12 `tests.test_s24_read_model` тестов, `node --check ui_v14/app.js`, основные S24 GET routes и static assets HTTP 200.
- [ ] Для будущих приёмок зафиксировать hash SQLite/WAL до/после GET smoke отдельно; отсутствие записи в текущем сценарии не подменяет этот fingerprint check.

## 10. S24.8 expanded confirmed-product detail

- [ ] Открыть карточку товара из каталога каждой тестируемой сети; заголовок, сеть и external ID соответствуют выбранной записи.
- [ ] Обзор показывает бренд, UOM, исходные category slug/ID, тип/поле external ID, первое/последнее появление и количество наблюдений; отсутствующие данные обозначены, не выводятся из названия.
- [ ] Последнее наблюдение раскрыто по умолчанию; более ранние наблюдения можно раскрывать независимо.
- [ ] Для каждого наблюдения видны identity/external-ID поля, исходная и UTC дата снимка, scrape status, created timestamp.
- [ ] Provenance импорта показывает import ID/status, source filename, source SHA-256, imported timestamp, source record count и zero-based source record index.
- [ ] Price observations показывают field name, исходное значение, value state, parse status, parsed decimal, quality, semantic role, currency code/status. Никакие цены не объединяются, не помечаются regular/promo и не снабжаются придуманной валютой.
- [ ] Category observations показывают source field, path position и исходную метку; category slug/ID не превращается в breadcrumb.
- [ ] Assets показывают source field, URL, классификацию, метод и verification status. Интерфейс не загружает URL и не встраивает непроверенные изображения.
- [ ] Identity candidates отображаются с value/source/status; UI не продвигает и не подтверждает кандидатов.
- [ ] Таблица source JSON показывает поля/типы/значения; полный raw JSON доступен отдельным раскрываемым блоком.
- [ ] HTML-значения из источника отображаются как текст, не исполняются как разметка/скрипт.
- [ ] API detail остаётся GET-only и использует read-only SQLite connection; hash БД до/после серии detail GET совпадает.

## 11. S24.9 Dixy detail enrichment (schema v3)

- [x] Сначала выполнить source preflight по pinned SHA-256/count; источник не меняется во время проверки.
- [x] Запустить `tools/s24_dixy_detail_pilot.py` на рабочей SQLite как read-only source и отдельной новой disposable output directory.
- [x] Подтвердить в отчёте: 8 427 detail observations; 8 427 точных существующих Dixy product ID; 1 345 `enriched`; 7 082 `identity_only`; ноль unmatched/duplicate IDs.
- [x] Подтвердить, что schema v2 → v3 выполнена только в disposable DB, исходные catalogue/import/price/category/asset counts не изменились, legacy fingerprint совпал.
- [x] Повторный detail import того же SHA-256 возвращает no-op и не добавляет detail observations.
- [x] `foreign_key_check` возвращает 0 нарушений, `quick_check=ok`; SHA-256 source DB/WAL и source JSON до/после не изменился.
- [x] В detail history показываются отдельные источник, scrape timestamp, source hash, import status/time, row index и полный raw JSON.
- [x] Для `identity_only` записи UI прямо сообщает об отсутствии дополнительных полей; она не считается enriched.
- [x] Detail `name` не заменяет catalogue title; HTML entity strings показываются как исходный текст. Raw JSON сохраняет null, пропуски, типы и исходные строки.
- [x] Detail `price` и `price_currency` остаются отдельными исходными полями; валюта показывается только как объявленное источником значение, semantic role не придумывается.
- [x] Нет записи detail-полей в catalogue observation/price/category tables, нет создания catalogue products и нет сетевых запросов к Dixy.

**Важно:** production SQLite schema migration и detail import не входят в эту приёмку. Для них нужен отдельный reviewed backup/preflight и явное разрешение.

**Результаты и примеры:** [S24_9_DIXY_DETAIL_ENRICHMENT_ACCEPTANCE_20261203.md](../development/s24/S24_9_DIXY_DETAIL_ENRICHMENT_ACCEPTANCE_20261203.md). Production SQLite schema migration/import не выполнялись.

## 13. Дефект найден

Записать `CD-XXX` в [KNOWN_ISSUES.md](../KNOWN_ISSUES.md), статус `Open`,
ссылка на шаг в [TODO_SPRINTS.md](../TODO_SPRINTS.md), приложить файл/шаг воспроизведения.

## 12. S24.10 Magnit store context

- [x] Confirm the reviewed import is exactly `magnit_products.json`, SHA-256 `a205c339ced35cbe868873239f4c49e8e4cde7818f6479a7e8da1c46c0b0b498`, 21,126 source and committed rows.
- [x] For raw string `store_code="992301"`, UI shows «Краснодар 2 Дзержинского», address `Краснодарский край, Краснодар г, им. Дзержинского ул, дом № 42`, and РЦ `237000`.
- [x] UI labels the snapshot as a single-store snapshot and does not imply nationwide Magnit coverage.
- [x] Non-Magnit retailers, unrecognized source SHA, wrong store code, non-string code and incomplete import do not receive this resolved reference context.
- [x] Summary, import journal and per-observation detail show consistent store metadata and reference links.
- [x] `raw_record_json`, product identities, source price/category/asset observations and source SQLite remain unchanged; API is read-only.
- [x] No schema migration, store API network lookup or image download occurs at runtime.


**Acceptance evidence (2026-12-03):** 38 focused Windows tests passed (3 store-context + 19 read-model + 16 Magnit pilot); JS syntax and `git diff --check` passed. The isolated API server used only a disposable SQLite backup. Browser Source Trace for observation #180884 displayed the verified store context and single-store warning. Production SQLite/WAL/SHM and source JSON were not modified. CI run #276 passed for implementation head `18123a7`.
