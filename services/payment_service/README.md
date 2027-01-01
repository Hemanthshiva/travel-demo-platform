# Payment Service

Payment owns mock transaction records, promotional-credit balances/allocations, payment idempotency and refund state. It is called by Booking during booking creation and cancellation; it never reads Booking or Catalog tables. The public Gateway exposes Payment endpoints for this demo and API inspection, but the normal customer flow is UI → Booking → Payment.

This service never calls a real gateway. The checkout UI accepts only details matching a saved fictional card profile and sends this service the saved profile ID and mock outcome; it does not send card numbers or CVC. Payment does not store card numbers/CVVs. It supports fictional saved Visa, Mastercard, and American Express profiles. The database stores only a cardholder label, brand, last four display digits, expiry, owner, and active state—never a PAN, CVV, or payment credential. Supported mock outcomes are `mock_success_token`, `mock_declined_token`, `mock_failed_token`, and `mock_timeout_token`.

## Configure and start

Create the root `.env`, set a shared local `AUTH_JWT_SECRET_KEY`, start PostgreSQL/Auth/Payment and apply migrations in dependency order:

```bash
cp .env.example .env
docker compose up --build -d postgres auth-service payment-service api-gateway
docker compose exec auth-service python -m alembic -c services/auth_service/alembic.ini upgrade head
docker compose exec payment-service python -m alembic -c services/payment_service/alembic.ini upgrade head
```

Payment is available directly on port 8006 and at `http://localhost:8000/api/v1/payments` through the Gateway. OpenAPI is at `http://localhost:8006/docs`; readiness checks PostgreSQL and Auth.

| Setting | Default | Purpose |
| --- | --- | --- |
| `PAYMENT_DATABASE_URL` | local SQLite | Payment-owned database; Compose uses PostgreSQL. |
| `PAYMENT_AUTH_BASE_URL` | `http://auth-service:8000` | Auth upstream for token/session validation. |
| `AUTH_JWT_SECRET_KEY`, `AUTH_JWT_ISSUER`, `AUTH_JWT_AUDIENCE` | shared with Auth | Validate Auth access tokens. |
| `PAYMENT_IDEMPOTENCY_TTL_HOURS` | 24 | Key retention duration (1–720 hours). |
| `PAYMENT_LOG_LEVEL` | INFO | Logging level. |

The optional Payment seed provisions demo credit and six safe demo-card profiles (two each for Visa, Mastercard, and American Express) for the local Auth customer. Run Auth migrations and seed the demo user first, then execute:

```bash
AUTH_DEMO_CUSTOMER_PASSWORD=<local-demo-password> make payment-seed
```

It resolves identity through Auth's API and does not read Auth tables. Seeding is idempotent and does not reset existing credit balances or saved card metadata.

## API

All routes are under `/api/v1/payments` and require a valid, non-revoked Auth token. Ownership is taken from that token; a supplied authorization `user_id`, when present, must match it.

- `POST /quote` — validate a proposed amount/credit split and return calculation details without charging.
- `POST /authorize` — idempotently process a saved demo card, credit-only, or combined payment. A card payment can reference an owned card by `demo_card_id` and select a mock outcome. Requires `Idempotency-Key`.
- `GET /credits` — list the caller's active, unexpired, positive-balance credits.
- `GET /cards` — list only the caller's active saved demo cards; responses contain display metadata only.
- `POST /cards/demo` — idempotently provision six safe fictional card profiles for the authenticated caller when checkout has no saved cards.
- `POST /credits/apply` — calculate a proposed credit deduction without consuming it.
- `POST /credits/restore` — restore value previously allocated to an owned transaction; requires `Idempotency-Key`.
- `GET /transactions` and `GET /transactions/{id}` — list/get caller-owned records.
- `POST /transactions/{id}/refund` — one full mock refund for an eligible transaction; requires `Idempotency-Key` and restores remaining associated credits.

Cards and credits must belong to the authenticated user. Credits must be active and unexpired, and match the payment currency; they are debited only after successful mock payment. Declines/failures/timeouts do not consume credit. An identical request/key within the configured TTL replays its result; using the same key for different request data returns `409 IDEMPOTENCY_CONFLICT`. A transaction can only be fully refunded once, even if a key expires. Responses never expose `mock_payment_token`.

Booking passes the server-calculated quote amount to Payment, persists the returned transaction ID, and requests refunds as part of cancellation/compensation. Do not treat the Payment endpoint as proof that a Booking exists or has been confirmed.

## Safety, tests and limits

The UI must display **DEMO ONLY — no real payment will be processed**. The pre-seeded cards are fictional selectable profiles, not valid card numbers or a connection to card networks. There is no settlement, external payment provider, card vault, partial card refund or fraud detection. Payment's local database shares the Compose PostgreSQL server but remains service-owned.

```bash
make payment-test
ruff check services/payment_service
mypy --strict services/payment_service/app
black --check services/payment_service
```
