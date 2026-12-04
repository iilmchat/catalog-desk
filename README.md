# Catalog Desk V17 / S24

**Локальная аналитическая система товарного каталога: legacy-сбор для девяти сетей и отдельный read-only каталог S24 для семи ритейлеров.**

© 2026 Catalog Desk · V17 foundation / S24

**Репозиторий:** https://github.com/iilmchat/catalog-desk

---

## Что это

Catalog Desk превращает ручные выгрузки из браузера в управляемую локальную базу:

- **Два источника данных с явной пометкой** — собственные bookmarklet'ы и userscript читают только DOM открытой страницы (не обращаются к внутренним API магазина, не читают cookies и не обходят CAPTCHA); снимки из проекта `grocery` принимаются как `collection_mode: "api-snapshot"` и не выдаются за ручную DOM-выгрузку;
- **Накопительная история цен** — каждое новое наблюдение попадает в `price_history`, повтор файла с тем же SHA-256 пропускается;
- **Дополнительные сведения карточки** — состав, БЖУ, вес, срок хранения, бренд, галерея фотографий;
- **История изменений карточки** — каждый импорт дополнительных сведений сохраняет снимок;
- **Очередь обогащения** — товары без состава/характеристик возвращаются в работу;
- **Одиночное обновление V16** — кнопка в карточке товара открывает одну страницу, импортирует снимок и сохраняет историю, не меняя массовую очередь;
- **Пакетный режим V16** — отдельная очередь для каждой сети, userscript открывает карточки по одной и останавливается на CAPTCHA;
- **Локальный веб-интерфейс** на `http://127.0.0.1:8767` — каталог, аналитика, сравнение цен, карточка товара, экспорт.

Legacy-контур сбора, импорта и обогащения поддерживает **девять сетей**: Пятёрочка (`5ka`, SAP `35XY`), Перекрёсток (`perekrestok`, `XSEO`), Ашан (`auchan`, `ONLINE`), Глобус (`globus`, `ONLINE`), Дикси (`dixy`, `ONLINE`), Чижик (`chizhik`, `HBBN`), Верный (`verny`, `ONLINE`), Магнит (`magnit`, `992301`) и Твой дом (`tvoydom`, `ONLINE`). Он использует ключ `(chain, sap_code, plu)`. Отдельный S24-контур поддерживает семь источников и использует `(retailer_key, external_product_id)`; эти модели не смешиваются. План на дату в legacy UI — напоминание о ручной DOM-выгрузке, не автоматический запуск браузера. Снимки `grocery` описаны в `docs/INTEGRATION_CATALOG_DESK.md` проекта `grocery`. Планы дальнейшего развития — [TODO.md](TODO.md).

S24 — отдельный multi-retailer каталог семи источников: **Ашан, Глобус, Дикси, Чижик, Перекрёсток, Пятёрочка и Магнит**. Рабочее пространство «S24 · Каталоги» содержит сводку, журнал импортов, observation browser, каталог подтверждённых товаров, карточку с историей и ручное сравнение. S24 не включается в legacy store switch, legacy импортёр или очереди обогащения; read model использует SQLite `mode=ro` и `PRAGMA query_only=ON`. Цены показываются исходными полями без автоматической валюты/семантики, URL фото не считаются проверенными, а ручное сравнение не подтверждает тождество товаров между сетями. См. [архитектуру S24](docs/development/s24/S24_READ_ONLY_UI.md).

---

## Документация

| Кому | Документ |
| :--- | :--- |
| Всем | [GET_STARTED.md](GET_STARTED.md) — установка и первый запуск |
| Всем | [docs/PROFILES.md](docs/PROFILES.md) — независимые профили БД: S24 и Grocery на разных портах |
| Всем | [TODO.md](TODO.md) — пошаговый план разработки |
| Всем | [docs/README.md](docs/README.md) — хаб документации по ролям |
| Пользователям | [docs/user_guide/USER_GUIDE.md](docs/user_guide/USER_GUIDE.md) — работа с интерфейсом и сборами |
| Тестировщикам | [docs/qa/MANUAL_TESTING_GUIDE.md](docs/qa/MANUAL_TESTING_GUIDE.md) — ручная приёмка |
| Разработчикам | [docs/development/RULES.md](docs/development/RULES.md) · [ARCHITECTURE.md](docs/development/ARCHITECTURE.md) · [RELEASES.md](docs/development/RELEASES.md) |
| Дизайн V15 | [docs/development/V15/DESIGN.md](docs/development/V15/DESIGN.md) — многомагазинная модель |
| Реестр проблем | [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) · [docs/TODO_KI.md](docs/TODO_KI.md) · [docs/TODO_SPRINTS.md](docs/TODO_SPRINTS.md) |
| История версий | [CHANGELOG.md](CHANGELOG.md) |

---

## Требования

