# System Architecture

## Architectural Style

The application is a service-oriented microservices demo: an Angular single
page application (SPA) calls a FastAPI API gateway, which routes to
independently deployable Python services. PostgreSQL is the durable store and
Redis provides cache and short-lived coordination. Services communicate over
REST. Local development uses Docker Compose; Azure and AWS are candidate
deployment platforms.

All catalog, travel, user, and payment data is fictional. Payment processing
is mock-only.

## Current Runtime Status

The Compose stack starts PostgreSQL, Redis, the API gateway, and all six
backend service containers. Every FastAPI service exposes `/health/live` and
`/health/ready`; Booking checks PostgreSQL, Auth, Catalog, and Payment. The
gateway routes Auth, public Catalog reads, Search, User, Booking, and Payment
requests, and serves a consolidated Swagger UI at `/docs`. The standalone
Angular frontend is available in `frontend/travel-web`; the gateway allows the
configured browser origin through `CORS_ALLOWED_ORIGINS` (defaulting to the
local Angular origin).

## High-Level Architecture

```mermaid
flowchart TD
    Browser[Angular SPA] --> Gateway[API Gateway]
    Gateway --> Auth[Auth Service]
    Gateway --> Catalog[Catalog Service]
    Gateway --> Search[Search Service]
    Gateway --> User[User Service]
    Gateway --> Booking[Booking Service]
    Gateway --> Payment[Payment Service]
    Search --> Catalog
    Search --> Redis[(Redis)]
    Auth --> Redis
    Booking --> Catalog
    Booking --> Payment
    Auth --> Postgres[(PostgreSQL)]
    Catalog --> Postgres
    User --> Postgres
    Booking --> Postgres
    Payment --> Postgres
```

The diagram shows logical responsibilities, not unrestricted database access.
Each service owns its schema or database and accesses only its own tables.

## Catalog Service Status

The Catalog Service owns fictional airport, airline, flight, hotel, room,
holiday-package, and promotion records. Its read API is versioned under
`/api/v1`; it owns a separate Alembic version table and exposes PostgreSQL
readiness. Catalog tables are prefixed to coexist in the local shared database.
Cross-product filtering, combined searches, result normalization, and caching
are owned by the Search Service.

## Search Service Status

Search orchestrates flight, hotel, holiday, combined, and autocomplete requests
through Catalog's read API. It validates public query parameters and normalizes
responses while preserving Catalog IDs needed to book inventory: flight UUIDs,
the matching lowest-priced room UUID for hotel results, and package UUIDs for
holidays. AI-generated flights, hotel stays, and holiday packages can be booked
as demo data from their validated snapshots without Catalog inventory.
AI holiday packages instead carry complete fictional booking data and an
`ai_<uuid>` ID; Booking validates the frozen demo snapshot and does not reserve
Catalog inventory for those items. Flight and hotel searches are cached in
Redis; holiday searches check Catalog first on every request so deterministic
catalog results always win. When a destination search returns fewer than the
configured minimum, Search fills first-page slots with validated Groq packages.
Broad holiday searches without a destination retain the Catalog page and append
bookable demo packages. Search uses a criteria cache before calling Groq on a
cache miss. Groq is disabled by default. The Catalog seed also includes separate
deterministic Kyoto and Lisbon test inventory that is returned as ordinary
bookable Catalog results with stable IDs; generated packages remain separate
from Catalog. The Catalog seed command invalidates only `groq:*` Redis keys.
Search remains read-only and owns no database tables.

## User Service Status

User owns profile preferences and saved searches in its own Alembic-managed
tables. It locally verifies Auth-issued JWT claims and calls Auth's introspection
API to reject revoked refresh sessions; it never queries Auth's private tables.
It enforces saved-search ownership, validates normalized criteria, and calls
Search's HTTP API when an owned search is run. The gateway forwards User API
traffic and the bearer token. User's migration references Auth's `users.id`
only for referential integrity.

## Payment Service Status

Payment owns mock transactions, promotional-credit balances, transactional
credit allocations, and refund idempotency records. It validates Auth tokens
locally and introspects them to reject revoked sessions; it references Auth
users only for foreign-key integrity. Authorization is deterministic and
mock-only, idempotent, and atomically consumes eligible credits. Full refunds
restore the original credit allocations. The gateway forwards the bearer token,
idempotency key, and correlation ID. Payment does not call a real gateway or
read Booking tables.

## Service Responsibilities

### `api-gateway`

