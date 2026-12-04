# Итоговый отчёт: независимые профили S24 и Grocery — 9 сетей

**Дата:** 2026-12-04  
**Ветка:** `main`  
**Статус:** реализовано, проверено, закоммичено.

## 1. Что было до изменений

- Сервер `catalog_ui_server_v14.py` был жёстко привязан к одной базе:
  - `DB_PATH = BASE_DIR / "pyaterochka_catalog_v9.sqlite3"`;
  - порт по умолчанию `8767`;
  - CLI: только `--host`, `--port`, `--no-browser`.
- При каждом старте выполнялись:
  - `backup_database_before_v14()`;
  - `backup_before_v15()`;
  - `ensure_ui_columns()` с миграциями и записью в SQLite.
- `/api/health` возвращал плоский ответ `{ok, db_exists, db, version, chains}` без профиля, режима доступа и абсолютного пути.
- Переключить базу без правки кода было нельзя.

## 2. Изменённые и новые файлы

**Изменены:**
- `catalog_ui_server_v14.py`
- `ui_v14/index.html`
- `ui_v14/app.js`
- `ui_v14/style.css`
- `README.md`
- `GET_STARTED.md`
- `docs/README.md`
- `docs/development/s24/S24_READ_ONLY_UI.md`

**Добавлены:**
- `run_catalog_ui_s24.ps1`
- `run_catalog_ui_grocery_9chains.ps1`
- `test_database_profiles.py`
- `docs/PROFILES.md`
- `docs/reports/database-profiles-s24-grocery-2026-12-04.md` — этот отчёт

Рабочие БД, `catalog_desk_out`, выгрузки, JSON и фото в Git не добавлялись. Сторонние untracked-файлы не затрагивались.

## 3. Как передаётся путь к БД

- Новый параметр: `--database <path>`.
- Путь может быть относительным, но внутри профиля всегда сохраняется абсолютный:
  `Path(path).expanduser().resolve()`.
- До старта сервера проверяется:
  - файл существует;
  - это именно файл;
  - в нём есть обязательные legacy-таблицы `products`, `price_history`, `exports`, `product_categories`.
- При ошибке сервер завершается с кодом `2` и сообщением:
  - `Файл базы данных не найден: ...`;
  - `Сервер не запущен; пустая SQLite-база не создавалась.`
- Пустая SQLite-база при неверном пути **не создаётся**.

Дополнительные параметры:
- `--port`;
- `--profile-key`;
- `--profile-name`;
- `--read-only`;
- `--read-write`;
- `--migrate` — только явное однократное выполнение старых миграций.

## 4. Команды запуска и порты

```powershell
# S24 — порт 8767, read-write, прежнее поведение
.\run_catalog_ui_s24.ps1

# Grocery — 9 сетей — порт 8768, read-only
.\run_catalog_ui_grocery_9chains.ps1
```

Оба профиля можно запустить одновременно в двух окнах PowerShell.

Без скриптов:

```powershell
python catalog_ui_server_v14.py `
  --database "C:\Projects\AI\catalog-desk\pyaterochka_catalog_v9.sqlite3" `
  --profile-key s24 --profile-name "S24" --port 8767

python catalog_ui_server_v14.py `
  --database "C:\Projects\AI\catalog-desk\pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3" `
  --profile-key grocery_9chains --profile-name "Grocery — 9 сетей" `
  --port 8768 --read-only
