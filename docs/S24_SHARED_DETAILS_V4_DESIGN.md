# S24 v4 — проект общей модели деталей товаров

**Статус:** реализация S24 v4 интегрирована в код; Production SQLite не мигрирована
**Дата:** 2026-12-04
**Исходная схема:** S24 v3
**Область:** поток подробных карточек товаров для `dixy`, `5ka` и последующего подключения остальных поддерживаемых ритейлеров

---

## 1. Резюме решения

S24 v3 уже поддерживает семь значений `retailer_key` в `retailer_catalog_products`:

- `auchan`
- `globus`
- `dixy`
- `chizhik`
- `perekrestok`
- `5ka`
- `magnit`

Однако две таблицы потока подробных карточек ограничены `CHECK (retailer_key IN ('dixy'))`:

- `retailer_product_detail_imports`
- `retailer_product_detail_observations`

Принятое решение S24 v4:

1. Сохранить имена существующих таблиц деталей и расширить их допустимые `retailer_key` до семи поддерживаемых ритейлеров.
2. Сохранить существующие строки Dixy в этих же таблицах, включая первичные ключи и связи.
3. Ввести отдельные дочерние таблицы для нормализованных наблюдений цен и свидетельств условий покупки.
4. Оставить исходное подробное наблюдение неизменяемым и хранить полный исходный JSON.
5. Использовать общую транзакционную механику импорта и отдельные валидаторы/адаптеры каждого формата источника.
6. Не менять базовые ценовые наблюдения S24: цена из страницы товара не должна автоматически перезаписывать `price_min` / `price_max` базового каталога.

Историческое описание архитектуры; фактическое состояние реализации, проверки и границ применения приведено в разделе «Implementation status» в конце документа.

## 2. Фактическая исходная точка v3

### 2.1. `retailer_catalog_products`

Таблица уже допускает все семь перечисленных ритейлеров и содержит:

- `catalog_product_id` — внутренний идентификатор;
- `retailer_key`;
- `external_product_id`;
- `first_external_id_type`;
- `first_seen_at_utc` и `last_seen_at_utc`.

Есть уникальные ограничения на `(retailer_key, external_product_id)` и `(catalog_product_id, retailer_key)`. Подробные наблюдения должны ссылаться на подтверждённую запись каталога и не создавать товары самостоятельно.

### 2.2. `retailer_product_detail_imports`

Существующая таблица хранит метаданные снимка: ритейлер, имя файла, SHA-256, сведения о файле, время импорта, число исходных/зафиксированных/обогащённых/identity-only записей и статус. Имеются уникальные ограничения на `(retailer_key, source_sha256)` и `(detail_import_id, retailer_key)`.

Существующее ограничение `retailer_key` разрешает только `dixy`.

### 2.3. `retailer_product_detail_observations`

Таблица хранит источник, внешний ID, URL, исходную и UTC-дату сбора, состояние записи, исходный JSON и время создания. Имеются:

- `UNIQUE(detail_import_id, source_record_index)`;
- составной FK `(detail_import_id, retailer_key)` на таблицу импортов;
- составной FK `(catalog_product_id, retailer_key)` на каталог товаров;
- индекс по `(catalog_product_id, scraped_at_utc)`;
- индекс по `(detail_import_id, detail_record_state)`;
- триггер, запрещающий `UPDATE` наблюдений.

Здесь также действует ограничение `retailer_key='dixy'`.

### 2.4. Механизм миграции

В `s24/schema_v1.py` текущая версия схемы — 3. `apply_schema()` проводит цепочку v1 → v2 → v3, v2 → v3 либо проверяет v3. Миграция v2 → v3 выполняется внутри `BEGIN IMMEDIATE`, сверяет маркер версии, проверяет схему, `foreign_key_check` и `quick_check`.

Новая миграция должна продолжить этот механизм, а не обходить его.

## 3. Разделение исходных и нормализованных данных

### 3.1. Неизменяемое подробное наблюдение

`retailer_product_detail_observations.raw_record_json` продолжает содержать полный исходный объект конкретного формата:

- для Dixy — исходную запись текущего Dixy detail snapshot;
- для Pyaterochka — полный envelope `catalog-desk.pyaterochka-product-details`, schema version 1.

