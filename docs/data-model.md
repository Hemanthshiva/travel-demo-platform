# Data Model

## General Rules

- Use UUIDs or another non-sequential identifier for externally addressable
  records.
- Store timestamps in UTC and expose them in ISO 8601 format.
- Enforce required relationships and invariants with database constraints.
- Index frequently filtered and joined fields.
- Preserve booking-item snapshots so historical bookings remain understandable
  after catalog changes.
- Use JSON only for flexible criteria or snapshots, not core relational data.
- Use fixed-precision decimal values for monetary amounts and store an ISO
  4217 currency code alongside each amount.
- Never store real card numbers or CVVs. Do not expose mock payment tokens.

## Auth Service

### User

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `id` | UUID | Yes | Primary key. |
| `email` | String | Yes | Unique and normalized. |
| `password_hash` | String | Yes | Never expose the hash. |
| `first_name` | String | Yes | Seed with fictional names. |
| `last_name` | String | Yes | Seed with fictional names. |
| `role` | Enum | Yes | `CUSTOMER` or `ADMIN`. |
| `is_active` | Boolean | Yes | Defaults to true. |
| `created_at` | Timestamp | Yes | UTC. |
| `updated_at` | Timestamp | Yes | UTC. |

### RefreshToken

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `id` | UUID | Yes | Primary key. |
| `user_id` | UUID | Yes | References the owning user. |
| `token_hash` | String | Yes | Store the hash, not the raw token. |
| `expires_at` | Timestamp | Yes | UTC expiration time. |
| `revoked_at` | Timestamp | No | Null until revoked. |
| `created_at` | Timestamp | Yes | UTC. |
| `replaced_by_token_id` | UUID | No | Rotation tracking. |

## Catalog Service

### Airport

Fields: `id`, `code`, `name`, `city`, `country`, and `timezone`. Airport code
must be unique; seed only fictional but realistic-looking data.

### Airline

Fields: `id`, `code`, and `name`.

### Flight

Fields: `id`, `airline_id`, `flight_number`, `origin_airport_id`,
`destination_airport_id`, `departure_time`, `arrival_time`,
`duration_minutes`, `stops`, `cabin_class`, `available_seats`, `price`, and
`currency`.

Constraints: origin and destination differ, arrival follows departure,
available seats are non-negative, and price is non-negative.

### Hotel

Fields: `id`, `name`, `city`, `country`, `address`, `latitude`, `longitude`,
`star_rating`, `guest_rating`, and `description`. Catalog Service normalizes
amenities in a hotel-to-amenity association table so filters can require
multiple amenities without storing core relational data in JSON.

### Room

Fields: `id`, `hotel_id`, `room_type`, `capacity`, `nightly_price`,
`currency`, `refundable`, and `available_rooms`. Currency is stored with each
nightly price to follow the monetary amount rule above.

### HolidayPackage

Fields: `id`, `name`, `destination`, `description`, `duration_days`, `price`,
`currency`, `rating`, `package_type`, `included_items`, `available_from`,
`available_until`, `is_featured`, `display_period`, `flexible_dates`,
`season_tags`, and `popularity_score`. `included_items` may be a JSON array of
descriptive content. The optional date bounds support advertised-date catalog
searches but are not live inventory. Flexible packages can be found by
destination and a matching comma-separated season/theme tag without applying
the advertised date bounds. Featured and popular lists are ordered by
`popularity_score` then rating.

### Promotion

Fields: `id`, `code`, `description`, `discount_type`, `discount_value`,
`valid_from`, `valid_until`, `usage_limit`, and `active`.

## User Service

### UserProfile

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `user_id` | UUID | Yes | Primary key and foreign key to Auth Service `users.id`. |
| `preferred_currency` | String | Yes | ISO 4217 code; defaults to `GBP`. |
| `preferred_language` | String | Yes | IETF language tag; defaults to `en-GB`. |
| `notification_opt_in` | Boolean | Yes | Defaults to `false`. |
| `created_at` | Timestamp | Yes | UTC. |
| `updated_at` | Timestamp | Yes | UTC. |

### SavedSearch

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `id` | UUID | Yes | Primary key. |
| `user_id` | UUID | Yes | Foreign key to Auth Service `users.id`; ownership is enforced by the service. |
| `search_type` | Enum | Yes | `FLIGHT`, `HOTEL`, `HOLIDAY`, or `COMBINED`. |
| `display_name` | String | Yes | User-provided label. |
| `search_parameters` | JSON | Yes | Validated criteria for the search type. |
| `created_at` | Timestamp | Yes | UTC. |
| `updated_at` | Timestamp | Yes | UTC. |

## Booking Service

### Booking

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `id` | UUID | Yes | Primary key. |
| `booking_reference` | String | Yes | Unique random 10-character reference, or `DEMO-AI-` plus a 10-character suffix for AI holiday demo bookings. |
| `user_id` | UUID | Yes | Owner; authorization is enforced by the service. |
| `booking_type` | Enum | Yes | Flight, hotel, holiday, or combined. |
| `status` | Enum | Yes | See `booking-workflow.md`. |
| `start_date` | Date | Yes | Travel start date. |
| `end_date` | Date | No | Null where not applicable. |
| `total_amount` | Decimal | Yes | Non-negative. |
| `promotional_credit_amount` | Decimal | Yes | Non-negative. |
| `payment_amount` | Decimal | Yes | Non-negative. |
| `currency` | String | Yes | ISO 4217 code. |
| `cancellation_deadline` | Timestamp | Yes | Midnight UTC at the booking start date. |
| `created_at` | Timestamp | Yes | UTC. |
| `updated_at` | Timestamp | Yes | UTC. |

