# Demo Travel Booking Platform

[![CI](https://github.com/Hemanthshiva/travel-demo-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Hemanthshiva/travel-demo-platform/actions/workflows/ci.yml)
[![Test Results](https://img.shields.io/badge/Test%20Results-GitHub%20Pages-blue)](https://hemanthshiva.github.io/travel-demo-platform/)

A working full-stack learning project for Angular, FastAPI microservices, Docker Compose, relational data, caching, authentication, booking orchestration, and automated testing. The travel catalog and users are fictional. Checkout uses deterministic mock payment outcomes only; this project must not be connected to real travel suppliers or payment providers.

## Current capabilities

- Search flights, hotels, holiday packages, and compatible flight–hotel bundles; autocomplete airport and destination values.
- Display flight search results in compact itinerary cards, with sorting, filters, pagination, and a **maximum of 10 flight results per page in the UI** (5 or 10 can be selected).
- Keep Catalog-backed results bookable through the app's quote/checkout workflow. Search returns a `source_item_id` for Catalog flights, packages, and the selected lowest-price hotel room. The deterministic Catalog seed includes additional Kyoto and Lisbon test inventory for complete flight, hotel, and holiday booking flows. AI-generated flights, hotel stays, and holiday packages can be quoted and booked as fictional demo data from their snapshots.
- Book an individual flight, hotel room, package, or a same-currency flight–hotel bundle. Catalog revalidates price and availability at quote and booking time.
- Register and authenticate customers; manage profiles and saved searches; view bookings, update allowed traveller/contact details, and cancel eligible bookings.
- Run a complete Booking → Catalog inventory reservation → mock Payment lifecycle, including idempotent retries and compensation on failures.
- Use the authenticated booking assistant to list bookings, find upcoming trips, or get details for a booking reference. Intent matching is deterministic and booking data is scoped to the signed-in customer.
- Browse catalog-fed featured packages, popular destinations, and active promotions on the landing page.
- Optionally run the standalone API testing control plane to execute predefined, read-only checks against named environments.

“Bookable” means a simulated booking against this repository's local Catalog inventory. It is not a real airline, hotel, tour-operator, or payment transaction.

## Architecture

```mermaid
flowchart TD
    Browser[Angular SPA] --> Gateway[API Gateway :8000]
    Gateway --> Auth[Auth :8001]
    Gateway --> Catalog[Catalog :8002]
    Gateway --> Search[Search :8003]
    Gateway --> User[User :8004]
    Gateway --> Booking[Booking :8005]
    Gateway --> Payment[Payment :8006]
    Search --> Catalog
    Search --> Redis[(Redis)]
    Auth --> Postgres[(PostgreSQL)]
    Catalog --> Postgres
    User --> Postgres
    Booking --> Postgres
    Payment --> Postgres
    Booking --> Catalog
    Booking --> Payment
```

| Service | Local port | Owns / does |
| --- | ---: | --- |
| API Gateway | 8000 | Single browser/API entry point, CORS, correlation IDs, service proxying, consolidated OpenAPI. |
| Auth | 8001 | Users, password hashes, JWT access tokens, refresh sessions and revocation. |
| Catalog | 8002 | Fictional airports, airlines, flight inventory, hotels/rooms, holiday packages, promotions, and inventory reservations. |
| Search | 8003 | Catalog-first search, normalized results, filters/sorts, combined bundles, suggestions, Redis caches, optional Groq inspiration. |
| User | 8004 | Customer profiles, preferences, and owner-scoped saved searches. |
| Booking | 8005 | Quotes, booking lifecycle, traveller/item snapshots, idempotency and cross-service workflow orchestration. |
| Payment | 8006 | Mock authorizations/refunds, promotional credits, transactions and payment idempotency. |
| PostgreSQL / Redis | 5432 / 6379 | Durable service-owned tables / search and optional AI caches. |

Services communicate over HTTP and own their data. The local Compose deployment uses one PostgreSQL container with separate service-owned tables and migration histories; services must not read another service's private tables. Search calls Catalog. Booking calls Catalog and Payment. The gateway routes public requests but does not own business data.

## Repository map

```text
frontend/travel-web/        Angular SPA
api-testing/                Standalone API testing control plane and read-only suites
services/api_gateway/       API routing, CORS, correlation IDs, consolidated OpenAPI
services/auth_service/      Identity, access/refresh tokens
services/catalog_service/   Catalog inventory, booking item validation and reservations
services/search_service/    Search orchestration, cache and optional AI ideas
services/user_service/      Profiles and saved searches
services/booking_service/   Quotes, booking lifecycle and orchestration
services/payment_service/   Mock payments, credits and refunds
services/common/            Shared health-check helpers
services/tests/             Cross-service tests
docs/                       Architecture, contracts, data model, workflows and setup
contracts/openapi/          Reviewed public OpenAPI contract baseline
compose.yaml                Local PostgreSQL, Redis, gateway and service stack
Makefile                    Common backend commands
```

## Start the project locally

### Requirements

- Docker with the Docker Compose plugin
- Python 3.14.8 (used by CI and backend tooling)
- Node.js supported by Angular 22; CI uses Node 22 and Node 24 LTS is suitable locally

### 1. Configure and start backend services

From the repository root:

```bash
cp .env.example .env
```

Review the local Compose settings in `.env`. Set non-empty local-only values for the required PostgreSQL database/user/password, `AUTH_JWT_SECRET_KEY`, and `CATALOG_BOOKING_SERVICE_TOKEN`. Use randomly generated secrets for the JWT signing key and the Catalog–Booking service credential; the same Catalog–Booking token must be shared by both services. Never commit `.env` or reuse local secrets outside development.

```bash
docker compose config --quiet
docker compose up --build -d
```

Check service state with `docker compose ps`. The API Gateway is at `http://localhost:8000`; consolidated interactive API documentation is at `http://localhost:8000/docs`. Every backend service has `/health/live` and `/health/ready` endpoints; the gateway readiness endpoint is `http://localhost:8000/health/ready`.

Compose starts containers but does not automatically apply application migrations or seed Catalog records. Apply migrations after the containers are healthy. The service READMEs document their migration order and seeds; the standard targets include `make auth-migrate`, `make catalog-migrate`, `make user-migrate`, `make payment-migrate`, and `make booking-migrate`. Catalog search needs seed data, so also run `make catalog-seed` (or the Catalog container seed command documented in its README). Search has no database or migration.

The optional Auth seed creates `demo.customer@example.test` and `demo.admin@example.test`; provide local `AUTH_DEMO_CUSTOMER_PASSWORD` and `AUTH_DEMO_ADMIN_PASSWORD` values before running it. There are no repository-defined default passwords. You can also register a fictional `.test` email through the UI.

### Optional: enable Groq-powered AI search locally

The Search service checks Catalog first. Depending on the route, it can use Groq to supplement broad holiday searches or fill eligible first-page flight/hotel searches when Catalog returns no or sparse matches. It is not called on every search, and some inventory filters disable generated suggestions. This feature is **off by default**. AI suggestions are generated demo data—not live fares, supplier inventory, or real travel offers. The authenticated booking assistant remains deterministic and does not use this key.

1. **Create your own Groq API key.** Sign in or create an account at [GroqCloud](https://console.groq.com/), then open [API Keys](https://console.groq.com/keys) and create a key for your project. Store it privately (for example, in a password manager). The keys page notes that creating/managing keys may require an owner or developer role. Check your account's current [model availability, pricing, and limits](https://console.groq.com/docs/models) before using it; access and usage limits depend on your account.
2. **Edit the root `.env` file** (the one beside `compose.yaml`) in a local editor. Do not put the key in `frontend/travel-web`, an Angular environment file, `.env.example`, source code, or a terminal command. Add or update these entries, replacing the placeholder with your own key:

   ```dotenv
   GROQ_API_KEY=replace_with_your_personal_groq_key
   GROQ_FALLBACK_ENABLED=true
   GROQ_MODEL=openai/gpt-oss-20b
   GROQ_MIN_RESULTS_BEFORE_FALLBACK=4
   GROQ_CACHE_TTL_HOURS=24
   ```

   `GROQ_API_KEY` and `GROQ_FALLBACK_ENABLED=true` are both required. The model shown is the repository default; use a model ID currently available to your account if you change it. The threshold accepts `1`–`5`, and the cache lifetime accepts `1`–`168` hours. `.env` is ignored by Git; `.env.example` intentionally contains an empty key and keeps AI disabled. If you have not created `.env` yet, copy `.env.example` once, then edit `.env`. Avoid copying the example over an existing `.env`, since that can overwrite your local settings.
3. **Recreate only the Search container** so Docker Compose passes the updated settings to it:

   ```bash
   docker compose up -d --force-recreate search-service
   docker compose ps search-service
   ```

   No database reset or `docker compose down --volumes` is needed. The key is provided to the Search service only; it is not built into or sent from the Angular application.
4. **Verify configuration without printing the key:**

   ```bash
   docker compose exec -T search-service python -c 'from services.search_service.app.core.config import settings; print(f"Groq enabled: {settings.groq_fallback_enabled}; key configured: {bool(settings.groq_api_key)}; model: {settings.groq_model}")'
   ```

   Expect `Groq enabled: True` and `key configured: True`. This check prints only whether a key is configured—not the key itself.
5. **Try a search** in the UI at `http://localhost:4200`. Search remains Catalog-first: AI is used only for eligible searches that need fallback suggestions, so a well-stocked Catalog result may not call Groq. Some inventory filters also make a search ineligible for generated suggestions. AI-generated items are labeled in the UI and remain fictional demo data.

   To explicitly request a fresh holiday-search result through the local Gateway, you can also run:

   ```bash
   curl --get 'http://localhost:8000/api/v1/search/holidays' \
     --data-urlencode 'destination=Reykjavik' \
     --data-urlencode 'travellers=2' \
     --data-urlencode 'groq_refresh=true'
   ```

   The response's `source` field indicates `catalog`, `groq`, or `mixed`, and generated items have `is_ai_generated: true`. `groq_refresh=true` bypasses the holiday AI cache; `nocache=true` bypasses flight/hotel caches but does not force generation when fallback conditions are not met.

Search criteria such as destinations, dates, party size, and selected preferences are sent to Groq when AI fallback is used. Do not include sensitive personal information in search inputs. Review Groq's current terms and usage limits, and revoke/replace a key if it is exposed; if a key has ever been pasted into a chat or committed, rotate it before use. To return to Catalog-only searches, set `GROQ_FALLBACK_ENABLED=false` in the root `.env` and recreate the Search container again. Keep CI deterministic; do not add a personal key to the repository or GitHub Actions secrets.

### 2. Start the Angular frontend

In a second terminal:

```bash
cd frontend/travel-web
npm ci
npm start
```

Open `http://localhost:4200`. Development builds call the gateway at `http://localhost:8000/api/v1`. `CORS_ALLOWED_ORIGINS` defaults to the Angular development origin; update it in the root `.env` if the UI uses a different origin.

### 3. Check your changes

From the repository root:

```bash
make test
make lint
```

From `frontend/travel-web`:

```bash
npm test
npm run build
```

The GitHub Actions workflow runs the API testing app's lint, formatting, type checks, and tests; backend lint and tests; OpenAPI schema and compatibility checks; Angular API type generation, tests, and build; and Compose validation, stack startup, migrations, and health smoke tests.

### Browser and integration tests

With the Compose services running, migrations applied, and the Catalog seeded as above:

```bash
cd frontend/travel-web && npm ci
cd ../../e2e
npm ci
npx playwright install chromium
npm test
```

The Playwright suite checks core search navigation and route protection on desktop, the responsive landing page on mobile, service liveness/readiness, and an end-to-end fictional Kyoto hotel booking with a deterministic mock payment. It creates a unique `.test` account per run and does not use real travel or payment providers. Failure traces, screenshots, and video are saved under `e2e/test-results/`; the interactive report is available with `npm run report`. CI publishes the API, UI, and Integration dashboard using the Test Results badge above. The dashboard includes an overall result donut, category pass-rate bars, outcome percentages, and searchable/filterable component reports that expand to individual results and failure output.

### Optional API testing control plane

The standalone FastAPI app in `api-testing/` is not part of Docker Compose. It runs allowlisted, read-only HTTP checks against named profiles (`local`, and optionally `dev` or `staging`); callers cannot submit arbitrary URLs or request bodies. Keep it bound to loopback and use a unique local runner token.

With the API Gateway running, start it from the repository root:

```bash
cd api-testing
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
# Set API_TESTING_RUNNER_API_TOKEN to a unique local secret in api-testing/.env.
uvicorn api_testing.main:app --host 127.0.0.1 --port 8010
```

Its control API and interactive docs are available at `http://127.0.0.1:8010` and `http://127.0.0.1:8010/docs`. See [the API testing guide](api-testing/README.md) for run requests, profiles, suites, and separate quality-check commands.

Stop containers with `docker compose down`. To delete local PostgreSQL and Redis volumes too, run `docker compose down --volumes`; this permanently removes the local database/cache contents.

## Important workflows and rules

### Search and result selection

The browser calls Search through the gateway (`/api/v1/search/...`). Search calls Catalog over HTTP and Redis-caches flight and hotel pages. Catalog-backed flight and holiday results carry a Catalog `source_item_id`. A hotel result carries the ID of the room that matched the result's lowest bookable nightly price. Booking uses these IDs to request a fresh Catalog-validated quote.

Optional Groq output is off by default. Generated flights, hotel stays, and holiday packages are fictional bookable demo data with future dates and snapshots; their `ai_<uuid>` IDs allow Booking to validate and quote them without treating them as Catalog inventory. The Catalog seed separately provides deterministic, fictional Kyoto and Lisbon flight, hotel-room, and holiday-package records as bookable test inventory with stable IDs. When enabled, search criteria are sent to Groq; see the Search README for privacy, network, provider-cost and cache implications.

Combined search returns candidate flight/hotel bundles without converting unlike currencies. The UI offers booking only for a bundle with Catalog IDs and matching currencies; final availability and price are always checked at checkout.

### Quote, booking, payment, and booking assistant

1. The customer selects a Catalog-backed result and requests a quote.
2. Booking validates the Catalog selection, dates, quantity, price and availability; it stores an expiring quote and item snapshots.
3. Booking revalidates before creating a booking, then asks Catalog to reserve flight seats and hotel rooms.
4. Booking calls Payment with a supported mock outcome. Success confirms the booking and reservation. Failure paths release inventory; a persistence failure after payment triggers compensation.
5. Cancellation checks ownership/status/deadline, requests a mock refund where applicable, releases reserved inventory and restores the relevant promotional value.

Quotes are not availability guarantees. All cross-service mutations use idempotency keys. Payment accepts only the documented mock tokens and no real card number/CVV.

The authenticated booking assistant is available in the UI at `/chat` and through `POST /api/v1/chat`. It can list the caller's bookings, find the nearest or multiple upcoming bookings, and show a booking by reference. It uses deterministic intent matching, reads only owner-scoped booking data, and does not call an external AI service.

## API entry points

- Auth: `/api/v1/auth/*`
- Public Catalog reads: `/api/v1/airports`, `/api/v1/flights`, `/api/v1/hotels`, `/api/v1/holidays`, `/api/v1/promotions`, `/api/v1/booking-items`
- Search: `/api/v1/search/*`
- Profiles and saved searches: `/api/v1/user/*`
- Booking lifecycle: `/api/v1/bookings/*`
- Booking assistant: `POST /api/v1/chat`
- Demo Payment APIs: `/api/v1/payments/*` (normally called by Booking)

Catalog reservation mutation endpoints are private to Booking and are not exposed through the gateway. The gateway forwards `X-Correlation-ID`; Booking and Payment mutations also use `Idempotency-Key`. Authenticated APIs use Bearer access tokens. The gateway's `/docs` merges service OpenAPI documents; service-specific docs are available directly on each service port.

## Further reading

- [Local development and service startup](docs/local-development.md)
- [System architecture](docs/architecture.md)
- [API contracts](docs/api-contracts.md)
- [Data model and ownership](docs/data-model.md)
- [Booking workflow and compensation](docs/booking-workflow.md)
- [Product requirements](docs/product-requirements.md)
- [Deployment constraints](docs/deployment.md)
- [Standalone API testing control plane](api-testing/README.md)
- Service-specific guides: [Gateway](services/api_gateway/README.md), [Auth](services/auth_service/README.md), [Catalog](services/catalog_service/README.md), [Search](services/search_service/README.md), [User](services/user_service/README.md), [Booking](services/booking_service/README.md), [Payment](services/payment_service/README.md), and [Angular](frontend/travel-web/README.md).

## Safety and known limitations

All travel offers and user identities are fictional. The application simulates a booking against local Catalog inventory and performs mock payment only. It does not create real airline/hotel reservations or financial transactions. UI/payment screens must retain the warning **DEMO ONLY — no real payment will be processed**.

Other limitations include static demo inventory, hotel room counts not being date-specific, package inventory without a mutable stock counter, synchronous cross-service calls, in-process circuit breakers, and no production-grade secrets/session deployment. See the architecture and Booking READMEs before changing lifecycle assumptions.
