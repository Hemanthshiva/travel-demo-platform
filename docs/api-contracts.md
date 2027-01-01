# API Contracts

## General Conventions

All routes use the `/api/v1` prefix. Requests and responses use JSON unless
otherwise noted. Timestamps use UTC ISO 8601, for example
`2026-06-01T10:30:00Z`. Travel dates use `YYYY-MM-DD`.

Authenticated requests include the access token issued at login using the
standard Bearer authorization scheme.

Mutating booking and payment operations require a unique client-generated
idempotency key:

```http
Idempotency-Key: <unique-key>
```

Collections support `page` (starting at 1) and `page_size` (1–100) and use
`{"items": [], "page": 1, "page_size": 20, "total": 0, "pages": 0}` as
the Catalog Service page envelope. Query parameters, enum values, response
fields, and limits must be documented by each service's OpenAPI schema.

## Error Format

All services return a consistent safe error shape:

```json
{
  "error": {
    "code": "BOOKING_NOT_AVAILABLE",
    "message": "The selected travel item is no longer available.",
    "details": {},
    "correlation_id": "7a13c8e4-4d45-4a34-8f31-15b23ed6df00"
  }
}
```

Common codes: `VALIDATION_ERROR`, `UNAUTHORIZED`, `FORBIDDEN`, `NOT_FOUND`,
`ACCESS_DENIED`, `CONFLICT`, `BOOKING_NOT_AVAILABLE`, `INVALID_BOOKING_STATE`,
`PAYMENT_DECLINED`, `PAYMENT_FAILED`, `INSUFFICIENT_CREDITS`, `EXPIRED_CREDIT`,
`PROMOTIONAL_CREDIT_INVALID`, `IDEMPOTENCY_CONFLICT`, and `INTERNAL_ERROR`.
Never return internal exceptions, secrets, or payment tokens.

## Authentication

- `POST /api/v1/auth/register`: register with email, password, first name,
  and last name.
- `POST /api/v1/auth/login`: authenticate and return user, access token,
  refresh token, and token type.
- `POST /api/v1/auth/refresh`: rotate a refresh token and return a new pair.
- `POST /api/v1/auth/logout`: revoke the current refresh session; authentication
  is required and access tokens bound to that session stop working.
- `GET /api/v1/auth/me`: return the authenticated user's profile.
- `GET /api/v1/auth/token/introspect`: internal service validation; return only
  the user ID when the access token and its refresh session remain active.

Example registration request:

```json
{
  "email": "demo.customer@example.test",
  "password": "LocalOnlyPassword123!",
  "first_name": "Demo",
  "last_name": "Customer"
}
```

Responses must not expose password hashes or stored refresh-token hashes.
Refresh tokens are rotated and revocable.

## Catalog and Search

The Catalog Service exposes read routes for airports, flights, hotels,
holidays, and promotions. The Search Service is the public orchestration API;
it calls Catalog over HTTP and never reads Catalog tables directly. Catalog-backed
flight, hotel, and holiday Search results include `source_item_id`: respectively
a flight UUID, the matching bookable room UUID, or a package UUID. AI-generated
flight and hotel ideas have no Catalog ID and cannot be booked. AI-generated
holiday packages instead include an `ai_<uuid>` ID and a complete demo snapshot
that Booking validates for a simulated quote without contacting Catalog.
Catalog also exposes
`GET /api/v1/holidays/featured` and
`GET /api/v1/holidays/popular`, each using the standard page envelope and
ordering packages by popularity score and rating. The landing page uses these
routes to select featured packages and popular destinations.

### Flight Search

`GET /api/v1/search/flights` accepts `origin`, `destination`,
`departure_date`, optional `return_date`, `travellers` (1–9), `cabin_class`,
`min_price`, `max_price`, `airline`, `max_stops`, `sort` (`price`, `departure`,
`duration`), `page`, `page_size`, and `nocache`. Departure must not be in the
past; return, when supplied, must be later than departure; origin and
destination must differ.

### Hotel Search

`GET /api/v1/search/hotels` accepts `destination`, `check_in`, `check_out`,
`rooms` (1–5), `guests`, `min_price`, `max_price`, `min_star_rating`,
`guest_rating_min`, `refundable_only`, repeatable `amenities`, `sort` (`price`,
`rating`, `distance`), `page`, `page_size`, and `nocache`. Check-in cannot be in
the past and must precede check-out. Price bounds must be ordered.

### Holiday Search

`GET /api/v1/search/holidays` accepts optional `destination`, `start_date`,
`duration_days`, `travellers`, `min_price`, `max_price`, `rating_min`,
`package_type`, `flexible`, `season_tag`, `sort` (`price`, `rating`), `page`,
`page_size`, `nocache`, and `groq_refresh`. Supplied start dates cannot be in the
past. With `flexible=true`,
Catalog matches flexible packages by destination and the requested season tag
(or the season inferred from `start_date`) and ignores the advertised date
window.