Нельзя заменять исходную запись нормализованным DTO. Валидация и нормализация создают отдельное представление для записи дочерних сущностей.

### 3.2. Общие поля наблюдения

Универсальный слой должен оперировать общими атрибутами:

- `retailer_key`;
- строковый `external_product_id` без неявного приведения типов;
- подтверждённый `catalog_product_id`;
- исходный URL товара;
- исходная строка даты сбора и её UTC-представление;
- полный исходный JSON;
- идентификатор импорта и индекс записи в снимке.

Различия источников должны оставаться в адаптерах/валидаторах, а не в разрастающихся условиях общего SQL-импортёра.

### 3.3. Контракт Pyaterochka v1

Существующий файл `s24/pyaterochka_details_v1.py` остаётся файловым валидатором/нормализатором. Он не должен самостоятельно открывать SQLite или выполнять миграции.

Наблюдаемые после нормализации поля включают:

- `external_product_id`;
- `source_catalog_file` и хэш исходной записи каталога;
- `source_catalog_scraped_at_raw` / `_utc`;
- `details_scraped_at_raw` / `_utc`;
- `source_url`, `page_text_quality`, число несвязанных изображений;
- `product` (название, бренд, URL, изображения, состав, nutrition, атрибуты, рейтинг, текст);
- `price_observations`;
- `condition_evidence`.

Проверенная фикстура содержит четыре товара. Результат валидатора сообщает `source_record_count=4`, `unique_product_count=4`, а также агрегаты по ценовым ролям и fallback.

## 4. Предлагаемые дочерние сущности

Окончательные имена столбцов и CHECK-списки должны быть подтверждены в реализации и тестах. Ниже — логическая модель, не готовый DDL.

### 4.1. `retailer_product_detail_price_observations`

Одна строка — одно отдельное ценовое свидетельство в рамках подробного наблюдения товара.

Предлагаемые поля:

| Поле | Назначение |
|---|---|
| `price_observation_id` | Первичный ключ |
| `detail_observation_id` | FK на родительское подробное наблюдение |
| `price_index` | Индекс цены в исходном нормализованном массиве |
| `value_decimal_text` | Денежное значение как каноническая десятичная строка, не REAL |
| `currency` | Код валюты, например `RUB` |
| `price_role` | `old`, `current`, `promotional`, `unknown` |
| `source_label` | Исходная подпись рядом с ценой |
| `source_context` | Исходный текстовый контекст цены |
| `evidence_type` | Например, основная DOM-цена или структурированный fallback |
| `visual_visibility_confirmed` | Отдельный boolean, не выводить из наличия DOM-узла |
| `parts_match` | Подтверждение согласованности частей цены, если применимо |
| `fallback_scope` / `fallback_basis` / `fallback_confidence` | Сведения о fallback, когда применимы |

Ограничения:

- `UNIQUE(detail_observation_id, price_index)`;
- FK на подробное наблюдение с `ON DELETE RESTRICT`;
- `value_decimal_text` не хранить в SQLite `REAL`;
- роли ограничить явным перечнем;
- сохранять все цены одного товара, не сводить их к одному «текущему» значению;
- не переносить цену в `retailer_product_price_observations` базового каталога автоматически.

`condition` в нормализованном представлении v1.1 не является достаточным основанием для привязки, если связь условия с конкретным DOM-элементом не доказана.

### 4.2. `retailer_product_detail_condition_evidence`

Одна строка — отдельное свидетельство условия, найденное на странице товара. По умолчанию оно не связано с конкретной ценой.

Предлагаемые поля:

| Поле | Назначение |
|---|---|
| `condition_evidence_id` | Первичный ключ |
| `detail_observation_id` | FK на подробное наблюдение |
| `condition_index` | Позиция свидетельства в массиве источника |
| `price_observation_id` | Nullable FK на цену; заполнен только при явной связи в источнике |
| `association_status` | `unlinked` / `explicitly_linked` |
| `condition_text_raw` | Текст свидетельства без смысловой потери |
| `condition_kind` | Классификация, только если подтверждается форматом источника |
| `minimum_quantity` | Nullable число, только если безопасно и однозначно извлечено |
| `source_locator` | DOM/текстовый локатор или другое происхождение, если доступно |

Ограничения:

