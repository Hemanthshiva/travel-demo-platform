# Local Development

## Prerequisites

- Git.
- Docker with the Compose plugin.
- Python 3.14.8 for running local tests and lint checks.

Node.js and npm are required for the Angular frontend; use a Node.js version
supported by the Angular CLI (Node 24 LTS is suitable).

## Configure the Environment

Copy the local-only environment example:

```bash
cp .env.example .env
```

The example values are for local development only. Do not reuse them outside
your workstation or commit `.env`. Compose requires the PostgreSQL variables
in `.env`; host ports for PostgreSQL, Redis, and the gateway can be changed
there if the defaults conflict with other local services.

## Install Python Development Tools

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

On Windows, activate the environment with:

```powershell
.venv\Scripts\activate
```

## Start the Local Stack

Validate the Compose configuration and start the containers:

```bash
docker compose config --quiet
docker compose up --build
```

The stack includes PostgreSQL, Redis, the API gateway, and the auth, catalog,
search, user, booking, and payment services. Auth provides registration, login,
token rotation/revocation, and `/me`; Catalog provides fictional catalog data
and private inventory reservations; Search orchestrates travel searches; User
provides authenticated preferences and saved searches; Payment provides
mock-only authorizations and promotional credits; Booking provides quotes and
the owned booking lifecycle. Set `AUTH_JWT_SECRET_KEY` and
`CATALOG_BOOKING_SERVICE_TOKEN` in `.env` before starting the stack. Auth,
Catalog, Search, User, Booking, and Payment are published on ports 8001, 8002,
8003, 8004, 8005, and 8006 by default. The API Gateway on port 8000 proxies
Auth, public Catalog reads, Search, User, Booking, and Payment APIs to their
owning services.

The gateway is published at `http://localhost:8000`; its liveness and
readiness endpoints are `/health/live` and `/health/ready`. The gateway's
`CORS_ALLOWED_ORIGINS` setting is a comma-separated allowlist and defaults to
`http://localhost:4200` for local Angular development. Compose passes this
setting to the gateway; override it in `.env` if you serve the UI from another
origin. After changing gateway code or this setting, rebuild and restart the
gateway with `docker compose up -d --build api-gateway`. The unified Swagger
UI is at `http://localhost:8000/docs` and displays the backend APIs together,
grouped by service tags. Catalog's private inventory reservation operations
remain internal to Booking and are omitted from the public gateway
documentation. Individual service docs remain available from
`http://localhost:8001/docs` through `http://localhost:8006/docs`. Each service
exposes the same health paths
on port 8000 inside the Compose network. Search readiness requires Redis and
Catalog; User readiness requires PostgreSQL and Search; Booking readiness
requires PostgreSQL, Auth, Catalog, and Payment; Payment readiness requires
PostgreSQL and Auth. PostgreSQL and Redis are published on ports 5432 and 6379.

Stop the stack with:

```bash
docker compose down
```

To delete local PostgreSQL and Redis data as well:

```bash
docker compose down --volumes
```

This removes the named data volumes and is destructive to local development
data.

## Validate Changes

Run the service health endpoint tests and lint:

```bash
make test
make lint
mypy --strict services/user_service/app
mypy --strict services/payment_service/app
mypy --strict services/booking_service/app
black --check services/user_service services/payment_service services/booking_service
```

Or invoke the tools directly:

```bash
python -m pytest
ruff check services
mypy --strict services/user_service/app
mypy --strict services/payment_service/app
mypy --strict services/booking_service/app
black --check services/user_service services/payment_service services/booking_service
```

## Service Scaffold and Health Checks

Each service has an independent Dockerfile and application package. All
services expose `/health/live` and `/health/ready`. Auth and Catalog readiness
check PostgreSQL; Search checks Redis and Catalog; User checks PostgreSQL and
Search; Payment checks PostgreSQL and Auth; Booking checks PostgreSQL, Auth,
Catalog, and Payment. Compose waits for required dependencies before starting
each service.

## Catalog Service Setup

With the Compose stack running, apply the Catalog migration and load the
fictional seed data:

```bash
docker compose exec catalog-service python -m alembic -c alembic.ini upgrade head
docker compose exec catalog-service python -m app.db.seed
```

The Catalog Service uses its own Alembic version table. For host-based commands,
activate the project virtual environment and use `make catalog-migrate`,
`make catalog-seed`, and `make catalog-test`. See
[`services/catalog_service/README.md`](../services/catalog_service/README.md)
for endpoint examples, seed counts, and catalog limitations.

## Search Service

Search routes are available through the gateway at
`http://localhost:8000/api/v1/search/*` or directly on port 8003. Search is
read-only and does not require migrations. Holiday search checks Catalog first;
optional Groq-generated ideas are disabled by default. Sparse destination searches
can be filled with ideas, and broad searches without a destination can show ideas
beside unchanged Catalog pages. To enable it for a local demo, copy the variables
from `services/search_service/.env.example` into the repository-root `.env`, set
`GROQ_API_KEY` and `GROQ_FALLBACK_ENABLED=true`, then recreate Search with
`docker compose up -d search-service`. Minimal holiday criteria are sent to Groq;
generated holiday packages are fictional demo data that can be quoted and booked
from their validated snapshots; they are not Catalog inventory or live offers.
Generated flights, hotel stays, and holiday packages are bookable only as
fictional demo data from their snapshots. See
[`services/search_service/README.md`](../services/search_service/README.md)
for endpoint examples, configuration, cache behavior, and provider limitations.

## User Service Setup

