# Testing the Booking API with Postman

This guide covers the Milestone 7 Booking Service API, its Auth prerequisites, a complete quote-to-cancellation flow, and useful positive and negative tests.

## Base URLs and API documentation

Use Auth directly for login. The API Gateway currently does not proxy Auth routes. Use the Gateway for Booking requests.

| Variable | Value |
|---|---|
| `authUrl` | `http://localhost:8001` |
| `apiUrl` | `http://localhost:8000` |
| `accessToken` | Set from the Auth login response |
| `refreshToken` | Set from the Auth login response |
| `quoteId` | Set from a quote response |
| `bookingId` | Set from a booking response |

Interactive API documentation is available at:

- Auth: `http://localhost:8001/docs`
- Catalog: `http://localhost:8002/docs`
- Search: `http://localhost:8003/docs`
- User: `http://localhost:8004/docs`
- Booking: `http://localhost:8005/docs`
- Payment: `http://localhost:8006/docs`

## Postman authorization setup

For Booking requests, set **Authorization → Bearer Token** to `{{accessToken}}`. Alternatively, add this header to the request or collection:

```text
Authorization: Bearer {{accessToken}}
```

Use `Content-Type: application/json` for requests with a JSON body.

## Auth endpoints

Auth endpoints are called directly on `{{authUrl}}`.

| Method | URL | Purpose |
|---|---|---|
| `POST` | `{{authUrl}}/api/v1/auth/register` | Register a customer |
| `POST` | `{{authUrl}}/api/v1/auth/login` | Get access and refresh tokens |
| `POST` | `{{authUrl}}/api/v1/auth/refresh` | Rotate a refresh token |
| `POST` | `{{authUrl}}/api/v1/auth/logout` | Revoke a refresh token; requires Bearer auth |
| `GET` | `{{authUrl}}/api/v1/auth/me` | Get the authenticated user; requires Bearer auth |
| `GET` | `{{authUrl}}/api/v1/auth/token/introspect` | Validate the access token; requires Bearer auth |

Login body:

```json
{
  "email": "demo.customer@example.test",
  "password": "your-local-customer-password"
}
```

Optionally, add this to the login request's **Scripts → Post-response** tab to save the tokens automatically:

```javascript
const result = pm.response.json();
pm.environment.set("accessToken", result.access_token);
pm.environment.set("refreshToken", result.refresh_token);
```

For an ownership test, register a second fictional customer with `POST {{authUrl}}/api/v1/auth/register`:

```json
{
  "email": "postman.second@example.test",
  "password": "another-local-password-123",
  "first_name": "Postman",
  "last_name": "Second"
}
```

Use a password of at least 12 characters. Store that registration's `access_token` in a separate environment variable, such as `secondAccessToken`.

## Booking endpoints

All Booking endpoints in this table require a valid Auth access token.

| Method | URL | Purpose |
|---|---|---|
| `POST` | `{{apiUrl}}/api/v1/bookings/quote` | Validate Catalog availability and create a quote |
| `POST` | `{{apiUrl}}/api/v1/bookings` | Create a booking from a quote; requires `Idempotency-Key` |
| `GET` | `{{apiUrl}}/api/v1/bookings/` | List the caller's bookings |
| `GET` | `{{apiUrl}}/api/v1/bookings/{{bookingId}}` | Get one owned booking |
| `PATCH` | `{{apiUrl}}/api/v1/bookings/{{bookingId}}` | Update allowed traveller/contact details |
| `POST` | `{{apiUrl}}/api/v1/bookings/{{bookingId}}/cancel` | Cancel and refund; requires `Idempotency-Key` |

List query parameters:

- `status`: `PENDING`, `CONFIRMED`, `CANCELLED`, `FAILED`, or `COMPLETED`
- `booking_type`: `FLIGHT`, `HOTEL`, `HOLIDAY`, or `COMBINED`
- `from_date`, `to_date`: travel-date filters
- `page`, `page_size`: pagination; `page_size` must be between 1 and 100

Health endpoints require no authentication:

| Method | URL |
|---|---|
| `GET` | `http://localhost:8005/health/live` |
| `GET` | `http://localhost:8005/health/ready` |

## Happy-path test: quote → book → view → update → cancel

### 1. Create a quote

Send `POST {{apiUrl}}/api/v1/bookings/quote`:

```json
{
  "booking_type": "FLIGHT",
  "items": [
    {
      "item_type": "FLIGHT",
      "source_item_id": "03e88b33-a78d-5150-b404-ed423aeb928b",
      "quantity": 1
    }
  ],
  "travellers": [
    {
      "first_name": "Jane",
      "last_name": "Doe",
      "traveller_type": "ADULT"
    }
  ],
  "start_date": "2027-06-01"
}
```

The sample flight ID and date are from the local Catalog seed. The item must still be available. For flights, `quantity` must match the number of travellers.

