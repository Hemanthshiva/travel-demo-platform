# Booking and Payment Workflow

## Booking Lifecycle

Supported booking statuses:

```text
PENDING
CONFIRMED
CANCELLED
FAILED
COMPLETED
```

Valid transitions:

```text
PENDING -> CONFIRMED
PENDING -> FAILED
PENDING -> CANCELLED
CONFIRMED -> COMPLETED
CONFIRMED -> CANCELLED
```

Reject all other transitions, including `CANCELLED -> CONFIRMED`,
`COMPLETED -> PENDING`, and `FAILED -> COMPLETED`. Record state changes with
timestamps and correlation identifiers.

Payment transaction status is tracked separately from booking status. A
successful mock payment does not, by itself, mean the booking has been
created.

## Booking Process

1. The customer searches, selects one or more items, and requests a quote.
2. Booking validates the request and obtains current availability and pricing
   from Catalog.
3. Booking returns an expiring quote with item snapshots and a price
   breakdown.
4. The customer provides traveller information and selects a mock payment
   method.
5. The client submits the booking with an idempotency key.
6. Booking revalidates availability and price; never trust client-supplied
   totals or availability.
7. Catalog atomically reserves selected flight seats and hotel rooms using a
   private Booking-Service credential; repeated reservation requests are
   idempotent.
8. Payment authorizes mock-card payment, promotional credits, or both.
9. On success, Booking confirms the Catalog allocation, persists the payment
   transaction ID, transitions to `CONFIRMED`, and returns its reference. On a
   decline/failure, it releases inventory and transitions to `FAILED`.

## Quote Rules

A quote records its identifier, user, selected item snapshots, price
breakdown, currency, creation time, expiry time, and status. A quote cannot be
used after expiry. The default expiry is about 15 minutes and must be
configurable for local development. A quote does not guarantee availability
until a booking is confirmed.

## Mock Payment Methods

| Token | Outcome |
| --- | --- |
| `mock_success_token` | Successful authorization. |
| `mock_declined_token` | Declined payment. |
| `mock_failed_token` | Technical payment failure. |
| `mock_timeout_token` | Simulated timeout or downstream delay. |

Tokens are fictional, not card numbers, and must not be logged, persisted
unnecessarily, or returned to users.

Promotional credits can be used only when they exist, belong to the
authenticated customer, are active and unexpired, and have sufficient
balance in the booking currency. The Payment quote accepts `total_amount`,
`promotional_credit_amount`, and `payment_amount`; credit plus payment must
equal the total. Combined payment is allowed. Deduct credit atomically only
after successful mock processing, so declined, failed, and timed-out attempts
do not consume promotional value. Credit restores are limited to allocations
previously debited by that owned payment.

## Idempotency

Booking creation and Payment authorization, credit restoration, and refund
operations require idempotency keys. Payment keys default to a 24-hour TTL,
configurable per service. During that interval, an equivalent request returns
the original result and a different payload returns a conflict. Expired
authorization and restoration keys may be reused while preserving archived
audit records. A payment transaction can have only one full refund even after
the refund key's TTL expires. Retries must not create duplicate transactions,
credit deductions, or refunds.

PostgreSQL is the durable source of truth for idempotency; it is not held only
in process memory or Redis.

## Failure Handling

### Payment Fails Before Booking Creation

Do not create a confirmed booking. Record a failed attempt if one exists and
do not deduct promotional credits unless the payment operation succeeds.

### Payment Succeeds but Booking Creation Fails

Attempt an idempotent mock refund (which restores Payment-owned promotional
credits) and release the Catalog reservation. Keep the durable operation
`PENDING` until the booking commit outcome can be retried or compensated; do not
issue a second charge. Preserve correlation and transaction identifiers for
troubleshooting without logging payment tokens or traveller payloads.

### Availability Changes

If availability changes between quote and booking, reject with
`BOOKING_NOT_AVAILABLE`, do not authorize payment, and require a new quote.

## Booking Updates

An update verifies ownership and allows changes only to traveller details and
contact email on confirmed bookings before the cancellation deadline. Item,
quantity, date, or price changes require a new quote and booking; those fields
cannot be patched onto an already charged booking. Preserve the booking
reference. Updates to cancelled, completed, or failed bookings are rejected.

## Cancellation

Cancellation verifies ownership, confirmed status, and deadline; calls the
idempotent Payment refund (which restores credits) and Catalog release; then
sets the booking status to `CANCELLED`. The deadline is midnight UTC on
`start_date`. The response reports the reference, card refund amount, restored
promotion amount, and status. A stable cancellation idempotency key lets retries
resume safely after downstream or database failures.

## Security

- Recalculate prices and validate availability on the server.
- Enforce ownership on every customer booking operation; never provide an
  admin bypass.
- Protect Catalog inventory mutation endpoints with a separate shared service
  token, configured outside the image and compared in constant time.
- Never expose or log payment tokens.
- Do not log traveller details unnecessarily.
- Never accept or store real card data.
- Display **DEMO ONLY — no real payment will be processed** on payment screens.