| Компонент | Версия |
| :--- | :--- |
| Python | 3.10+ (проверено на 3.12) |
| Зависимости | `pandas`, `requests`, `Pillow`, `openpyxl` — `requirements_v14.txt` |
| Браузер | Chrome / Firefox / Edge + Tampermonkey или Violentmonkey |
| SQLite | встроен в Python, отдельно не ставится |
| ОС | Windows (стартовый `.bat`), сервер слушает только `127.0.0.1` |

Никаких API-ключей, серверных компонентов и внешних сервисов нет.

---

## Быстрый старт

```powershell
python -m pip install -r requirements_v14.txt
.\start_ui_v14.bat
# открыть http://127.0.0.1:8767
```

Профили баз данных (две базы одновременно, без слияния):

```powershell
.\run_catalog_ui_s24.ps1                # S24,      порт 8767, read-write
.\run_catalog_ui_grocery_9chains.ps1    # Grocery,  порт 8768, read-only
```

Каждый процесс обслуживает ровно одну базу; путь, режим доступа и набор сетей
фиксируются при старте. Подробно — [docs/PROFILES.md](docs/PROFILES.md).

Рабочий процесс:

1. Выбрать сеть в переключателе Catalog Desk.
2. Открыть каталог этой сети в браузере, подгрузить товары («Показать ещё»).
3. Запустить соответствующий bookmarklet из `ui_v14/`: `5ka_export_*` для Пятёрочки или `pr_export_*` для Перекрёстка.
4. В Catalog Desk: «Сбор и импорты» → загрузить JSON → «Обновить базу».
5. Для состава/БЖУ выбрать нужную сеть в «Массовом обогащении» и запустить соответствующий userscript.

Подробно — [GET_STARTED.md](GET_STARTED.md) и [USER_GUIDE.md](docs/user_guide/USER_GUIDE.md).

---

## Архитектура (коротко)

```
браузер (DOM) → bookmarklet / userscript → JSON-снимки
      → import_5ka_catalog_v9.py → SQLite → catalog_ui_server_v14.py → ui_v14 (HTTP + JS)
      → Excel / CSV
```

Рабочие файлы:

| Файл | Роль |
| :--- | :--- |
| `catalog_ui_server_v14.py` | HTTP-сервер, API, профили БД, импорт карточек, пакетное обогащение |
| `import_5ka_catalog_v9.py` |импорт выгрузок каталога в SQLite, история цен, Excel/CSV |
| `ui_v14/` | интерфейс (`index.html`, `app.js`, `style.css`) и скрипты сбора |
| `run_catalog_ui_s24.ps1` | запуск профиля S24 (порт 8767) |
| `run_catalog_ui_grocery_9chains.ps1` | запуск профиля Grocery — 9 сетей (порт 8768, read-only) |
| `pyaterochka_catalog_v9.sqlite3` | рабочая база S24 (в git не коммитится) |
| `pyaterochka_catalog_v9.grocery_9chains_*.sqlite3` | отдельная база Grocery на 9 сетей (в git не коммитится) |
| `5ka_exports/`, `5ka_product_details/`, `photos5ka/` | данные и фотографии (в git не коммитятся) |

Подробно — [ARCHITECTURE.md](docs/development/ARCHITECTURE.md).

---

## Политика сбора

- Собирается **только то, что уже видно на открытой странице**; запросы к API, обход CAPTCHA и эмуляция действий запрещены.
- При обнаружении CAPTCHA пакет останавливается; продолжение — только вручную после решения проверки.
- Цены относятся к онлайн-каталогу для выбранного адреса доставки и могут отличаться от цены на полке.
- Фотографии рекомендаций («Вам понравится», «Похожие товары») не привязываются к товару.

---

## Статус

- [x] V14: пакетное обогащение, исправление БЖУ, чистка галерей, очередь и бэкап БД
- [x] V15: конфиг магазинов и `chain` в модели данных
- [x] V15: импорт и обогащение товаров Перекрёстка
- [x] V15: качество данных, сравнение, поиск по составу, аналитика по двум сетям
- [x] V15: журнал ошибок, реестр ручных планов выгрузки, бэкапы и локальный API `/api/v1/*`
- [x] V15.1: строгая проверка chain/SAP/доменов, независимые очереди сетей, composite FK migration checks и GitHub Actions CI
- [x] V16.0: одиночное обновление карточки с одноразовым token без побочных изменений массовой очереди
- [x] V16.1.0: фактический прогресс по product_details, уровни полноты и переход из очереди в карточку
- [x] S23: DOM regression harness, Chromium smoke, field provenance и hardening loopback API (PR #9–#11)
- [x] S24.5/S24.6: семь source adapters/imports и schema v2 (PR #12–#15)
- [x] PR #16: S24 confirmed-product catalogue, detail history и manual comparison
- [x] Профили БД: S24 и Grocery — 9 сетей одновременно, отдельные порты и read-only Grocery

Актуальные ограничения — [KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md).

---

## Данные

Исходный код и документация — в репозитории. База, выгрузки и фотографии являются локальными рабочими данными и в git не попадают. Изображения и сведения о товарах принадлежат магазинам и производителям; источник каждой записи хранится в `source_hash` / `source_url` / `collection_mode`.