The User Service shares the local PostgreSQL database but owns separate
`user_profile` and `saved_search` tables and its own Alembic version history.
Apply the Auth migration first because User-owned rows have foreign keys to
Auth's `users.id`:

```bash
docker compose exec auth-service python -m alembic -c services/auth_service/alembic.ini upgrade head
docker compose exec user-service python -m alembic -c alembic.ini upgrade head
make user-test
```

User endpoints are available through the gateway at
`http://localhost:8000/api/v1/user/*`; OpenAPI is served directly at
`http://localhost:8004/docs`. Requests require an Auth-issued bearer token.
See
[`services/user_service/README.md`](../services/user_service/README.md) for
examples, seed instructions, and criteria validation behavior.

## Payment Service Setup

Apply the Auth migration before Payment because Payment-owned rows reference
Auth's `users.id`. Seed the Auth demo user before optionally provisioning
Payment's promotional credits:

```bash
cp services/payment_service/.env.example services/payment_service/.env
make auth-migrate
make auth-seed
make payment-migrate
AUTH_DEMO_CUSTOMER_PASSWORD=<local-demo-password> make payment-seed
make payment-test
ruff check services/payment_service
.venv/bin/mypy --strict services/payment_service/app
.venv/bin/black --check services/payment_service
```

Set `AUTH_JWT_SECRET_KEY` in the Payment environment to the same local secret
used by Auth. `PAYMENT_IDEMPOTENCY_TTL_HOURS` defaults to 24. Payment is
available through the gateway at `http://localhost:8000/api/v1/payments/*` and
directly on port 8006. It accepts only deterministic mock payment tokens and
never real card numbers or CVVs. `/health/ready` checks PostgreSQL and Auth
availability. See
[`services/payment_service/README.md`](../services/payment_service/README.md)
for API examples, credit restoration, refunds, idempotency checks, and known
limitations.

## Booking Service Setup

Booking shares the local PostgreSQL instance but owns its migration version and
tables. Run Auth, Catalog, and Payment migrations first. Catalog must also be
seeded; Auth demo user credentials are used by the idempotent Booking seed.
`CATALOG_BOOKING_SERVICE_TOKEN` is a local shared secret used only by Booking's
reservation calls and Catalog's inventory mutation routes. Configure the same
value for both services in `.env`; do not commit it.

```bash
docker compose exec auth-service python -m alembic -c services/auth_service/alembic.ini upgrade head
docker compose exec catalog-service python -m alembic -c alembic.ini upgrade head
docker compose exec catalog-service python -m app.db.seed
docker compose exec payment-service python -m alembic -c services/payment_service/alembic.ini upgrade head
docker compose exec booking-service python -m alembic -c alembic.ini upgrade head
make booking-test
```

Seed Auth first with `make auth-seed`, supplying
`AUTH_DEMO_CUSTOMER_PASSWORD` and `AUTH_DEMO_ADMIN_PASSWORD` in the shell. Then
export the customer password and run the Booking seed (it obtains the user ID
through Auth login and creates/cancels bookings through the same service
workflows used at runtime):

```bash
export AUTH_DEMO_CUSTOMER_PASSWORD='<local-demo-password>'
docker compose exec -e AUTH_DEMO_CUSTOMER_PASSWORD booking-service python -m app.db.seed
```

The gateway exposes Booking at `http://localhost:8000/api/v1/bookings`; direct
OpenAPI is `http://localhost:8005/docs`. The migration depends on Auth's
`users` table. `/health/ready` checks PostgreSQL, Auth, Catalog, and Payment.
See [`services/booking_service/README.md`](../services/booking_service/README.md)
for quote/create/view/cancel examples, idempotency, and limitations.

## Angular Frontend

With the backend stack running, start the browser app in a second terminal:

```bash
cd frontend/travel-web
npm install
npm start
```

Open `http://localhost:4200`. The app calls the gateway at
`http://localhost:8000/api/v1`. Run `npm test` and `npm run build` from
`frontend/travel-web` to check the frontend. See
[`frontend/travel-web/README.md`](../frontend/travel-web/README.md) for auth,
configuration, demo account setup, and known limitations.

The seeded customer is `demo.customer@example.test`; its password is whatever
local value was supplied through `AUTH_DEMO_CUSTOMER_PASSWORD` when running the
Auth seed. No default password is committed. Alternatively register a fictional
`.test` address through the UI. All frontend API origins are public configuration,
not secrets. The production environment currently uses same-origin `/api/v1`
and requires host-side API routing configuration; deployment is out of scope.

## Troubleshooting

- Check container state with `docker compose ps`.
- Inspect a service with `docker compose logs <service-name>`.
- If a host port is occupied, change the corresponding value in `.env`.
- If Compose reports a missing PostgreSQL variable, confirm `.env` exists and
  contains the required values.
- If a container fails its health check, inspect its logs before restarting.

## Auth Service Setup

Generate and configure a local signing secret in `.env` (never commit it):

```bash
printf 'AUTH_JWT_SECRET_KEY=%s\n' "$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" >> .env
```

With the stack running, apply the Auth Service migration and seed local demo
users after setting `AUTH_DEMO_CUSTOMER_PASSWORD` and
`AUTH_DEMO_ADMIN_PASSWORD` in your shell. Each password must be at least 12
characters; credentials are intentionally not checked into the repository.

```bash
make auth-migrate
make auth-seed
make auth-test
```

The demo accounts are `demo.customer@example.test` and
`demo.admin@example.test`. The demo seed command is for local development
only; it upserts those accounts and resets their passwords to the values in
your shell each time.

Use fictional data and mock payment tokens only. Never commit `.env`,
credentials, real personal data, or real payment details.
