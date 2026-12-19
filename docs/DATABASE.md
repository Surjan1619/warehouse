# База данных

PostgreSQL, драйвер `asyncpg`. Все модели описаны в `app/models/Alchemy_models.py`.

## Связи

Штучные товары (учёт по количеству):

```
product_types 1 ──── * products * ──── 1 locations
                         │
                         1
                         │
                         *
                     movements
```

Поштучный учёт того, что режется:

```
materials 1 ──── * stock_items * ──── 1 orders
                     │  ▲   │
     parent_id ──────┘  │   └──── * ──── 1 locations
     (сама на себя)     │
                        │ cut_operation_id (кто её создал)
                        │
                  cut_operations ──── source_item_id ───▶ stock_items
                        │
                        * ──── 1 users
```

Сборка связывает резки и движения штучных товаров, сделанные для одного изделия:

```
assemblies 1 ──── * cut_operations      (cut_operations.assembly_id)
           1 ──── * movements           (movements.assembly_id)
           * ──── 1 users
           * ──── 1 customers           (assemblies.customer_id)
```

Документ поставщика, загруженный из файла Excel, связывает принятые по нему заготовки и движения товаров:

```
document_imports 1 ──── * stock_items   (stock_items.document_import_id)
                 1 ──── * movements     (movements.document_import_id)
                 * ──── 1 users
```

`users` связана с `cut_operations` (кто резал) и `stock_items` (кто создал запись).

## Таблицы

### `users`

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `username` | varchar(50) | уникальный, индекс |
| `password_hash` | varchar(255) | passlib `sha256_crypt` |
| `role` | varchar(50) | `admin` или `worker` |
| `is_active` | boolean | по умолчанию `true`; отключённый пользователь не может войти |
| `assembly_card_order` | jsonb | nullable; свой порядок карточек сборки у работника: `["t1", "m12", …]` (`m` — материал, `t` — тип товаров, `t0` — без типа). `null` — порядок программы |

### `product_types`

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `name` | varchar(100) | уникальный |
| `required_attributes` | JSONB | nullable; какие характеристики обязательны для товаров этого типа. При создании товара не проверяется |

### `locations`

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `name` | varchar(50) | уникальный |
| `capacity` | integer | nullable; заполненность не проверяется |

### `products`

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `name` | varchar(100) | nullable в БД, но обязателен в схеме `ProductRead` |
| `length`, `width`, `thickness`, `weight` | float | nullable |
| `shape` | varchar(50) | nullable |
| `quantity` | integer | nullable |
| `min_quantity` | integer, NULL | минимум на складе в единицах товара: предупреждать, когда `quantity` меньше; задаёт администратор, NULL — не предупреждать |
| `unit` | varchar(10) | `шт`, `пар` или `кмт`, по умолчанию `шт`. Что считается одной единицей: 100 пар хранятся как 100, а не как 200 |
| `sku` | varchar(50) | nullable, уникальный (`uq_products_sku`); код поставщика («Код» в спецификации), по нему строки документа находят товар |
| `product_type_id` | integer | FK → `product_types.id`, nullable |
| `location_id` | integer | FK → `locations.id`, nullable |

### `movements`

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `product_id` | integer | FK → `products.id`, обязателен |
| `change_type` | varchar(50) | `receive` (приход), `issue` (расход); в старых записях могут быть `sale`, `purchase` |
| `quantity_changed` | integer | со знаком: расход отрицательный |
| `created_at` | timestamp | `now()` на стороне БД |
| `user_id` | integer | FK → `users.id` (`fk_movements_user_id`), nullable; кто изменил количество |
| `assembly_id` | integer | FK → `assemblies.id` (`fk_movements_assembly_id`), nullable, индекс; для какой сборки выдан товар |
| `document_import_id` | integer | FK → `document_imports.id` (`fk_movements_document_import_id`), nullable, индекс; по какому документу поставщика пришёл товар |

У внешнего ключа `movements.product_id` нет каскада. Товар с историей движений `delete_product` не удаляет и отвечает 409, чтобы история прихода и расхода не пропала.

### `assemblies`

Сборка — всё, что взято со склада для одного изделия (например, ворот): резки и выданные штучные товары. Создаётся одной транзакцией вместе с ними (`repo/assembly.py`).

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `name` | varchar(150) | nullable; что собирали |
| `note` | varchar(500) | nullable |
| `client_key` | varchar(64) | уникальный; ключ черновика из браузера, повторная отправка того же черновика возвращает уже сохранённую сборку |
| `user_id` | integer | FK → `users.id` (`fk_assemblies_user_id`), nullable, индекс; кто собирал |
| `customer_id` | integer | FK → `customers.id` (`fk_assemblies_customer_id`), nullable, индекс; для кого. API требует его у новой сборки, у старых — `null` |
| `created_at` | timestamp | `now()`, индекс |

