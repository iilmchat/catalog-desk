# TODO_SPRINTS — исторические этапы V15–V17 и текущие S23/S24

**Дата актуализации:** 2026-12-03
**Master-план:** [TODO.md](../TODO.md)
**Проблемы:** [KNOWN_ISSUES.md](KNOWN_ISSUES.md)
**Статус:** S15–S22 — исторические этапы; S23 foundation объединён в main, CD-024/CD-025 остаются follow-up по реальным DOM edge cases. S24.5–S24.10 завершены по реализации и локальной приёмке; PR #21 merged 2026-12-03 (`235ceba`), post-merge CI #279 passed. Расширение источников остаётся отдельным backlog.

Каждый шаг: тесты зелёные, `CHANGELOG.md` обновлён, отдельный коммит.
Отчёты исторических этапов S15–S22 находятся в `development/reports/v15/`; отчёты S23 — `development/reports/s23/`; S24 acceptance — `development/s24/`.

---

| Шаг | Задачи | CD | Результат |
| :--- | :--- | :--- | :--- |
| **S15** | `catalog_config.py`; `chain` во всех таблицах; миграция v9→v10 с backfill; устранение хардкодов SAP/домена | CD-001, CD-002, CD-009, CD-012, CD-013 | □ модульные тесты + база v10 без потери данных |
| **S16** | JSON-контракт v2 + чтение v1; импортёр с `--chain`; «Сеть» в Excel/CSV; параметризация путей | CD-002, CD-010, CD-013, CD-015 | ✅ импорт 432 товаров Перекрёстка |
| **S17** | Роуты с `chain`; batch-выборка по домену; приём SAP обеих сетей; batch state на сеть | CD-002, CD-006, CD-011, CD-012, CD-013 | ✅ обогащение работает для двух сетей (state на сеть — S22) |
| **S18** | Переключатель сети в UI; все API-запросы с `chain`; сравнение двух сетей | CD-001 | ✅ KPI и таблицы меняются по сети |
| **S19** | Bookmarklet'ы и userscript для `perekrestok.ru`; SAP из localStorage; guard по сети; JS-тесты | CD-007, CD-008, CD-010, CD-012, CD-014 | ✅ manual export + batch для Перекрёстка |
| **S20** | Fallback состава/описания; починка БЖУ; индикатор полноты; проверка противоречий; источники | CD-003, CD-004, CD-005 | ✅ карточка 24139 с составом и верным БЖУ |
| **S21** | Графики и статистика цен; поиск по составу/БЖУ; сравнение товаров; ингредиенты; история карточки | — | ✅ поиск/сравнение/ингредиенты по сетям |
| **S22** | Очереди, ежедневный сбор, бэкапы, отчёты, локальный HTTP API | CD-016 | ✅ журнал/расписание/бэкап/API v1 |

---

## Статус

| Шаг | Состояние |
| :--- | :--- |
| S15 | ◐ Частично: конфиг и миграция V10 готовы, 70 тестов зелёные; вынос остальных хардкодов — следующий коммит |
| S16 | ✅ Завершён: Export v2 + чтение v1, `--chain`, колонка «Сеть», 72 теста зелёные |
| S17 | ✅ Завершён: сервер multi-store, batch по домену, 74 теста зелёные |
| S18 | ✅ Завершён: селектор сети, `/api/stores`, `/api/compare`, 75 тестов зелёные |
| S19 | ✅ Завершён: pr-* сборщики, SAP из localStorage, 78 тестов зелёные |
| S20 | ✅ Завершён: quality repair, индикатор полноты, противоречия, 82 теста зелёные |
| S21 | ✅ Завершён: search/ingredients/compare-table, 83 теста зелёные |
| S22 | ✅ Завершён: ошибки, расписание, бэкап, API v1, 84 теста зелёные |

Отчёты выполненных шагов — в `development/reports/v15/`.


---

## S23 — надёжность сбора и качество данных

