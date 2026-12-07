# REPOSITORY_MAP — навигация по коду

Цель — быстро найти место изменения и связанные файлы. Это не список всех
файлов, а карта ответственности.

## 1. Верхний уровень

| Путь | Назначение |
|---|---|
| `app/` | Python-бэкенд: FastAPI, сервисы, модели, shim, legacy-шаблоны |
| `frontend/` | React SPA (исходники, собранный `dist/`) |
| `alembic/` | конфигурация и версии миграций |
| `alembic.ini` | Alembic config; `script_location` задаётся в `__main__.py` |
| `scripts/` | запуск/остановка, Docker entrypoint, диагностика, экспорт книг |
| `config/` | примеры Caddy и systemd (не production-hardened) |
| `data/` | runtime: SQLite, `.secrets.env`, pid-файл (не коммитится) |
| `logs/` | создаётся при старте; приложение само файл лога не пишет |
| `Dockerfile`, `docker-compose.yml`, `.dockerignore` | сборка/запуск контейнера (`WORKFLOW.md` §4) |
| `requirements.txt` | Python-зависимости (без lock-файла) |
| `requirements-dev.txt` | тестовые зависимости (`pytest`, `httpx`), не в runtime |
| `tests/` | автотесты; временная SQLite, не `data/` |
| `pytest.ini` | конфигурация pytest и маркер `slow` |
| `README.md`, `docs/ru.md`, `docs/en.md` | публичная документация и быстрый старт |
| `docs/DOCKERHUB.md` | описание образа на Docker Hub (вставляется на сайте вручную, лимит 25 000 знаков): назначение, Quick Start, клиенты, основные настройки, обновление |
| `docs/DOCKER.md` | справочник по Docker (англ.): другие схемы compose, Docker CLI, сборка, агент, работа с `hbbs`, troubleshooting, безопасность; на него ссылается `DOCKERHUB.md` |
| `TODO.md` | состояние разработки, следующие задачи, долг, блокеры |
| `docs/project/`, `docs/development/`, `docs/knowledge/` | внутренняя документация для разработки/агентов |
| `.opencode/skills/` | Skills: `project-debugging`, `sqlite-changes` (локально, в `.gitignore`) |
| `SECURITY_AUDIT.md` | исторический аудит SEC-001…SEC-020 (не в git) |

## 2. Точки входа

| Файл | Что делает | Когда трогать |
|---|---|---|
| `app/__main__.py` | fail-fast настройки, каталоги/права, миграции, Uvicorn | изменение порядка старта, миграций, прав |
| `app/main.py` | FastAPI app, middleware, lifespan, health, SPA mount | новый router/middleware, health, монтирование |
| `app/cli.py` | `create-admin`, `gen-key`, `dump-book`, `backup` | операции обслуживания |
| `app/shim/shim.py` | standalone/embedded shim: TCP KX, UDP relay | протокол, лимиты, discovery |
| `app/shim_supervisor.py` | поток, backoff, статус шима | рестарты, health |
| `scripts/start.sh` / `stop.sh` | foreground-запуск и остановка | эксплуатация на хосте |
| `scripts/docker-entrypoint.sh` | генерация/переиспользование секретов | Docker secrets |

## 3. Backend по каталогам

### `app/api/`

