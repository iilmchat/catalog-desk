# Профили баз данных Catalog Desk

**Обновлено:** 2026-12-04

Один процесс `catalog_ui_server_v14.py` обслуживает ровно один файл SQLite.
Профиль (путь, режим доступа, набор сетей и совместимость с S24) фиксируется
при старте и не меняется во время HTTP-запросов. Два профиля можно запустить
одновременно на разных портах: они не делят соединения, кэш или глобальную
конфигурацию базы.

## Готовые профили

| Профиль | База | Порт | Режим | S24 |
| :--- | :--- | ---: | :--- | :--- |
| `s24` | `pyaterochka_catalog_v9.sqlite3` | 8767 | read-write (как раньше) | да |
| `grocery_9chains` | `pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3` | 8768 | read-only | нет |

Запуск из корня проекта:

```powershell
# S24: порт 8767, прежнее поведение
.\run_catalog_ui_s24.ps1

# Grocery — 9 сетей: порт 8768, только чтение
.\run_catalog_ui_grocery_9chains.ps1

# Оба профиля одновременно — два окна PowerShell
.\run_catalog_ui_s24.ps1
.\run_catalog_ui_grocery_9chains.ps1
```

Скрипты не копируют и не изменяют базы. Для Grocery скрипт явно передаёт
`--read-only`. Порт можно изменить параметром `-Port`, например
`.\run_catalog_ui_grocery_9chains.ps1 -Port 8770`.

### Запуск без PowerShell-скриптов

```powershell
# S24
python catalog_ui_server_v14.py `
  --database "C:\Projects\AI\catalog-desk\pyaterochka_catalog_v9.sqlite3" `
  --profile-key s24 --profile-name "S24" --port 8767

# Grocery — 9 сетей
python catalog_ui_server_v14.py `
  --database "C:\Projects\AI\catalog-desk\pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3" `
  --profile-key grocery_9chains --profile-name "Grocery — 9 сетей" `
  --port 8768 --read-only