Booking references must be unique, monetary values non-negative, and state
transitions validated. `payment_transaction_id` references the Payment Service
transaction without a cross-service database foreign key; `contact_email` is
optional contact information. Index `(user_id, status)` for the owner list.

### BookingItem

Fields: `id`, `booking_id`, `item_type`, `source_item_id`, `item_snapshot`,
`quantity`, `unit_price`, and `total_price`. The snapshot preserves catalog
details and prices at booking time.

### Traveller

Fields: `id`, `booking_id`, `first_name`, `last_name`, `date_of_birth`,
`nationality`, and `traveller_type`. Use fictional data in seed records and
avoid unnecessary exposure in logs.

### BookingQuote and BookingOperation

`BookingQuote` stores the user, type, currency, calculated subtotal/discount/
total, date window, Catalog item and traveller snapshots, expiry, and creation
time. `BookingOperation` stores the unique idempotency key, owner, booking,
request fingerprint, operation type/status, and safe error code/status for
create and cancel recovery. The fingerprint hashes the request and never stores
the raw mock payment token. Matching retries replay the original safe failure
status as well as successful results.

Catalog owns `catalog_booking_reservation`, which records each booking's
normalized inventory allocations, request fingerprint, reservation state, and
unique idempotency keys for reserve/confirm/release. Catalog alone decrements
and restores flight/room inventory; Booking calls its protected HTTP API.

## Payment Service

### PaymentTransaction

Fields: `id`, `booking_id`, `user_id`, optional `demo_card_id`, `provider`,
`payment_method_type`, `mock_payment_token`, `amount`, `currency`, `status`, `transaction_reference`,
`idempotency_key`, `idempotency_expires_at`, `request_fingerprint`,
`created_at`, and `updated_at`. `booking_id` is provided by the caller and is
not a foreign key owned by Payment; `user_id` references the Auth Service user
for referential integrity. `provider` is always `MOCK`. Payment methods are
`MOCK_CARD`, `PROMO_CREDIT`, or `COMBINED`. Statuses are `AUTHORIZED`,
`CAPTURED`, `FAILED`, `DECLINED`, and `REFUNDED`. Amounts are non-negative,
transaction references and active idempotency keys are unique. Never expose or
log `mock_payment_token` or the internal request fingerprint.

### DemoPaymentCard

Fields: `id`, `user_id`, `card_key`, `cardholder_name`, `brand`, `last_four`,
`expiry_month`, `expiry_year`, `is_active`, and `created_at`. The supported
brands are `VISA`, `MASTERCARD`, and `AMEX`. These are fictional display profiles
for demo checkout only; the model intentionally has no full card number, CVV, or
network credential fields. Demo cards are owned by an Auth user and authorization
checks ownership before associating the selected card with a transaction.

### PromotionalCredit

Fields: `id`, `user_id`, `credit_code`, `balance`, `currency`, `expires_at`,
`status`, and `created_at`. Status may be `ACTIVE`, `EXPIRED`, or `USED_UP`.
Credit balances are non-negative and are updated atomically to prevent double
spending. Active listing and application exclude expired or zero-balance
credits.

`PaymentCreditAllocation` records the credit balances and amounts debited by a
successful transaction, and tracks partial restoration. `PaymentRefund` is a
one-per-transaction audit/idempotency record for full refunds. The
`CreditRestoreOperation` table records explicit partial restore requests and
idempotency. Idempotency operation records store a request fingerprint and TTL
expiry; records are retained when a key is archived for reuse so financial
audit history is preserved.

## Suggested Indexes

- `user.email`
- `airport.code`
- `flight.origin_airport_id`, `flight.destination_airport_id`, and
  `flight.departure_time`
- `hotel.city`, `hotel.star_rating`, and `hotel.guest_rating`
- `booking(user_id, status)`, unique `booking.booking_reference`, and
  `booking_item(booking_id)`
- `saved_search.user_id`
- `saved_search(user_id, search_type)`
- `payment_transaction(booking_id)` and unique `payment_transaction(idempotency_key)`
- `promotional_credit(user_id, status)` and unique `promotional_credit(user_id, credit_code)`
- Unique `payment_refund(transaction_id)` and unique idempotency keys for refund and credit-restore operations

## Data Ownership

- User and RefreshToken: Auth Service.
- Airport, Airline, Flight, Hotel, Room, HolidayPackage, and Promotion:
  Catalog Service.
- UserProfile and SavedSearch: User Service.
- Booking, BookingItem, and Traveller: Booking Service.
- PaymentTransaction, DemoPaymentCard, and PromotionalCredit: Payment Service.

## Seed Data Rules

Seed data must be fictional, deterministic, and safe to rerun. Use `.test`
email addresses, include available and sold-out search cases, and provide
enough records to exercise filters and pagination.
