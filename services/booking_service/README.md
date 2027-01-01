# Booking Service

Booking owns expiring quotes, bookings, traveller records, frozen item snapshots, booking state and create/cancel/payment idempotency. It coordinates Catalog price/availability validation, Catalog inventory reservations and Payment's mock authorization/refund API. It never reads Catalog or Payment private tables. Customer APIs require an active Auth access token and every booking read/write is owner-scoped.

## Start and configure

Use the root `.env` for Compose. Configure `AUTH_JWT_SECRET_KEY` consistently across Auth and token-verifying services, plus the same unpredictable `CATALOG_BOOKING_SERVICE_TOKEN` for Catalog and Booking. Do not put either secret in a frontend environment or commit it.

```bash
cp .env.example .env
docker compose up --build -d postgres redis auth-service catalog-service payment-service booking-service api-gateway
```

Booking listens directly on port 8005 and through the Gateway at `http://localhost:8000/api/v1/bookings`; OpenAPI is at `http://localhost:8005/docs`. Readiness checks PostgreSQL, Auth, Catalog and Payment.

Apply dependencies before the Booking migration: Auth first (owner foreign key), Catalog (and seed product inventory), Payment, then Booking. From the repository root:

```bash
docker compose exec auth-service python -m alembic -c services/auth_service/alembic.ini upgrade head
docker compose exec catalog-service python -m alembic -c alembic.ini upgrade head
docker compose exec catalog-service python -m app.db.seed
docker compose exec payment-service python -m alembic -c services/payment_service/alembic.ini upgrade head
docker compose exec booking-service python -m alembic -c alembic.ini upgrade head
```

For host-based development, `make booking-migrate`, `make booking-seed`, and `make booking-test` are available. The optional Booking seed requires the local Auth demo customer's password; it drives Booking/Catalog/Payment APIs rather than writing into their tables.

## Quote and checkout contract

The frontend sends `source_item_id` values from Search results. Catalog-backed results are revalidated and reserved with Catalog. AI-generated flights, hotels, and holiday packages carry a self-contained `ai_` ID and validated demo snapshot; Booking prices them from that snapshot, skips Catalog inventory operations, and marks the booking reference `DEMO-AI-`. They use the same mock payment and cancellation/refund flow as Catalog-backed bookings.

`POST /api/v1/bookings/quote` validates the complete selection and dates and returns an expiring server-calculated quote. `POST /api/v1/bookings` accepts the quote ID—not a client total—and requires `Idempotency-Key`. Booking revalidates, reserves flight seats/hotel rooms, performs mock payment, then confirms and persists. Only one currency per booking is accepted. A combined flight/hotel quote therefore requires matching item currencies.

The quote item types are `FLIGHT`, `HOTEL`, `PACKAGE`; booking types are `FLIGHT`, `HOTEL`, `HOLIDAY`, `COMBINED`. Hotel quotes need `start_date`/`end_date`; holiday quotes need `start_date`. A flight quantity must match the traveller count; hotel quantity is the number of rooms.

## API routes

- `POST /api/v1/bookings/quote` — validate current Catalog price and availability; create short-lived quote (15-minute default).
- `POST /api/v1/bookings` — create booking from an unexpired quote, reserve inventory and run mock payment; requires `Idempotency-Key`.
- `POST /api/v1/bookings/{id}/payment` — retry payment for an owned pending booking with a saved demo card; requires `Idempotency-Key`.
- `GET /api/v1/bookings` — list the caller's bookings with status/type/date/page filters.
- `GET /api/v1/bookings/{id}` — retrieve an owned booking.
- `PATCH /api/v1/bookings/{id}` — update allowed traveller/contact details only. Charged product, dates, quantities and price are immutable.
- `POST /api/v1/bookings/{id}/cancel` — cancel an eligible owned booking, request mock refund and release inventory; requires `Idempotency-Key`.

Pending bookings can be cancelled before their trip starts; any held inventory is released and no refund is attempted for an uncaptured payment. Confirmed bookings remain subject to the cancellation deadline. Cancellation results distinguish refunded card amount from restored promotional-credit amount. Same-key retries resume/replay safely; reusing a key with different request data is a conflict.

## Example: request a quote

Register or sign in to obtain an access token. Use a `source_item_id` from a Catalog-backed Search result:

```bash
curl -sS -X POST http://localhost:8000/api/v1/bookings/quote \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "booking_type":"FLIGHT",
    "items":[{"item_type":"FLIGHT","source_item_id":"<CATALOG_FLIGHT_UUID>","quantity":1}],
    "travellers":[{"first_name":"Jane","last_name":"Doe","traveller_type":"ADULT"}],
    "start_date":"2027-06-01"
  }'
```

Use the returned `quote_id` with the mock payment token `mock_success_token` to create a local demo booking. Never send real card data.

## Lifecycle and operational notes

Allowed transitions include `PENDING → CONFIRMED`, `PENDING → FAILED/CANCELLED`, and `CONFIRMED → COMPLETED/CANCELLED`. Payment failure releases Catalog inventory. If payment succeeds but Booking persistence fails, the orchestrator attempts an idempotent refund and inventory release. Cross-service calls are synchronous, use timeouts and process-local circuit breakers; a durable distributed saga/outbox is not implemented.

Catalog reservations track flight seats and hotel rooms. Holiday packages use their date window but currently have no mutable stock counter. Local services share PostgreSQL infrastructure while maintaining ownership boundaries and separate Alembic histories.

```bash
make booking-test
ruff check services/booking_service services/catalog_service services/api_gateway
```

This is a fictional booking demo. It creates no real travel-provider reservation and Payment accepts mock tokens only.