```

Старый запуск без параметров продолжает использовать S24-базу и порт `8767`.

Порты скриптов можно менять:

```powershell
.\run_catalog_ui_grocery_9chains.ps1 -Port 8771
```

## 5. Архитектура профилей

В сервер добавлены:

- неизменяемый `DatabaseProfile` на базе `NamedTuple`;
- `ContextVar` с активным профилем на время HTTP-запроса;
- `activate_profile()` / `active_db_path()` / `active_read_only()`;
- `CatalogHTTPServer`, жёстко привязанный к одному профилю;
- `inspect_database()` для read-only проверки схемы;
- `build_database_profile()` для валидации и нормализации пути;
- `health_data()` для диагностики.

Ключевые свойства:

- один процесс — одна база;
- путь не переключается во время запросов;
- read-only профиль открывает SQLite через `mode=ro&immutable=1` + `PRAGMA query_only=ON`;
- соединения создаются на запрос и закрываются;
- кэш соединений между профилями отсутствует;
- POST-запросы для read-only профиля возвращают HTTP 403;
- миграции и резервные копии при старте по умолчанию не выполняются.

## 6. Что показывает Grocery-профиль в UI

- Явный бейдж профиля: **Grocery — 9 сетей**.
- Имя файла БД и режим `read-only`.
- Переключатель сетей только из подключённой базы:
  `5ka`, `perekrestok`, `auchan`, `globus`, `dixy`, `chizhik`, `verny`, `magnit`, `tvoydom`.
- Доступны каталог, поиск, аналитика, изменения цен, избранное (чтение).
- Скрыты:
  - раздел S24;
  - «Массовое обогащение»;
  - «Сбор и импорты»;
  - кнопки добавления в избранное;
  - кнопки добавления выгрузки.
- `/api/s24/*` для Grocery возвращает 404.
- `/files/excel` и `/files/csv` для Grocery возвращают 404.
- Любой POST возвращает 403.

`/api/health` теперь отдаёт:

- `profile`, `profile_key`;
- `database` — абсолютный путь;
- `database_file`, `database_path`;
- `access_mode` и `read_only`;
- `connection_ok`;
- `schema_version`, `s24_schema_version`;
- `supports_s24`;
- `available_chains`, `s24_retailers`, `data_chains`, `chains`;
- `stores_endpoint`.

## 7. Результаты тестов

| Проверка | Результат |
| :--- | :--- |
| `python -m unittest test_database_profiles -v` | **9 тестов, OK** |
| `python -m unittest discover -s . -p "test_*.py"` | **345 тестов, OK (skipped=1)** |
| `python -m py_compile catalog_ui_server_v14.py test_database_profiles.py` | OK |
| `node --check ui_v14/app.js` | OK |
| `node test_perekrestok_dom_parser_v16.js` | passed |
| `node test_5ka_product_data_policy_v17.js` | passed |

Пропущен один pre-existing тест:
`test_real_four_product_snapshot_when_path_is_supplied` — он требует внешний путь через переменную окружения.

Живые проверки:

- S24 на `8767`: `/api/health` → 200, профиль `S24`, `read-write`, S24 schema `2`;
- Grocery на `8768`: `/api/health` → 200, профиль `Grocery — 9 сетей`, `read-only`, S24 отсутствует;
- Grocery: `/api/s24/summary` → 404;
- Grocery: POST `/api/favorite` → 403;
- Grocery: `/api/stores` → 9 сетей из его базы;
- оба PowerShell-скрипта отдельно проверены на портах `8797`/`8798`: имя профиля и режим передаются корректно.

## 8. Read-only диагностика реальных баз

### S24 — `pyaterochka_catalog_v9.sqlite3`

| Показатель | Значение |
| :--- | :--- |
| Размер | `678 518 784` байт |
| SHA256 до | `2DF04D89FC5C24914EB5F6857A5C7E9E286DD177D153AB64A6D747914EF730E3` |
| SHA256 после | `2DF04D89FC5C24914EB5F6857A5C7E9E286DD177D153AB64A6D747914EF730E3` |
| `PRAGMA quick_check` | `ok` |
| `foreign_key_check` | 0 нарушений |
| Таблиц | 27 |
| Legacy schema | 10 |
| S24 schema | 2 |
| Legacy products | 9 912 (5ka 6 516; perekrestok 3 396) |
| `price_history` | 11 337 |
| `exports` | 44 |
| S24 confirmed products | 174 000 |
| S24 observations | 180 884 |
| S24 price observations | 809 935 |
| WAL/SHM | отсутствуют |

### Grocery — `pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3`

| Показатель | Значение |
| :--- | :--- |
| Размер | `370 180 096` байт |
| SHA256 до | `DB122B2B7B6428B40BB197A2C7A77CD2968F7FE26EA6196AD2EC604E25F66AB1` |
| SHA256 после | `DB122B2B7B6428B40BB197A2C7A77CD2968F7FE26EA6196AD2EC604E25F66AB1` |
| `PRAGMA quick_check` | `ok` |
| `foreign_key_check` | 0 нарушений |
| Таблиц | 18 |
| Legacy schema | 10 |
| S24 schema | отсутствует |
| Products | 225 132 |
| `price_history` | 226 557 |
| `exports` | 757 |
| WAL | 0 байт |
| SHM | 32 768 байт |

Сети Grocery:

`5ka 6 516`, `auchan 81 413`, `chizhik 1 131`, `dixy 14 978`, `globus 48 158`, `magnit 21 126`, `perekrestok 3 396`, `tvoydom 44 094`, `verny 4 320`.

**Итог:** размеры, SHA256 и `LastWriteTime` обеих рабочих баз после всех проверок не изменились.

## 9. Ограничения

- Read-only профиль использует `immutable=1`. Если в базе появится незачекпойнченный WAL с данными, read-only профиль может не увидеть эти данные. Для текущих баз WAL пуст.
- Профиль S24 по-прежнему работает в `read-write`, чтобы сохранить прежние импорт и обогащение. В ходе проверки выполнялись только GET-запросы; хеш S24 не изменился.
- S24-профиль в переключателе UI по-прежнему показывает все 9 настроенных сетей — это прежнее поведение. Фактические сети видны в `/api/health`:
  - `available_chains` — legacy-данные;
  - `s24_retailers` — данные S24;
  - `data_chains` — объединение.
- `--migrate` остаётся явной операцией записи и несовместим с `--read-only`. При обычном запуске миграции не выполняются.
- Grocery не содержит S24-таблиц; S24-раздел и `/api/s24/*` для него недоступны.
- PowerShell-скрипты сохранены в UTF-8 с BOM для корректной кириллицы в Windows PowerShell.
- Никакие зависимости не устанавливались.