### `customers`

Заказчики сборок (`repo/customers.py`). Заводятся один раз и находятся по телефону.

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `kind` | varchar(10) | `person` (клиент) или `company`; `ck_customers_kind`, по умолчанию `person` |
| `name` | varchar(150) | имя или название компании |
| `phone` | varchar(20) | уникальный; только цифры в местном виде (`091123456`), см. `normalize_phone` |
| `address` | varchar(300) | куда ставить |
| `note` | varchar(500) | nullable |
| `created_at` | timestamp | `now()` |

### `document_imports`

Спецификация поставщика, принятая на склад из файла Excel (`repo/document_import.py`). Хранится, чтобы одну поставку нельзя было принять дважды, в том числе её копию в другой валюте.

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `number` | varchar(50) | nullable; номер спецификации, например `618E/7` |
| `doc_date` | date | nullable; дата спецификации |
| `supplier` | varchar(255) | nullable; поставщик из шапки документа |
| `filename` | varchar(255) | nullable; имя загруженного файла |
| `file_sha256` | varchar(64) | хэш файла; уникален среди неотменённых документов (`uq_document_imports_file_sha256`) |
| `user_id` | integer | FK → `users.id` (`fk_document_imports_user_id`), nullable, индекс; кто принял |
| `created_at` | timestamp | `now()`, индекс |
| `cancelled_at` | timestamp | nullable; когда отменены все строки документа (`repo/undo.py`) |

Пара `number` + `doc_date` уникальна (`uq_document_imports_number_date`). Документ без номера отличается только хэшем файла. Оба индекса уникальны только среди документов с `cancelled_at IS NULL`: отменённый документ можно принять заново.

### `materials`

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `name` | varchar(100) | |
| `kind` | varchar(50) | nullable; вид материала |
| `sku` | varchar(50) | nullable, уникальный |
| `color` | varchar(50) | nullable |
| `kerf_mm` | integer | ширина реза, по умолчанию 0 (потери на рез не учитываются) |
| `min_usable_length_mm` | integer | порог отходов, по умолчанию 300 |
| `min_stock_mm` | integer, NULL | минимум на складе: предупреждать, когда свободные (`in_stock`) куски вместе короче; задаёт администратор, NULL — не предупреждать |

### `orders`

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `number` | varchar(50) | уникальный; автоматически `ORD-00001` |
| `customer_name` | varchar(150) | |
| `customer_phone`, `address`, `gate_type`, `note` | varchar | nullable |
| `width_mm`, `height_mm` | integer | nullable; размеры ворот |
| `status` | varchar(20) | `new`, `in_progress`, `done`, `cancelled` |
| `created_at` | timestamp | `now()` |

### `stock_items`

Одна строка — одна физическая заготовка. Строки не удаляются: разрезанная заготовка получает статус `cut`.

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK; из него строится номер `T-000123` |
| `material_id` | integer | FK → `materials.id` |
| `length_mm` | integer | больше 0 (check-ограничение) |
| `status` | varchar(20) | `in_stock`, `reserved`, `used`, `cut`, `scrap`, `cancelled` (кусок отменённой резки) |
| `location_id` | integer | FK → `locations.id`, nullable |
| `parent_id` | integer | FK → `stock_items.id`, nullable; от какой заготовки отрезана |
| `cut_operation_id` | integer | FK → `cut_operations.id`, nullable; какой резкой создана |
| `order_id` | integer | FK → `orders.id`, nullable |
| `note` | varchar(500) | nullable |
| `created_by_id` | integer | FK → `users.id`, nullable; кто принял заготовку или сделал резку, из которой она получилась. Пусто у заготовок, принятых до 15.11.2026 |
| `document_import_id` | integer | FK → `document_imports.id` (`fk_stock_items_document_import_id`), nullable, индекс; по какому документу поставщика принята |
| `created_at` | timestamp | `now()` |

### `cut_operations`

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `source_item_id` | integer | FK → `stock_items.id`; что резали |
| `user_id` | integer | FK → `users.id`, nullable; кто резал |
| `kerf_mm` | integer | ширина реза в этой операции |
| `kerf_loss_mm` | integer | сколько длины ушло в пропил |
| `note` | varchar(500) | nullable |
| `created_at` | timestamp | `now()` |
| `cancelled_at` | timestamp | nullable; когда резку отменили (UTC) |
| `cancelled_by_id` | integer | FK → `users.id` (`fk_cut_operations_cancelled_by_id`), nullable; кто отменил |
| `assembly_id` | integer | FK → `assemblies.id` (`fk_cut_operations_assembly_id`), nullable, индекс; для какой сборки сделана резка |