Holiday responses retain the Catalog page envelope and add `source` (`catalog`,
`mixed`, or `groq`). For destination searches, Catalog results appear first; when
the first page has fewer than `GROQ_MIN_RESULTS_BEFORE_FALLBACK` (default 4)
matches, Search may append validated, cached Groq ideas to fill it. For broad
searches without a destination, Catalog pagination remains unchanged and the
response may include AI ideas in the separate `recommendations` array. Holiday
demo packages returned as items and eligible generated flight/hotel results
carry an `ai_<uuid>` ID and a complete fictional snapshot. They can be quoted
and booked through the normal demo payment flow without Catalog inventory.
`groq_refresh=true` forces fresh generation rather than reading the Groq cache.
Groq is disabled by default and receives destination, season/date preference,
duration, traveller count, and safe filters when invoked.

### Combined Flight and Hotel Search

`GET /api/v1/search/combined` accepts `origin`, `destination`,
`departure_date`, optional `return_date`, `travellers` (1–9), and `rooms` (1–5).
It returns `{ "flights": [], "hotels": [], "bundles": [] }`; each bundle pairs
an outbound flight with a hotel in that flight's destination city. Component
prices and currencies are kept separate. Combined results are not cached.

### Autocomplete

`GET /api/v1/search/suggestions` accepts `q` and optional `limit` (1–20), and
returns airport-code/name and destination-city suggestions.

Flight, hotel, and holiday result collections use the standard page envelope.
Their cache can be bypassed with `nocache=true`; combined searches and
suggestions are not cached.

## User Profiles and Saved Searches

The User Service API is under `/api/v1/user`; every endpoint requires a valid
Auth Service access token and operates only on the token subject's data.

- `GET /api/v1/user/profile`: get preferences, creating defaults on first read.
- `PATCH /api/v1/user/profile`: partially update `preferred_currency`,
  `preferred_language`, and/or `notification_opt_in`.
- `POST /api/v1/user/saved-searches`: create a saved search with validated
  `display_name`, `search_type`, and `search_parameters`. Holiday criteria may
  include `flexible` and `season_tag`.
- `GET /api/v1/user/saved-searches`: list the current user's searches; supports
  `search_type`, `page`, and `page_size`.
- `GET /api/v1/user/saved-searches/{id}`: retrieve an owned saved search.
- `PATCH /api/v1/user/saved-searches/{id}`: rename or update validated criteria.
- `POST /api/v1/user/saved-searches/{id}/run`: execute the owned criteria
  through the Search Service API and return typed live results, including holiday
  `source` and merged holiday items carrying `is_ai_generated` when the Groq
  fallback is used.
- `DELETE /api/v1/user/saved-searches/{id}`: delete an owned saved search.

Collections use the standard page envelope. Unknown saved-search IDs return
`404 NOT_FOUND`; records owned by another user return `403 ACCESS_DENIED`. A
Search Service connection failure on `/run` returns `404 DEPENDENCY_UNAVAILABLE`.

## Bookings

All booking routes require a valid, non-revoked Auth access token and enforce
ownership. A request for another user's booking returns `403 ACCESS_DENIED`.
Mutating creation and cancellation calls require `Idempotency-Key`.

### Request a Quote

`POST /api/v1/bookings/quote` accepts `booking_type`, `items` (each with
`item_type`, `source_item_id`, and `quantity`), traveller details, `start_date`,
and optional `end_date`. Item types are `FLIGHT`, `HOTEL`, or `PACKAGE`; booking
types are `FLIGHT`, `HOTEL`, `HOLIDAY`, or `COMBINED`. Catalog supplies current
availability, currency, price, and the snapshot; client totals are never used.

```json
{
  "booking_type": "FLIGHT",
  "items": [
    {
      "item_type": "FLIGHT",
      "source_item_id": "00000000-0000-0000-0000-000000000010",
      "quantity": 1
    }
  ],
  "travellers": [
    {"first_name": "Demo", "last_name": "Traveller", "traveller_type": "ADULT"}
  ],
  "start_date": "2027-06-01"
}
```

Returns `quote_id`, `items_snapshot`, `subtotal`, `promo_credit_max`,
`total_amount`, `currency`, and `expires_at`. Quotes expire after 15 minutes by
default and do not guarantee availability until a Catalog reservation is made.

### Create a Booking

`POST /api/v1/bookings` requires an `Idempotency-Key` and accepts `quote_id`,
optional travellers (must match the quote), optional `contact_email`, and
`payment` (`method`, optional supported mock token, and
`promotional_credit_amount`). Catalog availability and price are checked again,
then inventory is reserved before Payment is called.

```json
{
  "quote_id": "00000000-0000-0000-0000-000000000020",
  "payment": {
    "method": "MOCK_CARD",
    "mock_payment_token": "mock_success_token",
    "promotional_credit_amount": 0
  }
}
```

### Retrieve, Update, and Cancel

- `GET /api/v1/bookings`: list the caller's bookings; supports `status`,
  `booking_type`, `from_date`, `to_date`, `page`, and `page_size`.
- `GET /api/v1/bookings/{id}`: retrieve an owned booking with items/travellers.
- `PATCH /api/v1/bookings/{id}`: update traveller details and/or `contact_email`;
  charged items, dates, quantities, and prices cannot be changed.
