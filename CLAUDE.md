# CLAUDE.md

WMS (Warehouse Management System): учёт товаров на складе. Бэкенд на FastAPI + async SQLAlchemy + PostgreSQL, фронтенд на React 19 + Vite. Интерфейс и общение с пользователем — на русском.

Подробности: [README.md](README.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (рабочий запуск `docker-compose.prod.yml`, резервные копии), [docs/USER_GUIDE.md](docs/USER_GUIDE.md) (руководство пользователя; при изменении интерфейса обновлять), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API.md](docs/API.md), [docs/DATABASE.md](docs/DATABASE.md), [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md), [docs/PLATFORM.md](docs/PLATFORM.md) (план: главное меню и отдельные сервисы, пока не начат).

План работ — [docs/TODO.md](docs/TODO.md). Владелец хочет двигаться маленькими шагами: один пункт плана за раз, после каждого — проверка и отметка `[x]` в плане.

## Команды

Все команды бэкенда запускаются из корня репозитория: `.env` читается по относительному пути.

```bash
# Бэкенд (http://localhost:8000, Swagger на /docs)
source venv/bin/activate
uvicorn app.main:app --reload

# Миграции
alembic upgrade head
alembic revision --autogenerate -m "описание"

# Администратор: создаёт его или меняет пароль по ADMIN_USERNAME / ADMIN_PASSWORD из .env
python scripts/create_admin.py

# Фронтенд (http://localhost:5173)
cd frontend
npm install
npm run dev
npm run lint     # oxlint
npm test         # тесты чистой логики фронтенда (встроенный node --test)
npm run build
```

Через Docker (PostgreSQL + бэкенд + фронтенд, код подключён томами, миграции при старте):

```bash
docker compose up --build
docker compose exec backend python scripts/create_admin.py
docker compose exec backend alembic revision --autogenerate -m "описание"
docker compose up -d db      # только база, остальное локально
```

Compose берёт `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `JWT_SECRET`, `ADMIN_USERNAME`, `ADMIN_PASSWORD` из `.env` (образец — `.env.example`) и сам подставляет бэкенду `DATABASE_URL` с хостом `db`.

Тесты бэкенда — pytest в `tests/`, запускаются в контейнере:

```bash
docker compose exec backend pytest            # весь набор
docker compose exec backend pytest tests/test_cutting.py -k suggest
docker compose exec frontend npm test         # тесты логики фронтенда
```

Тесты работают на отдельной базе `<имя основной>_test` на том же сервере PostgreSQL: она создаётся при первом запуске, таблицы пересобираются из моделей, перед каждым тестом очищаются. Рабочие данные не затрагиваются. У фронтенда тестами покрыта только чистая логика (файлы `*.test.js` рядом с кодом, встроенный `node --test`, без дополнительных пакетов); сами страницы проверять в браузере. Логику, которую можно проверить без браузера, выносить из компонентов в отдельные модули, как `recentCuts.js`.

**Требование владельца (15.11.2026):** после каждой новой функции писать на неё тесты и прогонять весь набор; шаг не считается сделанным, пока набор не зелёный.

## Структура

```
app/
  main.py                  # FastAPI-приложение, CORS, подключение роутеров
  core/                    # config (pydantic-settings), db (async engine), jwt, security, rate_limit (попытки пароля)
  middleware/auth.py       # проверка Bearer-токена на всех путях, кроме публичных
  api/deps.py              # get_current_user (подключён ко всем роутерам), require_admin
  core/errors.py           # DomainError, NotFoundError — ошибки бизнес-правил
  api/routers/             # auth, users, activity, products, locations, materials, orders, stock_items, cuts, assemblies, customers, imports, maintenance, actions (мои действия и отмена)
  repo/crud.py             # запросы к БД: users, products, product_types, locations
  repo/stock.py            # материалы, заказы, заготовки (поштучный учёт)
  repo/cutting.py          # резка: plan_cut, cut_item, cut_many, подбор (suggest_sources), раскладка (pack_pieces), journal_missing
  repo/activity.py         # журнал действий: add_event (без commit), list_events; части сборки и документа (parts_of, parent_of)
  repo/low_stock.py        # «Заканчивается»: минимумы материалов (мм свободных кусков) и товаров, GET /low-stock
  repo/gates.py            # «Сборка 2»: шаблон ворот (формулы из gate-calculator) и сопоставление строк со справочником, POST /gates/bill
  repo/quick_lengths.py    # частые длины материалов из журнала (кнопки на сайте), GET /materials/quick-lengths
  repo/undo.py             # отмена действий целиком и по частям: recent, view, undo; кто и когда может отменять
  repo/inventory.py        # приход и расход штучных товаров (receive_product, issue_product) с записью в movements
  repo/maintenance.py      # очистка базы по группам (clear_database), с паролем администратора
  repo/assembly.py         # сборка: предпросмотр (plan_assembly) и завершение одной транзакцией (create_assembly)
  repo/customers.py        # заказчики: поиск по телефону и имени, телефон хранится цифрами (normalize_phone)
  repo/spec_parser.py      # чтение спецификации поставщика (xlsx/xlsm) без БД и без сторонних библиотек
  repo/document_import.py  # приход по документу: предпросмотр и подтверждение одной транзакцией
  models/Alchemy_models.py # все ORM-модели и Base
  schemas/                 # Pydantic-схемы: user, product (+ location), stock, inventory, assembly