**Статус:** Foundation merged · **Обновлено:** 2026-12-02 · **Релизная база:** V17.0.0  
**Связанные проблемы:** CD-024, CD-025

| Задача | Критерий приёмки |
| :--- | :--- |
| DOM-фикстуры Пятёрочки и Перекрёстка | Парсеры проходят тесты на реальных обезличенных HTML-фрагментах без сети |
| Разделение секций карточки | Отзывы, рекомендации и навигация не попадают в текст товара |
| Извлечение полей | Для состава/описания тестируются видимое, свёрнутое и отсутствующее состояния; отсутствующие данные не выдумываются |
| DOM-backed regression в CI | LinkeDOM + Chromium; изменение селекторов/парсеров выявляется до merge |
| Live single-refresh smoke | По одной реальной карточке каждой сети; подтверждение обновления без изменения batch state |
| Качество и происхождение полей | Для каждого поля доступны source, captured_at и состояние извлечения |
| Безопасные повторы | Retry имеет лимит, задержку, причину и не запускается бесконечно |

### Последовательность
1. [x] Поднять LinkeDOM DOM runtime на captured HTML fixtures обеих сетей и проверить сборку payload без сети (PR #9).
2. [x] Добавить Chromium smoke tests на captured HTML: реальный layout, innerText, computed visibility и пользовательское раскрытие секций (PR #10; CI #140).
3. [x] Выполнить live single-refresh smoke на одной реальной карточке каждой сети: Пятёрочка PLU 4275044 и Перекрёсток PLU 4414429; оба обновления подтверждены, batch state не затронут.
4. [x] Добавить field-level provenance и hardening loopback API (PR #11; 142 Python tests в CI).
5. [ ] CD-024: получить и проверить реальные страницы Перекрёстка с видимым/свёрнутым описанием и составом.
6. [ ] CD-025: расширять DOM regression на подтверждённых captured/live edge cases; LinkeDOM (PR #9) и Chromium (PR #10) уже реализованы.
7. [ ] Отдельно спроектировать retry queue, correlation IDs и метрики — не считать их частью завершённых PR #9–#11.

**Ограничение:** S23 не предполагает обход CAPTCHA, скрытых API магазинов или автоматического фонового браузера.

---

## S24.5/S24.6 — multi-retailer storage и read-only workspace

**Статус:** Реализовано для семи источников; локальная приёмка завершена 2026-12-02. Merge history: PR #12–#16.

| Область | Результат |
| :--- | :--- |
| Storage / import | Schema v2; шесть pinned source snapshots + отдельный guarded Magnit import |
| Источники | Auchan, Globus, Dixy, Chizhik, Perekrestok, Pyaterochka, Magnit |
| Confirmed-product catalog | Поиск, retailer/category filters, sorting, pagination |
| Product detail | Карточка и история source observations |
| Manual compare | 2–6 выбранных товаров; межсетевое identity остаётся unconfirmed |
| QA | 12 S24 read-model tests, Node syntax, API smoke, static assets, manual browser acceptance |

**Локальная acceptance snapshot:** 7 imports; 174,000 confirmed products; 180,884 observations; 809,935 price observations; 324,760 category observations; 180,884 asset observations; 6,593 identity candidates; 0 verified assets.

Открытые продолжения S24.6: store context Магнита, Dixy detail enrichment, Verny, Tvoydom и отдельный review 7,134-row Pyaterochka snapshot. См. [TODO.md](../TODO.md) и [S24 acceptance report](development/s24/S24_6_CATALOG_WORKSPACE_ACCEPTANCE_20261202.md).

**Ограничение:** S23 не предполагает обход CAPTCHA, скрытых API магазинов или автоматического фонового браузера.


## S24.7 — рабочий каталог семи сетей

**Статус:** завершено, PR #18 объединён в `main` (merge `aa71d82`); локальная приёмка завершена 2026-12-02.

- [x] Динамические селекторы сетей из S24 summary.
- [x] Фасеты категорий и брендов из последних подтверждённых наблюдений.
- [x] Фильтр по точному бренду, быстрый поиск и сортировка по числу наблюдений.
- [x] Размер страницы 25/50/100 и сброс фильтров.
- [x] Тесты, CI и локальная браузерная приёмка; данные рабочей SQLite не изменялись.

## S24.8 — расширенная карточка подтверждённого товара

**Статус:** завершено, PR #19 merged в `main` (`5db53b1`); локальная браузерная приёмка 2026-12-03 пройдена на Auchan, Dixy и Magnit. 15 read-model tests и JS syntax прошли; DB/WAL fingerprints до/после совпали.

- [x] Обзор сохранённой идентичности и последнего снимка источника.
- [x] Provenance источника и импорта для каждого наблюдения.
- [x] Полная детализация исходных price/category/asset/candidate observations.
- [x] Просмотр полей и полного raw JSON с безопасным escaping.
- [x] Тесты, CI и локальная приёмка на товарах трёх сетей.

## S24.9 — Dixy detail enrichment stream

**Статус:** реализация и локальная приёмка завершены 2026-12-03; PR #20 объединён в `main` (`96b287d`). Отчёт: [S24_9_DIXY_DETAIL_ENRICHMENT_ACCEPTANCE_20261203.md](development/s24/S24_9_DIXY_DETAIL_ENRICHMENT_ACCEPTANCE_20261203.md). Полная спецификация: [S24_9_DIXY_DETAIL_ENRICHMENT.md](development/s24/S24_9_DIXY_DETAIL_ENRICHMENT.md).

| Показатель | Результат |
| :--- | ---: |
| Detail source rows | 8,427 |
| Exact matches to existing Dixy confirmed products | 8,427 |
| Duplicate/unmatched IDs | 0 |
| Enriched detail records | 1,345 |
| Identity/URL/timestamp-only records | 7,082 |
| Focused local Python tests | 33 passed |
| Local disposable pilot | PASS |
| Browser acceptance | PASS (Colgate, Fairy, identity-only Hinkali) |

- [x] Закрепить source hash, count, field types/states и exact join profile.
- [x] Additive S24 schema v2 → v3 для отдельного detail import journal и immutable detail observations.
- [x] Disposable-DB pilot: migration only on copy, first import + repeat no-op, FK=0, `quick_check=ok`, legacy fingerprint unchanged, source DB/WAL and source JSON unchanged.
- [x] Read-only API/UI detail history с provenance и raw JSON; без перезаписи catalogue observations.
- [x] Локальная приёмка API и браузера на enriched и identity-only товарах; production migration/import не выполнялись.

## S24.10 — Magnit store context

**Статус:** реализация и локальная acceptance завершены 2026-12-03; PR #21 merged в `main` (`235ceba`). Implementation CI #276 и post-merge CI #279 passed. Спецификация: [S24_10_MAGNIT_STORE_CONTEXT.md](development/s24/S24_10_MAGNIT_STORE_CONTEXT.md).

- [x] Read-only audit: все 21 126 записей содержат только `store_code="992301"` как store field; иных store/location keys нет.
- [x] Сверить внешний справочник ТТ `992301`: «Краснодар 2 Дзержинского», адрес ул. им. Дзержинского, 42, код РЦ `237000`.
- [x] Read-only metadata resolver, привязанный к exact source SHA/count/store-code; unknown values остаются unmapped.
- [x] Контекст отображается в S24 summary, import journal, Magnit observation detail и confirmed-product observation history.
- [x] 38 focused Windows Python tests; `node --check ui_v14/app.js`; `git diff --check`; CI run #276 passed.
- [x] Isolated API на disposable DB copy: health, summary, imports, observation detail, product detail и static assets проверены; HTTP 200.
- [x] Browser acceptance: Source Trace для observation #180884 показал магазин, адрес, РЦ, точный snapshot SHA/count, ссылки и single-store warning.
- [x] Production SQLite schema/data не менялись; временная копия проверена (`quick_check=ok`, FK violations=0).