```

Параметры:

| Параметр | Назначение |
| :--- | :--- |
| `--database PATH` | Путь к существующей SQLite-базе. Относительный путь разрешается от текущего каталога; в профиль и `/api/health` попадает абсолютный путь. |
| `--port N` | Порт локального сервера. По умолчанию `8767` (совместимость с прежним запуском). |
| `--profile-key KEY` | Короткий ключ профиля, по умолчанию `s24` без `--database` и `custom` с явной базой. |
| `--profile-name NAME` | Отображаемое имя в интерфейсе и `/api/health`. |
| `--read-only` | Запретить любые изменения БД и POST-запросы. |
| `--read-write` | Явно разрешить прежние write-функции. |
| `--migrate` | Однократно выполнить прежние миграции V14/V15 и резервные копии. По умолчанию **не выполняется**. |
| `--host` | Только loopback (`127.0.0.1`, `localhost`, `::1`). |
| `--no-browser` | Не открывать браузер автоматически. |

Без параметров (`python catalog_ui_server_v14.py`) используется база S24 и
порт `8767`, то есть старый запуск продолжает работать.

## Режим доступа

- **S24** сохраняет прежние read-write возможности: импорт, обогащение,
  избранное, бэкап. Схема при старте не изменяется.
- **Grocery** открывается только для чтения: SQLite URI `mode=ro&immutable=1`,
  `PRAGMA query_only=ON`, все POST-запросы возвращают HTTP 403.
- Любой профиль можно запустить с `--read-only`, чтобы отключить запись.
- Для явно указанной отдельной базы read-only выбирается по умолчанию, если не
  передан ни `--read-only`, ни `--read-write`.

Соединения создаются на каждый запрос и закрываются после него. Read-only
соединения не создают WAL/SHM и не пишут в файл базы.

## Проверка пути до старта

Перед запуском сервер проверяет, что файл существует, является файлом и
содержит обязательные таблицы legacy-каталога (`products`, `price_history`,
`exports`, `product_categories`). При ошибке сервер завершается с кодом `2` и
понятным сообщением. Пустая SQLite-база **не создаётся**.

Пример ошибки:

```text
Ошибка конфигурации базы данных: Файл базы данных не найден: C:\...\missing.sqlite3.
Каталог не будет создан автоматически.
Сервер не запущен; пустая SQLite-база не создавалась.
```

## `/api/health`

Эндпоинт возвращает профиль и фактическое состояние подключения:

```json
{
  "ok": true,
  "profile": "Grocery — 9 сетей",
  "profile_key": "grocery_9chains",
  "database": "C:\\Projects\\AI\\catalog-desk\\pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3",
  "database_file": "pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3",
  "access_mode": "read-only",
  "read_only": true,
  "connection_ok": true,
  "schema_version": "10",
  "s24_schema_version": null,
  "supports_s24": false,
  "available_chains": ["5ka", "perekrestok", "auchan", "..."],
  "s24_retailers": [],
  "data_chains": ["5ka", "perekrestok", "auchan", "..."],
  "stores_endpoint": "/api/stores"
}
```

- `available_chains` — сети, реально найденные в legacy-таблице `products`.
- `s24_retailers` — ритейлеры S24, реально найденные в `retailer_catalog_products`.
- `data_chains` — объединение обоих наборов в порядке `catalog_config.STORES`.
- `chains` — список переключателя `/api/stores` (для S24 это все настроенные
  сети, для отдельной базы — только её сети).

## Интерфейс

- В сайдбаре отображается бейдж активного профиля: имя, имя файла и режим.
- Для Grocery отображается явная метка **Grocery — 9 сетей**.
- В read-only профиле скрываются разделы «Массовое обогащение», «Сбор и
  импорты», S24 (если S24-таблиц нет) и кнопки изменения избранного; просмотр
  уже сохранённого избранного остаётся доступен.
- Счётчики товаров в сайдбаре и на обзоре синхронизированы: показывают общий
  размер выбранной сети даже при активном фильтре или поиске.
- Технические slug-категории Dixy (`gotovaya-eda`, `tovary-dlya-jivotnykh` и
  т. п.) переводятся в читаемые подписи только в интерфейсе. В фильтры и API
  по-прежнему уходят исходные значения; незнакомые подписи не переписываются.
- Экспорт `/files/excel` и `/files/csv` относится к legacy S24 и для других
  профилей возвращает 404.
- Переключатель сетей для Grocery содержит только сети из его базы (в текущей
  базе — все девять).
- При быстрой смене сети или повторном открытии карточки устаревший ответ
  игнорируется: поздние ответы прежней сети не перерисовывают таблицы, счётчики,
  очередь обогащения и карточку товара, а закрытие карточки отменяет её
  незавершённую загрузку.

## Ограничения

- Профиль Grocery не содержит таблиц S24, поэтому `/api/s24/*` для него
  возвращает 404. Совместимость не имитируется.
- `immutable=1` не читает незачекпойнченный WAL. Перед запуском read-only
  профиля убедитесь, что база закрыта другим процессом или WAL пуст. Для
  текущих рабочих баз WAL имеет размер 0.
- Не запускайте два read-write профиля на одном и том же файле базы.
- `--migrate` несовместим с `--read-only`.
- Миграции при старте отключены по умолчанию: существующая схема S24 уже
  актуальна (`schema_version=10`, S24 `schema_version=2`). Если база старая,
  запустите сервер один раз с `--migrate` (S24) и сделайте резервную копию.

## Тесты и диагностика

```powershell
# Профили, изоляция, health и отсутствие создания файлов
python -m unittest test_database_profiles -v

# UX-полировка профилей (категории, счётчики, read-only, favicon, гонки ответов)
python -m unittest test_ui_ux_polish -v

# Полный набор
python -m unittest discover -s . -p "test_*.py" -v

# Read-only диагностика без изменения баз
python -c "import sqlite3; p=r'pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3'; c=sqlite3.connect(p); print(c.execute('PRAGMA quick_check').fetchone()); print(c.execute('SELECT COUNT(*) FROM products').fetchone()); c.close()"
```

Проверка неизменности баз:

```powershell
Get-FileHash -Algorithm SHA256 pyaterochka_catalog_v9.sqlite3,pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3
Get-Item pyaterochka_catalog_v9.sqlite3,pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3 | Select-Object Name,Length,LastWriteTime
```