alembic/versions/          # миграции
scripts/create_admin.py
tests/conftest.py          # фикстуры: тестовая база, client, admin, worker, material, receive
tests/test_*.py            # тесты: резка и подбор, раскладка, отмена резки, заготовки, товары, сборка, вход и права, журнал
frontend/src/App.jsx       # маршруты, вход, главная, пользователи
frontend/src/api.js        # вызовы API, сессия (токен и пользователь в localStorage)
frontend/src/hooks.js      # useList, useAction — общая логика страниц
frontend/src/labels.js     # русские названия ролей и статусов
frontend/src/recentCuts.js # недавние резки для быстрого повтора (localStorage), с тестами
frontend/src/assembly2.js  # «Сборка 2»: черновик, состав → черновик сборки (assemblyDraft.js), маршрут по складу, с тестами
frontend/src/lowStock.js   # «Заканчивается»: тексты, ввод минимума, предупреждения после сборки, с тестами
frontend/src/lengthInput.js # разбор длины, как её вводят («2700», «2,7 м», «270 см»), с тестами
frontend/src/stockCut.js   # резка на склад: список кусков (тот же черновик, что у сборки), тело POST /cuts/batch, с тестами
frontend/src/undoText.js   # тексты отмены: причины, вопрос перед отменой, подписи кнопок, с тестами
frontend/src/pagination.js # расчёт страниц длинных списков, с тестами
frontend/src/navigation.js # разделы сайта и их страницы, с тестами
frontend/src/journalText.js # текст записей журнала (резки, товары, сборки), с тестами
frontend/src/productOptions.js # подпись товара в списках (название · тип) и группировка по типу, с тестами
frontend/src/assemblyDraft.js # черновик сборки (localStorage), запросы к /assemblies, с тестами
frontend/src/assemblyDeck.js # колода карточек сборки (заказчик, материалы, типы товаров, итог) и свой порядок работника, с тестами
frontend/src/importText.js # тексты предпросмотра и итогов прихода по документу, с тестами
frontend/src/tableLabels.js # подписи колонок в ячейках таблицы (data-label) для вида на телефоне, с тестами
frontend/src/components/   # Layout (разделы и вкладки), Messages (ошибка / успех), AssemblyCards (карточки сборки),
                           # ChoiceNotes («Нет на месте» и «Подобрать заново»), ActionCard (действие с отменой), RecentActions (RecentActions на главной, LastAction после действия),
                           # Clients (ClientForm, NewClient, ClientPicker), LengthField и QuickLengths (поле длины и кнопки частых длин), Table (таблица, на телефоне — карточки строк)
