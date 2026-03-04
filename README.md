# Marketplace: OpenAPI + CRUD + Orders (Contract-first)

Проект реализует контрактный API маркетплейса на `FastAPI` + `PostgreSQL`.

- OpenAPI 3.0.3 спецификация (`src/openapi/openapi.yaml`)
- Генерация server-кода из OpenAPI при сборке Docker
- CRUD для `Product` + soft delete (`ARCHIVED`)
- JWT auth (`/auth/register`, `/auth/login`, `/auth/refresh`)
- Роли `USER`, `SELLER`, `ADMIN` и ограничения доступа
- Бизнес-логика `Order` (create/update/cancel) с транзакционностью
- Promo codes
- Контракт ошибок (`error_code`, `message`, `details`)
- JSON-логирование API с `request_id` и `X-Request-Id`
- Flyway миграции + индекс `products.status`

## Структура
- `src/openapi/openapi.yaml` — контракт API
- `src/app/main.py` — приложение и обработчики ошибок
- `src/app/api_impl/api.py` — агрегатор операций для codegen
- `src/app/api_impl/auth_api.py` — auth endpoints
- `src/app/api_impl/products_api.py` — product CRUD
- `src/app/api_impl/orders_api.py` — order business logic
- `src/app/api_impl/promo_api.py` — promo endpoints
- `src/app/api_impl/common.py` — общие функции бизнес-логики
- `src/app/security.py` — JWT, роли, principal
- `src/app/logging_mw.py` — JSON request logging middleware
- `src/app/models_db.py` — SQLAlchemy-модели
- `src/app/db.py` — подключение к БД
- `flyway/sql/V1__init.sql` — схема БД
- `flyway/conf/flyway.conf` — конфиг Flyway
- `Dockerfile` — сборка приложения + codegen
- `docker-compose.yml` — запуск `db` + `flyway` + `app`

## Запуск
```bash
docker compose up --build
```

Проверка health:
```bash
curl -i http://localhost:8080/health
```

## Быстрый E2E (минимум для защиты)

### 1. Регистрация
```bash
curl -s -X POST http://localhost:8080/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"StrongPass123","role":"ADMIN"}'
```
Сохраните `access_token`.

### 2. Создание товара
```bash
curl -s -X POST http://localhost:8080/products \
  -H 'Authorization: Bearer <ACCESS_TOKEN>' \
  -H 'Content-Type: application/json' \
  -d '{
    "name":"Phone X",
    "description":"demo",
    "price":1000.00,
    "stock":5,
    "category":"electronics",
    "status":"ACTIVE"
  }'
```

### 3. Список товаров с фильтрами
```bash
curl -s "http://localhost:8080/products?page=0&size=20&status=ACTIVE&category=electronics" \
  -H 'Authorization: Bearer <ACCESS_TOKEN>'
```

### 4. Создание заказа
```bash
curl -s -X POST http://localhost:8080/orders \
  -H 'Authorization: Bearer <ACCESS_TOKEN>' \
  -H 'Content-Type: application/json' \
  -d '{
    "items":[{"product_id":"<PRODUCT_ID>","quantity":1}]
  }'
```

### 5. Проверка данных в БД (обязательно на защите)
```bash
docker compose exec db psql -U marketplace -d marketplace -c "SELECT id,email,role,created_at FROM users;"
docker compose exec db psql -U marketplace -d marketplace -c "SELECT id,name,price,stock,status,seller_id,created_at,updated_at FROM products;"
docker compose exec db psql -U marketplace -d marketplace -c "SELECT id,user_id,status,promo_code_id,total_amount,discount_amount,created_at,updated_at FROM orders;"
docker compose exec db psql -U marketplace -d marketplace -c "SELECT id,order_id,product_id,quantity,price_at_order FROM order_items;"
docker compose exec db psql -U marketplace -d marketplace -c "SELECT id,user_id,operation_type,created_at FROM user_operations ORDER BY created_at DESC;"
```

## Проверки, которые часто просят на защите
- Невалидный токен -> `401 TOKEN_INVALID`
- Просроченный токен -> `401 TOKEN_EXPIRED`
- Невалидный refresh -> `401 REFRESH_TOKEN_INVALID`
- `USER` пытается `POST /products` -> `403 ACCESS_DENIED`
- Повторное создание активного заказа -> `409 ORDER_HAS_ACTIVE`
- Частое создание/обновление заказа -> `429 ORDER_LIMIT_EXCEEDED`
- Недостаточный stock -> `409 INSUFFICIENT_STOCK` c деталями
- Некорректный promo -> `422 PROMO_CODE_INVALID`
- Нарушение state перехода -> `409 INVALID_STATE_TRANSITION`

## Mac: где запускать
- Редактор: `Visual Studio Code`
- Контейнеры: `Docker Desktop`
- Команды: `Terminal` или `iTerm2`

Этого достаточно для демонстрации E2E в формате защиты.