| Файл | Содержимое | Замечания |
|---|---|---|
| `rustdesk.py` | `/api/login`, `/api/currentUser`, `/api/logout`, `/api/login-options`, `/api/ab/*`, `/api/heartbeat`, `/api/sysinfo*`, legacy-заглушки | Контракт клиента. Ошибки `{"error": ...}` через `ClientError`. Роуты с SQLite — `def` (threadpool); `async` только login/heartbeat/sysinfo |
| `v1/__init__.py` | собирает роутеры `/api/v1/*` | Внутренний API SPA. Ошибки `{"detail": ...}` через `PanelError` |
| `v1/books.py` | stats, книги, entries (листинг/CRUD), bulk-delete/bulk-tags, теги, attach/detach | листинг: SQL-поиск + фильтры/сортировка в памяти, постоянное число запросов |
| `v1/devices.py` | discovered, add-from-discovered, device-info (сводная карточка), refresh, forget | видимость книг — `ab.visible_books()` |
| `v1/users.py` | users CRUD (admin), `/me` | смена пароля/disable → `destroy_user_sessions` |
| `v1/audit.py` | `/audit/meta`, `/audit`, `/audit/{id}` (admin) | фильтры только через белый список колонок |
| `v1/common.py` | `PREFIX`, `book_or_404`, `writable_or_403`, `entry_for_write`, `entry_out`, `discovered_out`, `user_out`, `page_window`, `record` | общие проверки и сериализаторы `/api/v1` |
| `panel.py` | `/panel/*`: login/logout, devices, tags, users | Legacy HTML; cookie несёт только `sid`; `?book=` проверяется через `book_access` |
| `deps.py` | `bearer_token`, `current_user`, `json_body` (+`BAD_JSON`) | `json_body` — async-чтение тела для `def`-роутов |
| `errors.py` | `ApiError`, `ClientError`, `PanelError`, `install()` | исключение → ответ нужной формы |

### `app/services/`

| Файл | Ответственность | Основные функции |
|---|---|---|
| `ab.py` | книги, права, записи, теги (единственная точка правил доступа) | `book_access`, `writable_book`, `visible_books`, `shared_profiles`, `BookAccess`, `can_write`, `book_counts`, `add_entry`/`rename_entry`/`find_entry` (+`EntryError`), `tags_by_entry`, `set_entry_tags`, `change_tags`, `clean_tag_names`, `parse_color`, `peer_out`, `peers_page`, `apply_peer_update`, `tag_usage` |
| `auth.py` | пользователи, проверка паролей, opaque-сессии | `create_user`, `set_password`, `authenticate`/`authenticate_async` (+`AuthBusy`), `create_session`, `user_by_token`, `peek_user_by_token` (read-only), `panel_session`, `session_expired`, `destroy_session`, `destroy_user_sessions`, `purge_expired_sessions` |
| `presence.py` | presence по heartbeat | `HeartbeatWriter` (групповой commit), `status_of`; `ONLINE_AFTER_SEC=45` |
| `device_info.py` | sysinfo (write-once), refresh/approval | `save_sysinfo`, `device_known`, `missing_fields`, `parse_cpu`, `parse_memory`, `parse_os`, `request_refresh`, `take_refresh`, `take_approval`, `info_out` |
| `discovery.py` | drain очереди → БД | `reset_online`, `drain_once` (upsert, merge source, stale sweep, лог переполнения очереди) |
| `discovery_events.py` | потокобезопасная очередь | `publish`, `drain`, `dropped_count`; `MAX_EVENTS=20000` |
| `audit.py` | append-only журнал, редактирование, retention | `record`, `write_event`, `write_access`, `cleanup_once`, `retention_days`, `serialize`, `diff_fields`, `note_rate_limited` |
| `connections.py` | события «пользователь → устройство»: из запросов шима и из отчётов устройства `/api/audit/*` | `token_index`, `token_digest`, `build_event`, `device_label`, `resolve_by_token`, `resolve_user`, `resolve_reported`, `store_device_report` |

### `app/core/`

| Файл | Ответственность |
|---|---|
| `config.py` | все env-настройки, `resolved_database_url`, fail-fast секретов, `docs_enabled` |
| `security.py` | bcrypt, `password_error`, `new_token` |
| `crypto.py` | Fernet для паролей устройств; ephemeral key при пустом `DEVICE_SECRET` (dev) |
| `timeutil.py` | `utcnow`, `utc_from_timestamp`, `to_naive_utc`, `iso` — naive UTC (DEC-005) без устаревших `datetime.utcnow()` |
| `validators.py` | `validate_rustdesk_id`: запрет `@ / \ ? & =`, пробелов; regex `[A-Za-z0-9][A-Za-z0-9._-]{0,63}` |
| `middleware.py` | чистые ASGI: `AuditMiddleware`, `PanelSessionMiddleware`, `RateLimitMiddleware`, `BodyCapMiddleware`; `scope_client_ip`/`client_ip`, `heartbeat_allow`, `reset_rate_limits` |
| `logging.py` | `basicConfig`; файлового handler нет |