frontend/src/pages/        # остатки: StockPage, ProductsPage, CutPage (резка на склад); приход: ReceiveStockPage, ReceiveProductsPage;
                           # приход по документу: ImportDocumentPage;
                           # расход: AssemblyPage, Assembly2Page, IssuePage; ClientsPage; CatalogPage; админ: ProductTypesPage, JournalPage, ClearDatabasePage
```

## Правила работы с кодом

- **Слои.** Роутер принимает и валидирует запрос, вызывает функцию из `app/repo/`, возвращает Pydantic-схему. SQL-запросы в роутерах не писать. Каталог `app/service/` пуст.
- **Два вида учёта.** Штучные товары — `products` с количеством. Всё, что режется, — `stock_items`: одна строка на физическую заготовку, длины в целых миллиметрах. Заготовки не удаляются, а меняют статус (`in_stock`, `reserved`, `used`, `cut`, `scrap`, `cancelled`); на этом держится история происхождения. Отмена резки (`cancel_cut`) тоже ничего не удаляет: исходник возвращается в прежний статус, куски становятся `cancelled`. Длину можно править только у принятой целой заготовки, у кусков из резки она следует из инварианта.
- **Потери на рез по умолчанию не учитываются** (`kerf_mm = 0`, решение владельца от 15.11.2026): 7000 мм на 3000 + 3000 дают остаток ровно 1000. Учёт включается для отдельного материала полем «Ширина реза» в справочнике; логика `plan_cut` для ненулевого реза сохранена.
- **Инвариант резки:** длина исходной заготовки = сумма длин результатов + `kerf_loss_mm`. Любое изменение `app/repo/cutting.py` должно его сохранять. Фронтенд раскрой не считает: предпросмотр приходит от `POST /cuts/suggest`.
- **Подбор заготовки** (`suggest_sources`) ранжирует по правилу best fit: меньше остаток — выше. Это решение владельца от 15.11.2026 («сначала самые экономные»). Подбор ищет одну заготовку под все куски; если такой нет или раскладка экономнее (`split_is_better`: меньше потерь, затем меньше кусков на складе — «доедать остатки», решение владельца от 27.11.2026), `plan_multi_cut` раскладывает куски по нескольким (`pack_pieces`, эвристика first fit decreasing), а `cut_many` режет их одной транзакцией.
- **Резка без commit.** Логика резки живёт в `_apply_cut`, который не делает commit; `cut_item` и `cut_many` — обёртки с commit. Новый код, режущий заготовки, должен вызывать `_apply_cut` внутри своей транзакции.
- **Сборка.** Всё, что берётся для одного изделия, — `assemblies`; резки и движения товаров ссылаются на неё через `assembly_id`. Завершение (`create_assembly`) режет через `_apply_cut` и списывает через `inventory.apply_quantity_change` (оба без commit) в одной транзакции; повторная отправка с тем же `client_key` возвращает уже сохранённую сборку. У новой сборки обязателен заказчик (`customer_id`, решение владельца от 04.12.2026). Свой порядок карточек сборки у каждого работника хранится в `users.assembly_card_order` (`/assemblies/card-order`). На странице сборки прокручивается только сама страница (у карточек нет своей прокрутки), а доводка до карточки — в JS (`settleOffset` в `assemblyDeck.js`, `useDeckScroll` в `AssemblyPage.jsx`). CSS `scroll-snap` и высоту в `dvh` там не использовать: на телефоне экран дёргался и сам перелистывал (проверка владельца 04.12.2026). Режутся только заготовки `in_stock`, как в предпросмотре. Отмена сборки — через `/actions` (`repo/undo.py`), целиком или по частям. Работник может поправить раскрой: `exclude_item_ids` / `prefer_item_ids` в `POST /assemblies/plan` (`plan_multi_cut` с `exclude_ids` / `prefer_ids`), а ненайденные заготовки (`missing_item_ids`) при завершении пишутся в журнал как `missing`, сами заготовки не меняются (решение владельца от 19.11.2026).
- **Один способ резать** (решение владельца от 16.12.2026). Резка для работы — только в «Сборке» (у неё есть заказчик). Страница `/cut` — «Резка на склад» в разделе «Склад»: все куски идут на склад (`used: false`), трубы подбираются той же карточкой `MaterialCard` (`forStock`) через `POST /assemblies/plan`, режутся `POST /cuts/batch` с `missing_item_ids`. API `/cuts` по-прежнему принимает `used: true`. Кусок на склад не планируется из заготовки ровно его длины (`plan_multi_cut` пропускает её, `same_length_items`): это была бы та же заготовка с новым номером. Новый способ выбора трубы делать в `MaterialCard`, чтобы он был на обеих страницах.
- **«Сборка 2»** (проба с 16.12.2026, решения владельца в docs/TODO.md, п. 15). Старую «Сборку» (`AssemblyPage.jsx`, `AssemblyCards.jsx` в части сборки, `assemblyDraft.js`) не менять: она — запасной вариант. «Сборка 2» только считает состав (`repo/gates.py`, код, не база) и превращает его в обычный черновик сборки (`toAssemblyDraft`), раскрой и сохранение — общие (`/assemblies`). Шаблон и сопоставление со справочником будут меняться, выбор мотора по весу — позже (нужны веса).
- **Минимум на складе** (решение владельца от 17.12.2026). Минимум задаёт только администратор (`PUT /materials/{id}/minimum` в мм, `PUT /products/{id}/minimum` в единицах товара, `require_admin`). Материал считается по сумме длин свободных (`in_stock`) кусков, зарезервированные не считаются. Предупреждения: `GET /low-stock` (главная, пометки в «Складе») и `left_after_mm` в плане сборки (`warningsAfter` в `lowStock.js`). Сборку предупреждение не останавливает.
- **Ввод длины** (решение владельца от 16.12.2026). Длину на сайте вводят через `LengthField` и разбирают `parseLength` (`lengthInput.js`), а не `type="number"`: число с запятой или точкой без единицы — метры, целое без единицы — миллиметры, понимаются «м», «см», «мм». На сервер уходят целые миллиметры. Частые длины (`useQuickLengths` в `hooks.js`) считаются по журналу, ничего настраивать не надо; в карточке материала нажатие сразу добавляет кусок, в приходе — только заполняет поле.
- **Единица товара.** У товара есть `unit`: `шт`, `пар` или `кмт`. Количество хранится как пришло: 100 пар — это `quantity = 100, unit = "пар"`, не 200. На сайте количество показывать через `amount()` из `productOptions.js`, в журнал единица пишется в `details.unit`.
- **Приход по документу.** Спецификация поставщика читается `spec_parser` (без БД), сопоставляется по коду поставщика (`sku`) и принимается `document_import.confirm_import` одной транзакцией. Подтверждение заново читает файл, строкам из браузера не доверяет. Один документ (номер + дата или тот же файл) принимается один раз. Тесты — на обезличенных копиях настоящих спецификаций в `tests/fixtures/spec_sample_*.xlsm` (делаются `scripts/anonymize_spec.py`: без реквизитов, цен и макросов). Настоящие документы поставщика в git не класть: в них банковские реквизиты и цены; `docs/import_docs/` в `.gitignore`.
- **Журнал действий.** Запись в `activity_log` добавлять через `activity.add_event` в той же транзакции, что и само действие, до его `commit`.  Отдельный commit для журнала не делать: запись должна откатываться вместе с действием. Новое действие — новая константа в `repo/activity.py` и строка в таблице в `docs/DATABASE.md`. Удаления в журнал не пишутся (решение владельца от 15.11.2026).
- **Отмена действий** (`repo/undo.py`, `/actions`). Единица отмены — запись журнала: действие (приход, резка, товар, сборка, документ) или его часть (запись резки или товара сборки, строка документа, заготовка прихода). Ничего не удаляется: заготовки → `cancelled`, товарам — движение `undo`, записи — `undone_at` / `undone_by_id`, плюс запись `undo`. Сборка и документ отмечаются отменёнными, когда отменены все их части (`activity.close_parent`); отменённый документ можно принять заново (уникальность `document_imports` — только при `cancelled_at IS NULL`). Работник отменяет только свои действия за сегодня (полночь по `WORK_UTC_OFFSET_HOURS`), администратор — любые (решение владельца от 15.12.2026). Новое действие, которое работник делает руками, должно уметь отменяться: добавить его в `UNDOABLE`, в `blocked` и `_apply`, тексты — в `undoText.js`. `cancel_cut` тоже отмечает журнал, через `apply_cancel_cut` (без commit).
- **Время.** В базе время хранится в UTC без смещения, владелец работает в поясе UTC+4. Схема, отдающая время на сайт, должна добавлять `+00:00` (как `ActivityEventRead`), а фильтры по датам — приводиться к UTC (`_to_db_time` в `routers/activity.py`). Иначе страница покажет время со сдвигом на 4 часа.
- **Ошибки в `repo`.** Бросать `DomainError` / `NotFoundError` из `app/core/errors.py`, а не `HTTPException`; обработчик в `main.py` превращает их в ответ.
- **Перечитывание после commit.** У сессии `expire_on_commit=False`, поэтому объект, уже лежащий в сессии, хранит старые значения связей. Запрос, который должен вернуть свежие связи, выполнять с `.execution_options(populate_existing=True)`, как в `stock.get_item`.
- **Только async.** Сессия — `AsyncSession` через `Depends(get_db)`; запросы в стиле SQLAlchemy 2.0 (`select(...)`, `await db.execute(...)`).
- **Связи загружать явно.** В async-режиме ленивая загрузка падает. Если схема ответа содержит вложенные объекты (`ProductRead.product_type`, `.location`), в запросе нужен `joinedload`, как в `get_all_products`.
- **Изменение моделей = миграция.** После правки `Alchemy_models.py` создать ревизию через `alembic revision --autogenerate` и просмотреть её вручную. Для внешних ключей задавать имя ограничения явно: в ревизии `79c14ac440ea` стоит `None`, из-за чего её `downgrade` не сработает.
- **Новый роутер** нужно подключить в `app/main.py` через `include_router` с `dependencies=authenticated`, иначе он примет токен отключённого пользователя. Если эндпоинт должен быть доступен без токена, добавить путь в список в `app/middleware/auth.py`.
- **Права.** Роли — `admin` и `worker`. Для действий только администратора использовать `Depends(require_admin)`. Скрытие кнопок во фронтенде защитой не считается.
- **Проверка пароля.** Каждое место, где сервер сверяет пароль (вход, очистка базы), проходит через ограничитель из `app/core/rate_limit.py`: `hit` до проверки, `reset` / `undo` после верного пароля, при паузе — 429 с `Retry-After`. Счётчики в памяти, поэтому бэкенд запускается одним процессом uvicorn. Минимальная длина нового пароля — `MIN_PASSWORD_LENGTH` (10) из `app/core/security.py`, на фронтенде — то же число в `labels.js`.
- **Очистка склада товары не удаляет.** Группа «Склад» в `clear_database` обнуляет `products.quantity`, а сами строки `products` (название, `sku`, единица, тип) удаляются только вместе со справочниками: закончившийся товар потом пополняют выбором из списка (решение владельца от 27.11.2026).
- **Пользователей не удалять**, а отключать через `is_active`: на них ссылаются `cut_operations.user_id` и `stock_items.created_by_id`.
- **Автор действия.** Эндпоинт, который что-то создаёт, берёт пользователя через `Depends(get_current_user)` и передаёт его `id` в `repo`. У заготовки автор — `created_by_id`: кто принял её на склад или сделал резку, из которой она получилась.
- **БД — только PostgreSQL**: используется `JSONB` и драйвер `asyncpg`.
- **Новая страница фронтенда** — отдельный файл в `frontend/src/pages/`, маршрут в `App.jsx`, запись в нужный раздел в `navigation.js` (по нему строятся шапка, вкладки и главная). Списки загружать через `useList`, действия выполнять через `useAction`, как в `pages/ProductsPage.jsx`. Файл с компонентами не должен экспортировать ничего, кроме компонентов (правило oxlint), константы класть в `labels.js`.
- **Таблицы и телефон.** Таблицу данных делать через `<Table>` из `components/Table.jsx` внутри `<div className="table-wrap">`, а не голым `<table className="table">`. На экране до 600 px строка становится карточкой, а подпись к значению берётся из `<th>` той же колонки (`tableLabels.js` пишет её в `data-label`; `<th>` у колонки с кнопками оставлять пустым). Длинному тексту в ячейке давать класс `wrap` или `note`: на телефоне он идёт под подписью с левого края. После правки вёрстки проверять страницу при ширине 375 px: `document.documentElement.scrollWidth` должен быть равен ширине экрана.
- **Фронтенд.** Запросы делать через `api()` из `frontend/src/api.js`, а не через `fetch` напрямую: она добавляет токен и обрабатывает 401. Адрес API задаётся в `VITE_API_URL` (по умолчанию `http://localhost:8000`). CORS на бэкенде разрешает только `http://localhost:5173`. В Docker `VITE_API_URL=/api`: Vite пересылает запросы бэкенду (`frontend/vite.config.js`), порт 5173 открыт для локальной сети, чтобы проверять сайт с телефона (`http://<адрес компьютера>:5173`); бэкенд и база остаются на `localhost`. Страница по адресу в сети открыта по http, браузер не считает её защищённой: API, требующие HTTPS (`crypto.randomUUID`, буфер обмена), нужны с запасным вариантом, как `newKey` в `assemblyDraft.js`.
- **Секреты.** `.env` в git не попадает. Значения из него не выводить и не коммитить. `JWT_SECRET` — не короче 32 случайных символов: иначе бэкенд не запустится (`app/core/config.py`).

## Что нужно знать заранее

Полный список с объяснениями — в [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md). Самое важное:

- Окружение собрано под Python 3.14. При обновлении зависимостей проверять совместимость с ним: `asyncpg` ниже 0.32 и `sqlalchemy` ниже 2.0.57 из прежнего `requirements.txt` на 3.14 не работали. FastAPI 0.164 со Starlette 1.10 (18.11.2026) ставятся в venv на 3.14, тесты прогнаны в контейнере.
- PostgreSQL на машине разработчика не установлен, база работает только в Docker (`docker compose up -d db`).
- Во фронтенде есть приход заготовок, резка, товары и справочники. Заказов, резерва и истории заготовки там нет: для них есть только API. Привязку кусков к заказу при резке владелец отложил на потом (решение от 15.11.2026).
- `AuthMiddleware` должен добавляться в `main.py` раньше `CORSMiddleware` и возвращать `JSONResponse`, а не бросать `HTTPException`: исключение из middleware превращается в 500.
- Открытой регистрации нет: первого администратора создаёт `scripts/create_admin.py`, остальных — администратор.
- Работник (`worker`) пока может всё, кроме управления пользователями, журнала и типов товаров (создание и удаление типов — `require_admin`, решение владельца от 16.11.2026).