- `POST /api/v1/bookings/{id}/cancel`: cancel an eligible booking; accepts an
  optional `{ "reason": "..." }` body and requires `Idempotency-Key`.

Cancellation returns `{ "cancelled_ref", "refund_amount", "promo_restored",
"status" }`. The cancellation deadline is midnight UTC at the booking start
date. The refund amount is the mock-card portion; promotional value is reported
separately and restored by Payment.

### Booking Assistant

`POST /api/v1/chat` is authenticated and handled by Booking Service. It accepts
one message (1–500 characters) and can list the caller's bookings, find upcoming
trips, or return details for a booking reference. Booking references are
case-insensitive. Upcoming searches return future `PENDING` and `CONFIRMED`
bookings in travel-date order; a singular next-trip request returns the nearest
one, while plural requests return up to ten. Results are always scoped to the
authenticated user; another user's reference returns the same not-found reply
as an unknown reference. Intent matching is deterministic and does not call an
external AI service.

```json
{ "message": "show details for booking ABCDE12345" }
```

Natural-language examples include `"can you get my upcoming booking"` and
`"show my upcoming bookings"`.

The response contains a human-readable `reply` and an optional structured
`bookings` array of the same shape returned by `GET /api/v1/bookings`. Listing
with no bookings returns an empty array; unknown requests return guidance and
`bookings: null`. The deterministic assistant uses no external AI or travel
provider.

## Contract and Schema Checks

FastAPI generates the service schemas and the API Gateway composes them into
the public contract. CI validates each service schema and the composed schema
with `openapi-spec-validator`, compares the public contract against
`contracts/openapi/travel-app.json` with `oasdiff`, and checks generated
Angular API types are up to date.

When intentionally changing the public API, regenerate and review the baseline
with:

```sh
python -m services.export_openapi --output contracts/openapi/travel-app.json
```

Then generate the Angular types and run contract validation:

```sh
python -m pytest services/tests/test_openapi_contracts.py
mkdir -p .contract-build
python -m services.export_openapi --output .contract-build/current.json
cd frontend/travel-web
npm run generate:api-types
```

Commit reviewed changes to the baseline and generated type declarations along
with the schema changes. The existing endpoint behavior tests remain necessary
for rules such as booking ownership, which OpenAPI cannot express.
Breaking changes to the existing `/api/v1` contract fail pull-request CI and
should be introduced through an explicitly versioned API rather than by
silently replacing the baseline.

## Payments

Payment endpoints are normally called by Booking Service. Gateway exposure is
for the demo only and must not accept real card details. Every route requires a
valid, non-revoked Auth access token and operates only on the token subject's
payment data. The optional `user_id` in an authorization request must equal the
authenticated subject.

- `POST /api/v1/payments/quote`: accepts `booking_id`, `total_amount`,
  `currency`, `promotional_credit_amount`, and `payment_amount`. Credit plus
  payment amounts must equal the total; requested credits must be active,
  unexpired, user-owned, and denominated in that currency. Returns
  `subtotal`, `discount`, `payable`, `currency`, and `credits_applied`.
- `POST /api/v1/payments/authorize`: accepts `booking_id`, `user_id`,
  `total_amount`, `currency`, and nested `payment_method` containing `type`,
  optional `demo_card_id`, `mock_payment_token`, and
  `promotional_credit_amount`; requires `Idempotency-Key`. Card IDs must belong
  to the authenticated user. The mock token selects the deterministic demo
  outcome; card-only and combined successful payments are immediately captured.
  Credit-only payments do not accept a card.
- `GET /api/v1/payments/credits`: list the caller's active, unexpired credits.
- `GET /api/v1/payments/cards`: list the caller's saved demo cards, returning
  only cardholder label, network brand, last four display digits, expiry, and ID.
- `POST /api/v1/payments/credits/apply`: validate and calculate a proposed
  credit deduction without changing balances.
- `POST /api/v1/payments/credits/restore`: requires `Idempotency-Key`; restore
  only an un-restored amount allocated to an owned payment.
- `GET /api/v1/payments/transactions`: list the caller's transactions; supports
  `booking_id`, `status`, `page`, and `page_size` filters.
- `GET /api/v1/payments/transactions/{transaction_id}`: retrieve an owned
  transaction; cross-user access returns `403 ACCESS_DENIED`.
- `POST /api/v1/payments/transactions/{transaction_id}/refund`: requires
  `Idempotency-Key`; perform an idempotent full mock refund of an authorized or
  captured transaction and restore the remaining promotional-credit
  allocations. A transaction can be refunded only once.

Idempotency keys are scoped by operation and expire after a configurable TTL
(default 24 hours). During the TTL, an identical request replays the original
result; a different request with the same key returns `409 IDEMPOTENCY_CONFLICT`.
Expired authorization and credit-restore keys may be reused without deleting
auditable operation history. Refund uniqueness is permanent per transaction, so
an expired refund key cannot trigger a second refund. Responses never include
`mock_payment_token` or internal idempotency fingerprints.

## Health

Every service implements `GET /health/live` to indicate that its process is
running and `GET /health/ready` to indicate that required dependencies, such
as PostgreSQL or Redis, are available.