- `UNIQUE(detail_observation_id, condition_index)`;
- FK на подробное наблюдение;
- nullable FK на ценовое наблюдение;
- `association_status='unlinked'` требует `price_observation_id IS NULL`;
- `association_status='explicitly_linked'` требует непустого `price_observation_id`;
- сохранить точный исходный текст даже после классификации.

Для Agusha (`4415801`) `% от 4 шт` сейчас должно остаться отдельным свидетельством без привязки к `37.79 RUB`: валидатор v1.1 намеренно не доказывает, что условие относится именно к этой цене. Не превращать этот текст автоматически в «цена действует при покупке от четырёх штук».

## 5. Известные случаи, которые должна сохранить модель

| Товар | Наблюдаемое свидетельство | Требуемое представление |
|---|---|---|
| Loto `3410715` | `1549.00 RUB`, уникальные meta/DOM price parts, layout visibility не подтверждена | Одна fallback-цена; `visual_visibility_confirmed=false`; хранить тип/основание fallback |
| Parmalat `4314537` | `169.99 RUB`, подпись `Цена`, основная область товара | Одна текущая цена, main DOM evidence |
| Rowenta `4442429` | `6999.99 RUB`, подпись `Цена`, основная область товара | Одна текущая цена, main DOM evidence; не путать с множеством рекомендаций в документе |
| Agusha `4415801` | `41.99 RUB` с подписью `Старая цена`; `37.79 RUB` с подписью `Цена`; отдельный текст `% от 4 шт` | Две цены: `old` и `current`; condition evidence отдельно, пока без связи с ценой |

Все эти цены являются подробными наблюдениями страницы на момент сбора. Они не меняют базовые source fields или ранее импортированные price observations каталога.

## 6. Общая импортная архитектура

Рекомендуемое разделение ответственности:

1. **Source validator/adapter** — отдельный для каждого контракта; проверяет типы, URL, timestamps, уникальность ID, структуру и хэш.
2. **Normalized DTO** — единый внутренний формат: идентичность, URL, timestamp, product payload, список цен, список condition evidence, raw source record.
3. **Shared detail importer** — выполняет exact join к существующим `retailer_catalog_products`, управляет транзакцией, метаданными импорта, вставкой parent/child rows и retry semantics.
4. **Read model/UI** — отдельная последующая задача; не часть миграции схемы v4.

Общий importer не создаёт каталоговые товары и не делает fuzzy matching. Для каждого external ID требуется ровно одно подтверждённое совпадение в каталоге того же `retailer_key`.

Dixy на первом этапе подключается через адаптер к существующему формату. Pyaterochka подключается через существующий валидатор v1.1. Существующие функции Dixy можно временно сохранить как совместимый фасад, делегирующий общей реализации, после доказательства регрессионной совместимости.

## 7. План миграции v3 → v4

### 7.1. Версионирование

После принятия проекта:

- увеличить `SCHEMA_VERSION` с 3 до 4;
- добавить `_migrate_v3_to_v4()`;
- сохранить последовательные переходы v1 → v2 → v3 → v4 и v2 → v3 → v4;
- для новой базы применять сразу полный DDL v4;
- `apply_schema()` должен проверять уже установленную v4 и отклонять неизвестные/более новые версии.

### 7.2. Расширение retailer CHECK без потери Dixy

SQLite не предоставляет безопасного `ALTER CHECK` для такого изменения. Поэтому две существующие таблицы деталей потребуется пересоздать внутри одной транзакции.

Требуемая последовательность миграции будет уточнена на тестовом прототипе с учётом SQLite foreign-key rename semantics. Обязательные инварианты:

- в старых таблицах до начала миграции проверить отсутствие неожиданных retailer values;
- скопировать все столбцы с сохранением исходных PK и значений;
- сохранить уникальные ограничения и составные FK;
- восстановить индексы и триггеры;
- сохранить/проверить значения `sqlite_sequence` для AUTOINCREMENT;
- после пересоздания проверить количество и хэши/выборочные значения Dixy raw rows;
- выполнить `PRAGMA foreign_key_check` и `PRAGMA quick_check`;
- менять `schema_version` на `4` только после успешной проверки;
- любая ошибка должна откатывать всю миграцию.