The response includes a `quote_id`. Save it in **Scripts → Post-response**:

```javascript
pm.environment.set("quoteId", pm.response.json().quote_id);
```

### 2. Create a booking

Send `POST {{apiUrl}}/api/v1/bookings`. Add this header:

```text
Idempotency-Key: postman-create-001
```

Body:

```json
{
  "quote_id": "{{quoteId}}",
  "payment": {
    "method": "MOCK_CARD",
    "mock_payment_token": "mock_success_token",
    "promotional_credit_amount": 0
  },
  "contact_email": "jane@example.test"
}
```

The traveller details come from the quote. The create request may omit `travellers`; if supplied, they must match the quote. The server calculates the amount. Payment is mock-only: never send real card numbers or CVVs.

Save the returned booking ID:

```javascript
pm.environment.set("bookingId", pm.response.json().id);
```

A successful create returns HTTP `201` and a confirmed booking. The response header `Idempotent-Replay` is `false` for the initial request.

### 3. List and retrieve bookings

List bookings:

```text
GET {{apiUrl}}/api/v1/bookings?page=1&page_size=20
```

Try filters:

```text
GET {{apiUrl}}/api/v1/bookings?status=CONFIRMED&booking_type=FLIGHT
```

Retrieve the created booking:

```text
GET {{apiUrl}}/api/v1/bookings/{{bookingId}}
```

### 4. Update allowed details

Send `PATCH {{apiUrl}}/api/v1/bookings/{{bookingId}}`:

```json
{
  "contact_email": "jane.updated@example.test"
}
```

Traveller details can also be updated, but traveller count and traveller types must remain the same as quoted. Dates, items, and prices cannot be changed with PATCH; request a new quote and create a new booking instead.

### 5. Cancel the booking

Send `POST {{apiUrl}}/api/v1/bookings/{{bookingId}}/cancel` with a **new** idempotency key:

```text
Idempotency-Key: postman-cancel-001
```

Body:

```json
{
  "reason": "Change of plans"
}
```

Cancellation must be before the deadline, which is midnight UTC on the booking's start date. The response reports the cancellation reference, refunded mock-card amount, restored promotional amount, and status.

## Recommended Postman tests

| Test | How to perform it | Expected result |
|---|---|---|
| Health | Call `/health/live` and `/health/ready` on port 8005 | HTTP `200` when healthy/ready |
| Missing token | Remove Bearer auth and call a Booking endpoint | HTTP `401` |
| Valid quote | Use a seeded available Catalog item and valid future date | HTTP `200` with `quote_id` and calculated total |
| Invalid quote composition | Use an item type that does not match `booking_type` | HTTP `422` |
| Invalid flight quantity | Set flight quantity different from traveller count | HTTP `422` |
| Past travel date | Submit a date earlier than today | Validation/availability error |
| Unknown booking | GET a random UUID | HTTP `404` |
| Create idempotency replay | Repeat the exact create body with the same key | Original booking returned; no duplicate; replay header is `true` |
| Create idempotency conflict | Reuse a create key but change the body | HTTP `409`, `IDEMPOTENCY_CONFLICT` |
| Cancellation replay | Repeat the exact cancellation body with the same key | Original cancellation result; no duplicate refund or inventory release |
| Ownership isolation | Login as a second customer and GET the first customer's booking | HTTP `403`, `ACCESS_DENIED` |
| Invalid update | Include dates, prices, or items in a PATCH body | HTTP `422` |
| Update after cancellation | PATCH the cancelled booking | HTTP `409`, invalid booking state |
| Payment success | Create from a fresh quote with `mock_success_token` | Confirmed booking |
| Payment decline/failure/timeout | Use fresh quotes and the corresponding deterministic mock tokens | Exercise the payment failure and cleanup paths; inspect the returned error code |

Use a new quote and a new idempotency key for each new create attempt. For replay tests, keep the same key **and** exact same request body. A quote expires after the configured TTL (15 minutes by default); to test expiry, wait until it expires or configure a shorter local TTL and restart Booking.

Promotional-credit scenarios require Payment's demo credits to be seeded. For a basic Booking flow, use the mock-card example above. Payment method must match the amount breakdown: `MOCK_CARD` for no credits, `PROMO_CREDIT` when credits cover the full amount, and `COMBINED` for a partial credit plus mock-card payment.

## Lifecycle and limitations

Allowed transitions include `PENDING → CONFIRMED`, `PENDING → FAILED/CANCELLED`, and `CONFIRMED → COMPLETED/CANCELLED`. Public Booking routes do not provide an endpoint to mark a booking `COMPLETED`, so that transition is not directly testable in Postman. Cancellation is only available for confirmed bookings and before the cancellation deadline. There is no public delete endpoint.

The Booking service calls Catalog and Payment synchronously. Their readiness and behavior can affect quote, create, and cancellation requests. For detailed service-specific endpoints, use each service's `/docs` page listed above.
