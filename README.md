# MinIO Sync

A self-contained web tool for configuring, controlling and monitoring replication between MinIO clusters.

Автономный веб-инструмент для настройки, контроля и мониторинга репликации между кластерами MinIO.

[English](#english) · [Русский](#русский)

---

## English

Runs as a single Docker container: Python + SQLite + `mc` inside.

### Features

- Connect any number of MinIO clusters (single-node or distributed, any version). Each cluster gets its own tab and a custom name.
- A cluster is added only after a successful connection check: if it fails, no tab is created.
- Replication schemes on the **Synchronization** tab: one card per cluster pair, with a group of buckets and multiple rules per bucket (different prefixes/tags/priorities/flags/bandwidth/storage class/sync). One-way and two-way replication.
- Rule filters: prefix and tags; `delete-marker` is automatically disallowed with tags (MinIO limitation).
- Site replication: separate scheme type, 2+ clusters, all buckets + IAM + configuration, optional ILM expiry, resync and removal.
- Auto-discovery: rules created outside the app are picked up when a cluster is added and periodically afterwards, and immediately become manageable; site replication is detected automatically. Missing rules are marked `missing`. A scheme is imported only when **all its clusters are connected in the UI**; after a cluster is removed from the UI, related schemes are hidden and return once all participants are added back.
- Removing replication from the UI does not change MinIO settings; replication keeps running. The UI removes the minimal required set of clusters and warns/asks for confirmation if they are used by other schemes.
- Pre-create checks: bucket existence and versioning on both sides, with “create bucket” and “enable versioning” buttons.
- Management: pause/enable (bucket replication only), resync, stop. Stopping deletes the actual replication settings from the clusters and removes the scheme from the UI; an administrator may additionally remove participating clusters from the app configuration. Site replication has no pause — only stop/remove. Rules can be edited individually (priority, flags, prefix, tags, storage class, bandwidth, sync, on/off) and deleted one by one.
- Adding buckets/rules to an existing card: the “Add” button opens a form with the cluster pair preselected; new rules are appended to the same scheme.
- Removing a group of rules correctly bypasses the MinIO limitation with shared remote target ARNs.
- Monitoring: queue (pending bytes/objects), replication rate, errors, target availability and latency, replicated volume, size/object divergence per bucket, charts for 1h/6h/24h/7d/30d.
- Detailed `mc replicate status` per rule: target and availability, replicated, errors per hour/total, latency, target rate, and a rule details modal; rules sharing a target ARN are marked “shared across target”.
- **Batch** tab: one-off replication of existing objects between clusters — start, status, progress, cancel, parameters from `mc batch describe`, filters (prefix/dates), retry, snowball; dismiss completed jobs.
- Cluster tab: nodes and drives, capacity, buckets (size, objects, versions, versioning, rules count, usage), bucket creation, enabling versioning, connection settings, cluster removal.
- Usage scanner: speed, current cycle, last completed cycle, objects/min, active paths, per-bucket usage cache freshness; `admin` can change `scanner speed` (`slowest`…`fastest`) with confirmation and audit logging; scanner state is included in scheme diagnostics.
- Heal: background heal monitoring (`mc admin heal <alias>`), erasure sets, drives, MRF; start bucket/prefix heal with `dry-run`, `normal/deep` and `--remove` options (under “Advanced” with a warning and confirmation).
- MinIO load: per-node CPU and RSS (source `/minio/v2/metrics/cluster`), manual refresh.
- Activity indicators on the Synchronization and Batch tabs: a thin animated bar under the label.
- Dark and light themes, header switch, choice saved in the browser.
- UI languages: Russian and English. Switch in the user menu; the current choice is checked and saved in the browser.
- Roles: `viewer` (read-only), `operator` (clusters, schemes, actions), `admin` (plus users, settings, audit log, cluster removal).
- Audit log, configurable polling intervals, history retention and warning thresholds.
- MinIO secrets are encrypted (Fernet), never returned by the API; the `mc` config is generated in tmpfs.

### Quick start

```bash
git clone https://github.com/eduard-v/minio-sync-ui.git
cd minio-sync-ui
docker-compose up -d --build
```

Open `http://<host>:8080`. If Compose is installed as a plugin, use `docker compose` — the commands are equivalent.

First login: **admin / admin**. Change the password immediately (a reminder is shown in the header).

#### Adding a cluster

“+” in the header → name (becomes the tab title), endpoint, access key, secret key, and “skip TLS verification” if needed.

- The endpoint must be reachable **from the container**, not from the browser: `http://minio.example:9000`.
- MinIO admin API permissions are required (`mc admin info`, `mc replicate …`). Prefer a dedicated service account over root.
- The app checks the connection before creating the tab. Errors are shown in the form.

#### Creating replication

On the **Synchronization** tab → “Add replication” (available with ≥2 clusters).

**Bucket replication**
- Source and target are selected by tab names.
- Buckets are added as a list; each gets a set of rules. A per-bucket checklist and create/enable-versioning buttons are shown before creation.
- Multiple rules per bucket are supported: different prefix/tags/priority/flags/bandwidth/storage class/sync.
- “Two-way” creates A→B and B→A rules for every bucket and rule.
- Priority can be left empty — it becomes `max(existing) + 1` (separately for each side and bucket).
- A custom target bucket name is available only for one bucket and a one-way scheme.
- New rules for an existing source → target pair are added to the same card.

**Editing**
- In the expanded rules list — “Edit”, “Details” and “Delete” for each rule.
- The source → target pair of an existing card cannot be changed; a different pair creates a new scheme.
- Adding buckets/rules — via “Add” on the card (the form is prefilled with the cluster pair).

**Site replication**
- Select 2+ clusters; MinIO enables active-active replication of all buckets, IAM and configuration.
- Site monitoring, resync and removal (admin only) are available.

### Settings

Administrator → user menu → “Settings”:

- cluster polling interval (default 20 s);
- bucket statistics refresh (60 s);
- history retention (30 days);
- free space threshold (20%);
- “queue stalled” threshold (15 minutes).

### Data and security

- All state is in `./data` (bind mount): `db.sqlite`, encryption key, session key.
- Backup/migration = copy the `data` directory.
- Access secrets are stored encrypted in the DB; the `mc` config with aliases is generated in `/run` (tmpfs) and is not written to disk.
- The API never returns the secret key; the access key is masked.
- Authentication: login form (signed HttpOnly session) and HTTP Basic. Roles are enforced server-side.
- Designed for an internal network. For external access, put it behind a reverse proxy with HTTPS and access restrictions.

### Closed-network build

```bash
docker build \
  --build-arg MC_IMAGE=registry.example/minio/mc:RELEASE.2025-07-16T15-35-03Z \
  -t minio-sync .
```

Or via Compose environment variables:

```bash
MC_IMAGE=registry.example/minio/mc:RELEASE.2025-07-16T15-35-03Z docker-compose up -d --build
```

- Base image: `python:3.12-slim`.
- `mc` is copied from the specified image; `replicate add/update/remove/resync/status` support is required (mc 2025-07-16+).
- Python dependencies are installed at build time (`fastapi`, `uvicorn`, `cryptography`); configure the PIP index or a mirror in the Dockerfile if needed.

### Architecture

```
app/
  main.py        FastAPI: API, roles, audit, static files
  mc.py          mc config generation, calls, JSON parsers
  collector.py   background polling of clusters and schemes, history
  heal.py        heal status and background task
  db.py          SQLite schema and access
  security.py    passwords (PBKDF2), sessions (HMAC), Fernet
  static/        SPA: HTML/CSS/JS, no CDN
```

- Collector runs in the same process as the API; SQLite in WAL mode.
- Model: `scheme_groups` (bucket/site) + `scheme_rules` (rules) + `group_samples` (history).
- Discovery: replication configuration export per bucket and `mc admin replicate info`; discovered rules and site replication are added automatically.
- All MinIO operations go through `mc --json`; secrets are not passed in argv.
- Charts are rendered as SVG without external libraries.

### Limitations

- MinIO only: it uses the admin API, which other S3-compatible storages do not provide.
- MinIO has no multi-bucket rule: a group is N independent per-bucket rules grouped by the UI.
- Multiple targets for one bucket require separate schemes (source → target pairs).
- A custom target bucket name is supported only for one bucket and one-way replication.
- Site replication replicates all buckets and IAM; there are no per-bucket selections.
- Prefix is set via `replicate export/import` (`mc` 2025-07-16 has no `--prefix` flag); prefix+tags use `Filter.And`. `delete-marker` is disallowed with tags.
- MinIO requires bandwidth limits of at least 100 MB/s; lower values are rejected.
- Bucket size statistics come from the MinIO usage cache and may lag behind reality (updated by the scanner). Live replication queue/errors are exact.
- `resync` is considered active only while its status is not terminal; completed resync is not shown.
- `mc admin heal` is not supported by all MinIO servers/modes: on `XMinioAdminVersionMismatch` the Heal card shows “not supported”.
- Per-rule `mc replicate status` statistics are tracked by target ARN: if several rules share one ARN, their counters are shared.

### Troubleshooting

- **`unable to configure remote target` / “remote target already exists”** — a stale remote target remains on the source from an interrupted attempt. Remove the rules completely: `mc replicate rm --all --force ALIAS/BUCKET` (careful: removes all bucket rules), then recreate the scheme.
- **Cluster does not connect** — check from the container: `docker exec -it minio-sync mc --config-dir /run/minio-sync/mc admin info <alias>`. Make sure DNS/port 9000 are reachable from the container.
- **No chart data** — history starts at launch; wait 1–2 polling cycles.
- **Site replication is not created** — all sites must be reachable from the container at their endpoints, and clusters must not already participate in another site replication. If MinIO responds “this site is already configured for site-replication”, do not recreate it: the scheme appears automatically. The form shows the MinIO reason.
- **Rule marked “missing in MinIO”** — it was deleted externally; the scheme can be removed, and the app will not try to manage a non-existent rule.
- **Size divergence with an empty queue** — replication errors and queue are exact, while bucket sizes come from the MinIO usage cache. The app compares replicated objects with source objects and marks divergence as “cache” (likely usage-cache lag) or “check” (replication really has not caught up). Non-zero errors/queue or the “check” status indicate a real problem.

---

## Русский

Работает как один Docker-контейнер: Python + SQLite + `mc` внутри.

### Возможности

- Подключение любого числа кластеров MinIO (одиночных и распределённых, любых версий). Каждый кластер — отдельная вкладка, имя задаётся при добавлении.
- Добавление кластера только после успешной проверки подключения: не подключился — вкладка не создаётся.
- Схемы репликации на вкладке «Синхронизация»: одна карточка на пару кластеров, внутри — группа бакетов и несколько правил на бакет (разные префиксы/теги/приоритеты/флаги/полоса/storage class/sync). Одно- и двусторонняя репликация.
- Фильтры правил: prefix и tags; при заданных тегах `delete-marker` автоматически запрещён (ограничение MinIO).
- Site replication: отдельный тип схемы, 2+ кластера, все бакеты + IAM + конфигурация, опция ILM expiry, resync и удаление.
- Автообнаружение: правила, созданные вне приложения, подхватываются при добавлении кластера и периодически, сразу становятся управляемыми; site replication обнаруживается автоматически. Исчезнувшие правила помечаются как `missing`. Схема импортируется только когда **все её кластеры подключены в UI**; после удаления кластера из интерфейса связанные схемы скрываются и возвращаются после повторного добавления всех участников.
- Удаление синхронизации из UI: настройки на MinIO не меняются, репликация продолжает работать. Из интерфейса удаляется выбранный минимально необходимый набор кластеров; если они используются в других схемах, интерфейс предупреждает и требует подтверждения.
- Проверка перед созданием схемы: наличие бакетов и версионирования на обеих сторонах, кнопки «создать бакет» и «включить версионирование».
- Управление: пауза/включение (только bucket replication), resync, остановка. При остановке реальные настройки репликации удаляются с кластеров, схема исчезает из UI; администратор может дополнительно удалить участвующие кластеры из конфигурации приложения. Для site replication паузы нет — только остановка/удаление site replication. Правила можно редактировать по одному (приоритет, флаги, prefix, tags, storage class, bandwidth, sync, вкл/выкл) и удалять по одному.
- Добавление бакетов/правил в существующую карточку: кнопка «Добавить» открывает форму с уже выбранной парой кластеров; новые правила дописываются в ту же схему.
- Удаление группы правил корректно обходит ограничение MinIO с общими remote target ARN.
- Мониторинг в ленте: очередь (pending bytes/objects), скорость репликации, ошибки, доступность цели и задержка, объём реплицированного, расхождение размеров и числа объектов по каждому бакету, графики за 1ч/6ч/24ч/7д/30д.
- Подробный статус `mc replicate status` по правилам: цель и её доступность, реплицировано, ошибки за час/всего, задержка, скорость цели, детали правила в отдельном окне; для общих target ARN есть пометка «общие по цели».
- Вкладка «Batch»: разовая batch-репликация существующих объектов между кластерами — запуск, статус, прогресс, отмена, параметры из `mc batch describe`, фильтры (prefix/даты), retry, snowball; закрытие завершённых задач.
- Вкладка кластера: узлы и диски, ёмкость, бакеты (размер, объекты, версии, версионирование, число правил, usage), создание бакетов, включение версионирования, настройки подключения, удаление кластера.
- Сканер usage: скорость, текущий цикл, последний завершённый цикл, объектов/мин, активные пути, свежесть usage-кэша по бакетам; `admin` может менять `scanner speed` (`slowest`…`fastest`) с подтверждением и записью в аудит; состояние сканера входит в чек-лист диагностики схем.
- Heal: мониторинг фонового heal (`mc admin heal <alias>`), erasure sets, диски, MRF; запуск heal бакета/префикса с опциями `dry-run`, `normal/deep` и `--remove` (в блоке «Дополнительно» с предупреждением и подтверждением).
- Нагрузка MinIO: CPU и RSS по нодам (источник `/minio/v2/metrics/cluster`), ручное обновление.
- Индикаторы активности вкладок «Синхронизация» и «Batch»: тонкая анимированная полоска под надписью.
- Тёмная и светлая темы, переключатель в шапке, выбор запоминается в браузере.
- Язык интерфейса: русский и английский. Переключение — в меню пользователя, текущий выбор отмечен галочкой и сохраняется в браузере.
- Роли: `viewer` (только чтение), `operator` (кластеры, схемы, действия), `admin` (плюс пользователи, настройки, журнал, удаление кластеров).
- Аудит действий, настройка интервалов опроса, хранения истории и порогов предупреждений.
- Секреты MinIO шифруются (Fernet), в API не отдаются; конфиг `mc` генерируется в tmpfs.

### Быстрый старт

```bash
git clone https://github.com/eduard-v/minio-sync-ui.git
cd minio-sync-ui
docker-compose up -d --build
```

Откройте `http://<хост>:8080`. Если compose установлен плагином, используйте `docker compose` — команды аналогичны.

Первый вход: **admin / admin**. Сразу смените пароль (в шапке висит напоминание).

#### Добавление кластера

Кнопка «+» в шапке → имя (станет названием вкладки), endpoint, access key, secret key, при необходимости «не проверять TLS».

- Endpoint должен быть доступен **из контейнера**, а не из браузера: `http://minio.example:9000`.
- Нужны права admin API MinIO (`mc admin info`, `mc replicate …`). Лучше отдельная сервисная учётная запись, а не root.
- Приложение проверяет подключение до создания вкладки. Ошибка показывается в форме.

#### Создание синхронизации

На вкладке «Синхронизация» → «Добавить синхронизацию» (доступно при ≥2 кластерах).

**Bucket replication**
- Источник и приёмник выбираются по названиям вкладок.
- Бакеты добавляются списком; для каждого создаётся набор правил. Перед созданием показывается чек-лист по каждому бакету и кнопки создания/включения версионирования.
- Правил на бакет может быть несколько: отличаются prefix/теги/приоритет/флаги/полоса/storage class/sync.
- «Двусторонняя» создаёт правила A→B и B→A для каждого бакета и правила.
- Приоритет можно оставить пустым — будет `max(существующих) + 1` (отдельно для каждой стороны и бакета).
- Своё имя целевого бакета — только для одного бакета и односторонней схемы.
- Новые правила для уже существующей пары «источник → приёмник» добавляются в ту же карточку.

**Редактирование**
- В раскрытом списке правил — «Изменить», «Подробнее» и «Удалить» для каждого правила.
- Пара «источник → приёмник» у существующей карточки не меняется; для другой пары создаётся новая схема.
- Добавление новых бакетов/правил — через «Добавить» на карточке (форма предзаполнена парой кластеров).

**Site replication**
- Выберите 2+ кластера; MinIO включит active-active репликацию всех бакетов, IAM и конфигурации.
- Доступны мониторинг сайтов, resync и удаление (только admin).

### Настройки

Пользователь-администратор → меню пользователя → «Настройки»:

- интервал опроса кластеров (по умолчанию 20 с);
- обновление статистики бакетов (60 с);
- срок хранения истории (30 дней);
- порог свободного места (20%);
- «очередь стоит» (15 минут).

### Данные и безопасность

- Всё состояние — в `./data` (bind mount): `db.sqlite`, ключ шифрования, ключ сессий.
- Бэкап/перенос = копия каталога `data`.
- Секреты доступа хранятся в БД зашифрованными; конфиг `mc` с алиасами создаётся в `/run` (tmpfs) и не попадает на диск.
- API не возвращает secret key; access key отдаётся маскированно.
- Аутентификация: форма входа (подписанная HttpOnly-сессия), также принимается HTTP Basic. Роли проверяются на сервере.
- Инструмент рассчитан на внутреннюю сеть. Для внешнего доступа ставьте reverse-proxy с HTTPS и ограничением доступа.

### Сборка в закрытом контуре

```bash
docker build \
  --build-arg MC_IMAGE=registry.example/minio/mc:RELEASE.2025-07-16T15-35-03Z \
  -t minio-sync .
```

Или через переменные окружения compose:

```bash
MC_IMAGE=registry.example/minio/mc:RELEASE.2025-07-16T15-35-03Z docker-compose up -d --build
```

- Базовый образ: `python:3.12-slim`.
- `mc` копируется из указанного образа; нужна поддержка `replicate add/update/remove/resync/status` (mc 2025-07-16+).
- Python-зависимости ставятся при сборке (`fastapi`, `uvicorn`, `cryptography`); при необходимости настройте PIP-индекс в Dockerfile или зеркало.

### Архитектура

```
app/
  main.py        FastAPI: API, роли, аудит, статика
  mc.py          генерация конфига mc, вызовы, парсеры JSON
  collector.py   фоновый опрос кластеров и схем, история
  heal.py        статус и фоновая задача heal
  db.py          SQLite-схема и доступ
  security.py    пароли (PBKDF2), сессии (HMAC), Fernet
  static/        SPA: HTML/CSS/JS без CDN
```

- Коллектор в одном процессе с API; SQLite в WAL.
- Модель: `scheme_groups` (bucket/site) + `scheme_rules` (правила) + `group_samples` (история).
- Discovery: экспорт replication-конфигурации по бакетам и `mc admin replicate info`; найденные правила и site replication заводятся автоматически.
- Все операции с MinIO — через `mc --json`; секреты не попадают в argv.
- Графики — собственный SVG-рендер, без внешних библиотек.

### Ограничения

- Только MinIO: используется admin API, у других S3-совместимых его нет.
- Мультибакетного правила в MinIO нет: группа — это N независимых per-bucket правил; интерфейс их группирует.
- Несколько целей для одного бакета — отдельные схемы (пары «источник → приёмник»).
- Своё имя целевого бакета поддерживается только для одного бакета и one-way.
- Site replication реплицирует все бакеты и IAM; выборочных бакетов нет.
- Prefix задаётся через `replicate export/import` (в `mc` 2025-07-16 нет флага `--prefix`); комбинация prefix+tags — через `Filter.And`. При тегах `delete-marker` запрещён.
- MinIO требует ограничение полосы не меньше 100 МБ/с; меньшие значения он отклоняет.
- Статистика размера бакета берётся из usage-кэша MinIO и может отставать от реального состояния (обновляется сканером). Оперативная очередь/ошибки репликации — точные.
- `resync` считается активным только при незавершённом статусе; завершённый не показывается.
- `mc admin heal` поддерживается не всеми серверами/режимами MinIO: при `XMinioAdminVersionMismatch` карточка Heal показывает «не поддерживается».
- Статистика `mc replicate status` по правилам ведётся по target ARN: если несколько правил ведут на один ARN, счётчики для них общие.

### Диагностика

- **`unable to configure remote target` / «remote target already exists»** — на источнике остался удалённый target от прерванной попытки. Удалите правила полностью: `mc replicate rm --all --force ALIAS/BUCKET` (осторожно: удалит все правила бакета), затем создайте схему заново.
- **Не подключается кластер** — проверьте из контейнера: `docker exec -it minio-sync mc --config-dir /run/minio-sync/mc admin info <alias>`. Убедитесь, что DNS/порт 9000 доступны из контейнера.
- **Нет данных на графиках** — история начинается с момента запуска; подождите 1–2 цикла опроса.
- **Site replication не создаётся** — все сайты должны быть доступны из контейнера по указанным endpoint, а кластеры не должны уже участвовать в другой site replication. Если MinIO отвечает «this site is already configured for site-replication», повторно создавать не нужно: схема появляется автоматически. В форме показывается причина MinIO.
- **Правило помечено «нет в MinIO»** — оно удалено извне; схему можно удалить, приложение не будет пытаться управлять несуществующим правилом.
- **Расхождение размеров при нулевой очереди** — ошибки и очередь репликации точные, а размеры бакетов берутся из usage-кэша MinIO. Приложение сравнивает число реплицированных объектов с числом объектов источника и помечает расхождение как «кэш» (вероятное отставание usage-кэша) либо «проверить» (репликация действительно не догнала). Реальную проблему показывают ненулевые ошибки/очередь или статус «проверить».