Предпочтительно сохранить прежние имена таблиц. Не вводить параллельные `*_v4` таблицы как постоянный второй поток, иначе история Dixy окажется в другой модели.

### 7.3. Новые таблицы

После расширения detail parent tables создаются две дочерние таблицы цен и свидетельств условий. Они должны ссылаться на `detail_observation_id` через `ON DELETE RESTRICT` и иметь собственные уникальные ключи на индекс элемента внутри родительского наблюдения.

Должны быть добавлены индексы для:

- цен по `detail_observation_id` и роли;
- свидетельств условий по `detail_observation_id` и статусу привязки;
- связанной цены по `price_observation_id`, если это требуется для запросов.

Новые таблицы должны иметь защиту от изменения/удаления зафиксированных наблюдений. Точный набор триггеров следует согласовать с жизненным циклом staged/committed import и правилами исправления импорта.

## 8. Идемпотентность и транзакционность

Сохранить модель S24 v3:

- идентификатор снимка: `(retailer_key, source_sha256)`;
- один индекс исходной записи на импорт: `(detail_import_id, source_record_index)`;
- один ценовой элемент на `(detail_observation_id, price_index)`;
- одно свидетельство условия на `(detail_observation_id, condition_index)`.

Повторный импорт того же снимка должен:

1. проверить, что существующий import имеет статус `committed`;
2. сверить ожидаемое и сохранённое количество parent observations;
3. сверить количество дочерних цен и условий с валидированным профилем;
4. при полной согласованности вернуть no-op;
5. при неполном/несогласованном существующем импорте отказаться от повторного использования и не создавать дубликаты.

Новая загрузка должна вставляться в транзакцию вызывающего кода с savepoint для локального отката. Импортный статус `committed` устанавливается только после вставки и сверки всех parent/child rows.

## 9. Обязательные тесты v4

### Схема и миграция

- fresh database получает версию 4 и полный DDL;
- v3 → v4 сохраняет Dixy строки, их PK, данные, sequence, индексы, FK и триггеры;
- v1 → v4 и v2 → v4 выполняют последовательные миграции;
- неподдерживаемый `retailer_key` отклоняется;
- обе таблицы деталей допускают валидные `dixy` и `5ka` записи;
- каталоговые строки и все legacy tables остаются неизменными;
- отказ миграции откатывает DDL и marker;
- `foreign_key_check` пуст, `quick_check` возвращает `ok`.

### Импорт и данные

- точное сопоставление external ID с товаром того же retailer;
- отсутствие создания новых catalog products;
- несколько цен на одно detail observation;
- old/current/promotional/unknown роли не смешиваются;
- десятичная точность не теряется через SQLite REAL;
- Loto fallback сохраняет `visual_visibility_confirmed=false`;
- условие Agusha сохраняется отдельно и остаётся unlinked;
- неверная/неоднозначная связь условия с ценой не создаётся;
- повторный импорт — no-op без дублей parent/child;
- неполный старый импорт вызывает ошибку, а не скрытый повтор;
- raw JSON сохраняется без нормализующей перезаписи;
- наблюдения и их дочерние свидетельства не могут быть незаметно изменены;
- отказ в середине импорта откатывает все строки этого импорта.

### Регрессии

- все существующие `tests.test_s24_dixy_details`;
- все существующие `tests.test_s24_schema_migration`;
- все `tests.test_s24_pyaterochka_details`;
- полный набор S24 тестов после интеграции.

## 10. Границы работ и запреты на текущем этапе

В рамках документа не выполняются:

- изменение `s24/schema_v1.py`;
- реализация миграции v3 → v4;
- изменение Dixy importer или Pyaterochka валидатора;
- импорт четырёх диагностических карточек;
- импорт нового Pyaterochka catalog snapshot на 10,312 товаров;
- изменения production SQLite `pyaterochka_catalog_v9.sqlite3`;
- обновление UI/read model;
- Git staging, commit или merge.

## 11. Предлагаемые этапы реализации

1. Создать отдельный прототип DDL v4 и миграции v3 → v4 на in-memory/temp SQLite.
2. Написать миграционные тесты с реальными строками Dixy и проверкой всех инвариантов.
3. Утвердить дочерние таблицы цен и condition evidence на четырёх карточках Pyaterochka.
4. Реализовать общий shared importer и адаптер Pyaterochka; сохранить Dixy API как совместимый фасад.
5. Прогнать все S24 тесты и disposable pilot.
6. Только после отдельного согласования проектировать production preflight/backup/apply. Production база остаётся вне текущего этапа.