### `app/models/`, `app/schemas/`, `app/db/`

| Путь | Содержимое |
|---|---|
| `app/models/models.py` | `User`, `Session`, `AddressBook`, `AddressBookEntry`, `Tag`, `EntryTag`, `AddressBookPermission`, `DiscoveredDevice`, `DeviceInfo`, `AuditEvent` |
| `app/schemas/rustdesk.py` | `LoginIn` (остальные тела клиента — свободный JSON, проверяется в роуте) |
| `app/schemas/panel.py` | `EntryIn`, `TagIn` (цвет 0…0xFFFFFFFF), `UserIn`, `MeIn`, `BulkIdsIn`, `BulkTagsIn`, `DiscoveredAddIn` |
| `app/db/base.py` | `Base` |
| `app/db/session.py` | engine, SQLite `PRAGMA foreign_keys=ON` + `busy_timeout=5000` + `journal_mode=WAL`, `SessionLocal`, `get_db`, `check_ready` |
| `app/web/templates/` | Jinja-шаблоны legacy-панели (`base`, `login`, `devices`, `tags`, `users`) |

### `app/shim/`

| Файл | Содержимое |
|---|---|
| `shim.py` | `SessionCrypt` (secretbox v0), `load_sign_sk`, `Gate`, `_DiscoveryGuard`, `_ConnTracker`, `handle/_handle`, `UdpRelay`, `serve()` (общий для супервизора и CLI), `amain`, CLI |
| `rendezvous_pb2.py` | сгенерированный protobuf; менять только вместе с `.proto` и `grpcio-tools` |

Ключевые константы: `FIRST_TIMEOUT=40`, `READ_TIMEOUT=60`, `MAX_FRAME=2 MiB`,
`MAX_CONNS=200`, `MAX_CONNS_PER_MIN_PER_IP=30`, `UDP_IDLE_TIMEOUT=120`,
`UDP_SWEEP_INTERVAL=30`, `DISCOVERY_MAX_PARSE=4096`,
`DISCOVERY_NEW_IDS_PER_IP_PER_MIN=30`, `DISCOVERY_REMEMBER_SEC=1800`.

## 4. Frontend

| Файл | Назначение |
|---|---|
| `frontend/src/api.ts` | `req()`, `qs()`, `ApiError`, типы тел запросов (`EntryInput`, `TagInput`, `UserCreate`, `UserPatch`, …), хранение токена в `localStorage`, все вызовы `/api/v1` и `/api/login` |
| `frontend/src/types.ts` | контрактные типы, `parseUtc`, `relTime(iso, lang)`, `colorCss`, `textOnColor` |
| `frontend/src/App.tsx` | провайдеры i18n и уведомлений, HashRouter, Guard по наличию токена, маршруты |
| `frontend/src/i18n.tsx` | словари RU/EN, `I18nProvider`, `useI18n()`, `translate()`; выбор языка в `localStorage` |
| `frontend/src/notifications.tsx` | `NotificationProvider`, `useNotify()`, глобальный хост тостов сверху |
| `frontend/src/components.tsx` | Layout, навигация, Brand, LangSwitch, ProfileDialog (свой display name), Badge, TagBadge, Modal, Confirm, Pagination |
| `frontend/src/hooks.ts` | `useDebounce`, `useTheme` (светлая тема по умолчанию) |
| `frontend/src/pages/Devices.tsx` | основной экран: книги, поиск/фильтры, presence, discovered, bulk (состояние и загрузка данных) |
| `frontend/src/pages/devices/` | части экрана устройств: `DetailDrawer.tsx` (карточка), `dialogs.tsx` (добавление из discovered, bulk-теги, форма устройства), `rows.tsx` (строки, вкладки), `format.ts` (форматирование времени/источника/свежести) |
| `frontend/src/pages/Books.tsx` | список/создание/переименование/удаление книг |
| `frontend/src/pages/Tags.tsx` | теги, цвета, переименование, удаление |
| `frontend/src/pages/Users.tsx` | администрирование пользователей, display name |
| `frontend/src/pages/Audit.tsx` | admin-only журнал событий: фильтры, пагинация, детали, переход в карточку устройства |
| `frontend/src/pages/Login.tsx` | вход, сохранение сессии, брендинг |
| `frontend/vite.config.ts` | `base: '/app/'`, dev-proxy `/api` → `127.0.0.1:8000` |