### `activity_log`

Журнал действий. Только дополняется: записи не удаляются. Единственное, что меняется у записи, — отметка об отмене (`undone_at`, `undone_by_id`); сама отмена пишется отдельной записью `undo`.

| Колонка | Тип | Примечание |
|---|---|---|
| `id` | integer | PK |
| `created_at` | timestamp | `now()`, индекс |
| `user_id` | integer | FK → `users.id`, nullable; кто сделал |
| `action` | varchar(30) | `receive` (приход заготовок), `cut` (резка), `use` (израсходовано), `scrap` (отходы), `assemble` (сборка), `product_receive` (приход товара), `product_issue` (расход товара), `import` (приход по документу), `missing` (нет на месте), `reset` (очистка базы), `undo` (отмена) |
| `material_id` | integer | FK → `materials.id`, nullable |
| `stock_item_id` | integer | FK → `stock_items.id`, nullable; заготовка, если действие касается одной |
| `cut_operation_id` | integer | FK → `cut_operations.id`, nullable |
| `product_id` | integer | FK → `products.id` (`fk_activity_log_product_id`, `ON DELETE SET NULL`), nullable, индекс; штучный товар. После удаления товара запись остаётся, название хранится в `details` |
| `quantity` | integer | сколько штук, по умолчанию 1 |
| `length_mm` | integer | их суммарная длина, по умолчанию 0 |
| `details` | JSONB | nullable; дополнительные сведения |
| `undone_at` | timestamp | nullable; когда действие отменено (`repo/undo.py`). У сборки и документа — когда отменены все их части; у прихода нескольких заготовок — когда отменены все заготовки |
| `undone_by_id` | integer | FK → `users.id` (`fk_activity_log_undone_by_id`), nullable; кто отменил |

Что записывается:

| Действие | Когда | `quantity` | `length_mm` | Прочее |
|---|---|---|---|---|
| `receive` | приход; одна запись на всю поставку | число заготовок | их суммарная длина | `details`: длина одной и список id; `stock_item_id` только при одной заготовке |
| `cut` | резка | 1 | длина разрезанной заготовки | `stock_item_id` — что резали; `details`: длины кусков и остаток |
| `use` | куски помечены использованными: при резке, кнопкой `use`, при закрытии заказа | число кусков | их суммарная длина | при резке одна запись на все использованные куски |
| `scrap` | остаток ушёл в отходы при резке или заготовка списана вручную | 1 | длина | `stock_item_id` — что списано |
| `product_receive` | товар пополнен или заведён с количеством; одна запись на действие | сколько единиц пришло | 0 | `product_id`; `details`: `product_name`, `product_type`, `quantity_after` (сколько стало), `unit`, `new` у нового товара, `document_import_id` если пришло по документу |
| `product_issue` | товар выдан со склада: «Расход → Товары» или в сборке | сколько единиц выдано | 0 | `product_id`; `details`: `product_name`, `product_type`, `quantity_after`, `unit`, `assembly_id` если выдано в сборке |
| `import` | спецификация поставщика принята из файла (`POST /imports/`); одна запись на документ | число строк документа | 0 | `details`: `document_import_id`, `number`, `date`, `supplier`, `filename`, `rows`, `stock_pieces`, `new_materials`, `new_products`. Каждая строка документа записана ещё и как `receive` или `product_receive` (у `receive` в `details` есть `document_import_id`), поэтому здесь нули |
| `missing` | заготовку не нашли на месте при сборке или резке на склад (`POST /assemblies/`, `POST /cuts/batch`, `missing_item_ids`); одна запись на заготовку. Заготовка не меняется, запись — для проверки администратором | 1 | длина заготовки | `stock_item_id`, `material_id`; `details`: `assembly_id` и `name` (только у сборки), `code`, `status` (статус заготовки в тот момент) |
| `reset` | администратор очистил базу (`POST /maintenance/clear`) | 0 | 0 | `details`: `groups` — что очищено (`stock`, `journal`, `catalog`), `deleted` — сколько строк какой таблицы удалено |
| `assemble` | сборка завершена; одна запись на сборку | 0 | 0 | `details`: `assembly_id`, `name`, `cut_operation_ids`, `products` (id, название, количество, единица), `missing` (номера ненайденных заготовок, только если такие были), `customer` (`name`, `phone` заказчика текстом). Нули — чтобы не считать дважды: куски уже учтены записями `cut` и `use` |