---

## 12. Критерии принятия архитектуры

Архитектура может считаться готовой к реализации, когда одновременно выполнено следующее:

- Dixy остаётся в тех же detail tables, без потери PK и истории;
- `5ka` может записывать observations в те же таблицы;
- данные базового каталога и базовые price observations не изменяются;
- цены и условия покупки хранятся как отдельные неизменяемые свидетельства;
- непривязанное условие не становится ценовым ограничением по умолчанию;
- миграция полностью откатывается при любой ошибке;
- повторный импорт проверяется как строгий no-op;
- все тесты v3 продолжают проходить либо имеют документированную эквивалентную замену.

---

## Implementation status — 2026-12-04

This section supersedes earlier prototype-only implementation status in this
document. The historical design rationale and original migration design remain
unchanged.

### Integrated schema

S24 schema v4 is integrated into `s24.schema_v1.apply_schema()`.

- `SCHEMA_VERSION = 4`.
- `DETAIL_SCHEMA_VERSION = 3` identifies the historical intermediate schema.
- Fresh installations create schema v4 directly.
- Supported upgrades:
  - v1 -> v2 -> v3 -> v4
  - v2 -> v3 -> v4
  - v3 -> v4
- Calling `apply_schema()` on an already valid v4 database validates the schema
  and performs no migration.

The v4 detail stream accepts all seven registered retailers:
Auchan, Globus, Dixy, Chizhik, Perekrestok, Pyaterochka and Magnit.

### Evidence storage

The shared detail stream consists of:

- `retailer_product_detail_imports`
- `retailer_product_detail_observations`
- `retailer_product_detail_price_observations`
- `retailer_product_detail_condition_evidence`

The v3-to-v4 migration rebuilds the two original detail tables to expand their
retailer constraints. It preserves existing Dixy rows and IDs, AUTOINCREMENT
sequence high-water marks, indexes, triggers and foreign-key relationships.

Price evidence supports multiple observations for one detail observation.
Condition evidence is stored independently. A condition can remain `unlinked`;
a price association is accepted only with an explicit association status and
a reference to a price belonging to the same detail observation.

The migration does not synthesize structured price or condition rows from
historical raw JSON. Existing source observations remain intact.

### Read model and compatibility

The read-only model recognizes schema versions 1 through 4.

For v4, each returned detail observation exposes:

- `price_evidence`
- `condition_evidence`

Raw evidence JSON is retained in each corresponding evidence record.
For v3, the original detail stream remains readable and the two evidence
collections are returned empty.

Dixy source validation accepts historical schemas v2 and v3 as well as v4.
Dixy detail imports require the current installed schema v4.

### Current ingestion boundary

The shared schema and read model are implemented, but structured evidence
ingestion is not yet complete for all retailers.

The existing Dixy detail importer still stores detail observations and their
raw source records; it does not yet populate the new structured price and
condition tables.

The Pyaterochka detail v1.1 module validates the separate detail contract and
fixture. It is not yet a database importer connected to the shared v4 stream.

Consequently, the existence of the v4 evidence tables does not imply that
price and condition evidence has already been imported for every retailer.
No automatic price-to-condition association is inferred from unlinked text.

### Verification

As of 2026-12-04:

- Full repository unittest suite: 193 tests passed.
- S24-specific regression: 180 tests passed.
- Targeted schema migration, v4 evidence, read-model and Dixy tests passed.
- Production-import tests passed, including repeat-import no-op checks.
- SQLite integrity checks and foreign-key checks passed in the migration tests.
- `git diff --check` passed.

Tests used in-memory databases and disposable temporary database copies.
The production SQLite database has not been migrated to schema v4 as part of
this implementation work.

### Remaining work

1. Implement retailer-specific extraction and persistence of structured
   detail-price and condition evidence.
2. Validate each retailer importer against reviewed source snapshots.
3. Perform a separate production backup and read-only migration preflight.
4. Migrate Production SQLite only after the backup and preflight are reviewed
   and explicitly approved.