Если меняешь контракт API, синхронно проверяй `api.ts`, `types.ts`,
`Devices.tsx`/`pages/devices/*` и соответствующий backend-роут.

## 5. Миграции и БД

| Файл | Что делает |
|---|---|
| `alembic/env.py` | стандартный env; URL берётся из настроек приложения |
| `alembic/versions/0001_init.py` | users, sessions, address_books, address_book_entries, tags, entry_tags, address_book_permissions, customers |
| `alembic/versions/0002_last_seen.py` | `address_book_entries.last_seen` |
| `alembic/versions/0003_drop_customers.py` | удаляет `customer_id` и `customers` |
| `alembic/versions/0004_discovery_and_device_info.py` | `discovered_devices`, `device_info` + индексы |
| `alembic/versions/0005_audit_events.py` | `audit_events` + индексы (аддитивно) |
| `alembic/versions/0006_session_device_id.py` | `sessions.device_id` + индекс (аддитивно) |

Правила и схема — `docs/project/DATA_MODEL.md`.

## 6. Скрипты

| Файл | Назначение | Ограничения |
|---|---|---|
| `scripts/start.sh` | foreground `python -m app`, pid-файл | требует `.venv/bin/python` |
| `scripts/stop.sh` | остановка нашего `python -m app` по pid/cwd, TERM→KILL | не трогает чужие процессы |
| `scripts/docker-entrypoint.sh` | генерация/переиспользование `DEVICE_SECRET`/`WEB_SECRET` | путь `/app/data/.secrets.env` |
| `scripts/dump_ab.py` | экспорт книг из RustDesk Pro/совместимого API | сеть, токен; есть redaction |
| `scripts/repro_handshake.py` | диагностика secure/plain этапов против `hbbs` | нужен protobuf и живой сервер |
| `scripts/hbbs_unblock.py` | снимает блокировку регистраций по IP в `hbbs` (ERR-022); в образе как `/usr/local/bin/hbbs_unblock.py` для агента RustDesk Manager | WORKFLOW §7.1, SEC-029 |
| `scripts/check_keys.py` | отпечатки `id_ed25519.pub` vs client Key | не печатает приватные ключи |
| `scripts/rendezvous_pb2.py` | копия protobuf для диагностики | синхронизировать с `app/shim/rendezvous_pb2.py` |

## 7. Docker / config

| Файл | Что важно |
|---|---|
| `Dockerfile` | multi-stage: Node 22 (на платформе сборщика) → Python 3.13; только `requirements.txt`; код root/read-only, процесс UID 1000; контейнерные `HOST`/`PORT`/`SHIM_*`; `HEALTHCHECK`; `ENTRYPOINT docker-entrypoint.sh` + `CMD python -m app` |
| `.dockerignore` | allow-list контекста сборки: `app/`, `alembic/`, `frontend/` (без `node_modules`/`dist`), `requirements.txt`, entrypoint |
| `docker-compose.yml` | настройки установки с дефолтами в `environment:` (остальные — дефолты кода) (секреты — `${DEVICE_SECRET:-}`/`${WEB_SECRET:-}` из `.env`); порты 8000, 21116 TCP+UDP; volumes `./data`, `./keys:ro`; `host.docker.internal`; read-only rootfs, `cap_drop: ALL` |
| `.dockerignore` | исключает `.env`, `data/`, `logs/`, `*.db`, `frontend/dist`, `.venv`, `node_modules` |
| `config/Caddyfile.example` | диагностический TLS `:8443` + plaintext `:8080`; не production |
| `config/rustdesk-manager.service` | systemd unit, non-root, `ProtectSystem=strict`, RW только `data/`+`logs/` |
| `.env.example` | шаблон настроек установки для нативного запуска, без секретов (полный список — `README.md` «Configuration») |