| `undo` | действие или его часть отменены (`POST /actions/{id}/undo`, а также отмена резки `POST /cuts/{id}/cancel`) | сколько штук (единиц товара) отменено | их длина | `details`: `event_id` — какая запись отменена, `of` — её действие; у прихода заготовок `item_ids` и `codes` отменённых заготовок, у товара `product_name`, `unit`, `quantity_after`. Отменённая запись получает `undone_at` |

Записи резки (`cut`, `use`, `scrap`) связаны общим `cut_operation_id`. Отчёты строятся как суммы `quantity` и `length_mm` по этой таблице.

Не записываются: резерв и снятие резерва, перемещение, удаление справочников и товаров. Журнал ведётся с 15.11.2026; более ранние действия в нём отсутствуют.

Для любой резки выполняется равенство: длина исходной заготовки = сумма длин результатов + `kerf_loss_mm`.

`stock_items` и `cut_operations` ссылаются друг на друга, поэтому внешний ключ `stock_items.cut_operation_id` создаётся в миграции отдельной командой после обеих таблиц, а в модели помечен `use_alter=True`.

## Миграции

Alembic, асинхронный режим. Адрес БД берётся из `DATABASE_URL` в `.env`, а значение `sqlalchemy.url` в `alembic.ini` — заглушка и не используется.

| Ревизия | Что делает |
|---|---|
| `7e28001292ae` | Начальная схема: `product_types`, `users`, `products`, `movements` |
| `509bd94a01e2` | `products.name` |
| `0e2250094d67` | `product_types.required_attributes` (JSONB) |
| `79c14ac440ea` | Таблица `locations` и `products.location_id` |
| `a1c3f5e7b902` | Поштучный учёт: `materials`, `orders`, `stock_items`, `cut_operations` |
| `b2d4a6c8e013` | `users.is_active` |
| `c3e5b7d9f124` | Ширина реза по умолчанию 0; у существующих материалов сброшена в 0 |
| `d4f6c8e0a235` | `stock_items.created_by_id`; кускам от прежних резок автор проставлен по автору резки |
| `e5a7d9f1b346` | Таблица `activity_log` |
| `1f54f4ff7266` | `cut_operations.cancelled_at`, `cancelled_by_id`; `upgrade` и `downgrade` проверены |
| `3e553887126a` | `movements.user_id`; `upgrade` и `downgrade` проверены |
| `22cd031e4c95` | Таблица `assemblies`, `cut_operations.assembly_id`, `movements.assembly_id`; `upgrade` и `downgrade` проверены |
| `0ba50d8723d9` | `activity_log.product_id`; все прежние строки `movements` перенесены в журнал как `product_receive` / `product_issue` (с автором и временем, `details.from_movements = true`). `downgrade` удаляет эти записи; проверено дважды подряд, без задвоения |
| `f6b8d0e2a457` | `products.unit` (по умолчанию `шт`); `upgrade` и `downgrade` проверены |
| `c4459859a739` | Таблица `document_imports`, `products.sku`, `stock_items.document_import_id`, `movements.document_import_id`; `upgrade` и `downgrade` проверены |
| `7a5ab1bf3112` | Таблица `customers`, `assemblies.customer_id`; `upgrade` и `downgrade` проверены |
| `afc9651226e6` | `users.assembly_card_order`; `upgrade` и `downgrade` проверены |
| `aef51e7fc37d` | `materials.min_stock_mm`, `products.min_quantity` — минимумы для предупреждения «Заканчивается». `upgrade` и `downgrade` проверены |
| `f6f82062f004` | `activity_log.undone_at`, `undone_by_id`; `document_imports.cancelled_at`, уникальность документа — только среди неотменённых (частичные индексы вместо ограничений). `upgrade` и `downgrade` проверены; `downgrade` не пройдёт, если отменённый документ уже принят заново |

Ревизия `b2d4a6c8e013` пока не добавлена в git. Ревизия `a1c3f5e7b902` написана вручную с именованными ограничениями; её `upgrade` и `downgrade` проверены на живой базе.

```bash
alembic upgrade head
```

```bash
alembic current
```

```bash
alembic revision --autogenerate -m "описание"
```

```bash
alembic downgrade -1
```

В ревизии `79c14ac440ea` внешний ключ создан без имени (`create_foreign_key(None, ...)`), и `downgrade` пытается удалить ограничение тоже с именем `None`. Откат этой ревизии упадёт, пока в неё не вписать реальное имя ограничения (PostgreSQL по умолчанию назовёт его `products_location_id_fkey`).