Provides a stable frontend entry point, routing, CORS, correlation IDs,
common request logging, and optional rate limiting. It has no business logic
or core business data.

### `auth-service`

Owns registration, login, JWT issuance, refresh-token rotation and revocation,
logout, identity details, roles, and password hashing. User preference profiles
are owned by the User Service.

### `catalog-service`

Owns airports, airlines, flights, hotels, rooms, holiday packages,
promotions, seed data, and basic catalog queries.

### `search-service`

Coordinates searches across product types, including combined search,
filtering, sorting, pagination, normalization, and caching.

### `user-service`

Owns user profile data, saved searches, and preferences.

### `booking-service`

Owns quotes, booking lifecycle and references, snapshots, updates, retrieval,
and cancellation. It validates Catalog availability/prices and calls Catalog's
private inventory reservation API and Payment's mock authorization/refund API;
it never reads either service's private tables. Auth introspection rejects
revoked sessions, and every customer read/write is owner-scoped. The gateway
forwards `/api/v1/bookings/*` and `/api/v1/chat`, forwarding the bearer,
correlation, and idempotency headers where applicable. The deterministic chat
assistant lives in Booking Service and reads bookings only through owner-scoped
queries; it does not call an external AI provider.

### `payment-service`

Owns mock authorization/capture/failure/decline outcomes, full mock refunds,
payment records, and promotional-credit deduction/restoration.

## Data Ownership

- Users and refresh tokens: Auth Service.
- Airports, airlines, flights, hotels, rooms, packages, and promotions:
  Catalog Service.
- Saved searches and preferences: User Service.
- Bookings, booking items, and travellers: Booking Service.
- Payment transactions and promotional credits: Payment Service.

Services communicate through APIs and must not query another service's
private tables. The Payment Service owns promotional credits because they
affect payment and refund operations.

## Communication and Authentication

The initial implementation uses synchronous REST. The frontend calls the
gateway; the gateway routes requests. Search calls Catalog, and Booking calls
Catalog for revalidation and Payment for mock payment operations. An event
broker is not required initially.

The Auth Service issues short-lived access tokens and refresh tokens. The
frontend sends the access token in the `Authorization` header. On an
unauthorized response caused by expiry, the frontend requests one refresh,
rotates tokens, and retries the original request once. Refresh tokens are
stored as hashes when persisted and can be revoked.

## Booking Architecture

The client requests a quote; Booking validates item availability and pricing
through Catalog and returns an expiring quote. At booking time, Booking
revalidates availability and price, reserves inventory with Catalog, then
invokes Payment with an idempotency key. Failed payment releases inventory;
failed local persistence after payment triggers an idempotent refund and release.
Catalog reservation mutations require a separately configured shared service
token and keep allocations in Catalog-owned storage. Quotes are not availability
guarantees. See `booking-workflow.md` for lifecycle and compensation rules.

## Database and Cache Strategy

- Locally, services may share a PostgreSQL container using separate schemas
  or databases. Production should use managed PostgreSQL with stronger service
  isolation.
- Alembic migrations are owned and run by each service.
- Seed data must be deterministic and idempotent.
- Redis may support search-result caching, rate limiting, short-lived
  authentication metadata, distributed locks, idempotency records, and
  temporary quote storage. AI holiday suggestions use a separate cache namespace
  and cannot overwrite deterministic Catalog results.
- Redis is not the source of truth for users, bookings, or payments.

## Observability

Propagate a correlation ID through requests and service calls. Every service
provides `/health/live` and `/health/ready`. Use structured logs and exclude
passwords, tokens, payment tokens, and unnecessary customer details. Future
options include OpenTelemetry, Prometheus, Grafana, distributed tracing, and
centralized log aggregation.

## Trade-offs

- REST keeps the initial implementation understandable; asynchronous events
  may be added later for booking and payment changes.
- A shared local PostgreSQL instance simplifies setup; production must retain
  service ownership and isolation.
- Mock integrations are deterministic and safe for learning but do not model
  all real travel or payment concerns. Optional Groq holiday inspiration shares
  minimal search criteria with an external provider, adding network, privacy, and
  cost considerations; it is not a travel-provider integration.
- A gateway provides one frontend endpoint but must not become a business
  logic monolith.

## Decisions to Finalize During Implementation

Choose the exact framework/library versions, database schema isolation,
token lifetimes, Redis expiration policies, deployment platform, and
observability tooling before they are required by implementation. Keep the
mock-only and fictional-data constraints unchanged.