## 8. Карта задач → файлы

| Задача | Начать с | Проверить вместе |
|---|---|---|
| Новый RustDesk-совместимый эндпоинт | `app/api/rustdesk.py` | `app/schemas/rustdesk.py`, `docs/project/API_REFERENCE.md`, живой клиент |
| Новый внутренний эндпоинт панели | `app/api/v1/<область>.py` | `v1/common.py`, `frontend/src/api.ts`, `types.ts`, `tests/test_api_contracts.py` |
| Изменить права книги | `app/services/ab.py` (`book_access`, `visible_books`) | `tests/test_api_contracts.py`, `tests/test_refactor_regressions.py`; роуты менять не нужно |
| Изменить модель/схему | `app/models/models.py` | новая миграция, `docs/project/DATA_MODEL.md`, существующая БД |
| Presence/heartbeat | `app/services/presence.py`, `app/api/rustdesk.py` | `ab.book_counts`, `v1/common.entry_out`, `Devices.tsx`, `docs/SECURITY.md` (SEC-005) |
| Sysinfo | `app/services/device_info.py`, `app/api/rustdesk.py` | `v1/devices.py`, `pages/devices/DetailDrawer.tsx`, миграция 0004 |
| Discovery | `app/shim/shim.py`, `app/services/discovery*.py` | `app/main.py` lifespan, `v1/devices.py`, `Devices.tsx`, `docs/knowledge/ERRORS.md` |
| KX/протокол | `app/shim/shim.py` | `scripts/repro_handshake.py`, `check_keys.py`, `docs/en.md §6,10`, живой клиент |
| UI-контракт | `frontend/src/api.ts` | `types.ts`, страница, backend |
| Запуск/деплой | `app/__main__.py`, `Dockerfile`, `docker-compose.yml` | `scripts/*`, `docs/development/WORKFLOW.md` |
| Безопасность | `app/core/*`, `app/api/deps.py`, `app/main.py` | `docs/SECURITY.md`, `SECURITY_AUDIT.md`, все пути auth |
| Логи/диагностика | `app/core/logging.py` | stdout/`docker compose logs`; файла `logs/app.log` код не создаёт |

## 9. Файлы, которые часто меняются вместе

- `app/models/models.py` + `alembic/versions/*` + `docs/project/DATA_MODEL.md`.
- `app/api/v1/*.py` + `frontend/src/api.ts` + `frontend/src/types.ts` +
  соответствующая страница.
- `app/shim/shim.py` + `app/shim_supervisor.py` + `app/main.py` lifespan +
  `app/services/discovery*.py`.
- `app/core/config.py` + `.env.example` + `docker-compose.yml` +
  `docs/development/WORKFLOW.md`.
- `app/core/middleware.py` + `app/core/config.py` + `docs/project/ARCHITECTURE.md`
  + `docs/SECURITY.md` при изменении rate limiting.
- `tests/test_heartbeat_rate_limit.py` + `app/core/middleware.py` +
  `app/services/presence.py` + `app/api/rustdesk.py` при изменении heartbeat.
- `tests/test_api_contracts.py` при любом изменении формы ответа `/api/*`
  или `/api/v1/*`.
- `tests/test_sysinfo_upload.py` + `app/services/device_info.py` +
  `app/api/rustdesk.py` при изменении sysinfo/refresh.
- `README.md` + `docs/ru.md` + `docs/en.md` при изменении публичного
  поведения/команд; `docs/DOCKERHUB.md` и `docs/DOCKER.md` — при изменении Docker-запуска,
  переменных, портов или тегов.
