# Product Requirements

## Purpose

Build a fictional travel-booking platform for learning full-stack development,
microservices, Docker, automated testing, and cloud deployment. Use generated
and seeded data only. The application must not use real travel providers or
real payment processing.

## User Roles

### Customer

Customers can:

- Register, log in, log out, and view their profile.
- Search for flights, hotels, holiday packages, and flight-and-hotel
  combinations.
- Filter, sort, paginate, and save search results.
- Rerun, edit, rename, and delete saved searches.
- Create, view, update where allowed, and cancel bookings.
- Pay using mock card payments, promotional credits, or both.
- View booking history and status.

### Administrator

Administrators can perform customer actions. Future administrative
capabilities may include catalog and promotion management, system metrics,
and viewing bookings. These capabilities are out of scope for the first
release unless added to the implementation plan.

## Landing Page

The responsive landing page must provide:

- Navigation for **Flights**, **Hotels**, **Flights and hotels**, and
  **Holidays**.
- Search entry points, featured holiday packages, popular destinations, and
  promotional offers.
- Login and registration links for unauthenticated users and a dashboard link
  for authenticated users.
- Usable layouts for desktop, tablet, and mobile.

## Search

### Flights

Required criteria: origin, destination, departure date, optional return date,
traveller count, and cabin class.

Filters: price range, airline, departure and arrival times, stops, duration,
and cabin class.

Sort options: price, duration, departure time, and arrival time.

### Hotels

Required criteria: destination, check-in and check-out dates, rooms, and
guests.

Filters: price, star rating, guest rating, location, amenities, room type, and
refundable availability.

Sort options: price, guest rating, star rating, and distance from the
destination centre.

### Holiday Packages

Required criteria: destination or region, start date, duration or end date,
and traveller count.

Filters: price, duration, package type, rating, included activities, and
destination. Sort by price or rating.

### Combined Flight and Hotel

Required criteria: origin, destination, departure and return dates, travellers,
and rooms. Return compatible flight-and-hotel combinations using fictional
catalog data.

### Autocomplete

Provide destination and airport suggestions for search-form inputs using
fictional Catalog data.

## Search Results

Results must provide pagination, filtering, sorting, a criteria summary, and a
clear-filters action. Show loading, empty, and error states. Authenticated
users can save a search. Result cards must show key details, price, and a
booking action without unnecessarily exposing internal database identifiers.
Holiday search returns Catalog results first and, below a configurable result
threshold, may append clearly labeled AI-generated demo packages. Broad holiday
searches without a destination may also append these packages alongside
paginated Catalog results. AI holiday packages include complete fictional
booking data and may be booked only as demo/test data using a frozen snapshot;
they are never presented as live supplier offers or inventory. Generated AI
flights and hotel stays are also bookable only as fictional demo data from
validated snapshots.

## Authentication

- Support customer registration, login, logout, and a current-user profile.
- Issue short-lived access tokens and longer-lived refresh tokens.
- Rotate and revoke refresh tokens; store refresh-token hashes rather than raw
  tokens.
- Protect frontend routes and backend endpoints; enforce `CUSTOMER` and
  `ADMIN` roles where applicable.
- On an expired access token, the client may refresh once and retry once. On
  refresh failure, clear authentication state and redirect to login.

## Saved Searches

Authenticated users can save a search with its type, validated parameters,
and display name. They can list, rerun, rename, edit, and delete their own
saved searches. Users must not access another user's saved searches.

## Bookings

Supported booking types: flight, hotel, holiday package, and flight-plus-hotel.
A booking includes a unique user-facing reference, customer, type, status,
dates, travellers, selected-item snapshots, price and payment summaries,
cancellation deadline, and creation/update timestamps.

Supported statuses are `PENDING`, `CONFIRMED`, `CANCELLED`, `FAILED`, and
`COMPLETED`. Only valid lifecycle transitions are allowed.

## Booking Updates and Cancellation

Where product rules permit, updates may change traveller details, travel
dates, room options, or booking preferences. Revalidate availability, pricing,
and cancellation rules; apply any payment or refund adjustment. Reject
updates to cancelled or completed bookings unless explicitly supported.

Cancellation must check ownership, status, and deadline; calculate the refund;
restore eligible promotional credits; record a mock card refund where
applicable; and return the cancellation result. Invalid attempts must return
a clear error.

## Mock Payments and Promotional Credits

Payment methods are mock card, promotional credits, or a combination.
Supported deterministic mock outcomes are success, declined, failed, and
timeout. Generate fake transaction references and enforce idempotency.

Promotional credits have a balance, currency, expiration, and active/expired
status. Deduct credits during successful payment and restore them for eligible
cancellations. Prevent double spending. Never store real card details or log
payment tokens.

Payment screens must clearly state: **DEMO ONLY — no real payment will be
processed.**

## Seed Data

Provide fictional, deterministic, idempotent seed data for users, airports,
airlines, flights, hotels, rooms, holiday packages, promotions, promotional
credits, and example bookings. The initial target is at least 10 airports, 5
airlines, 30 flights, 15 hotels, 30 rooms, and 20 holiday packages.

## Non-functional Requirements

- **Performance:** paginate results, avoid unnecessary reads and N+1 queries,
  index common search fields, and use Redis caching where useful.
- **Security:** hash passwords, validate inputs, enforce authorization, use
  environment-based secrets, and never process real card details.
- **Accessibility:** use semantic HTML, labeled controls, keyboard navigation,
  visible focus indicators, sufficient contrast, and useful error messages.
- **Reliability:** provide health and readiness endpoints, handle downstream
  failures, include correlation IDs, and use idempotency for booking/payment
  commands.

## Out of Scope

The first release excludes real airline or hotel integrations, real payment
providers, real email or SMS delivery, loyalty integration, multi-currency
settlement, fraud detection, production identity verification, and live
inventory synchronization.
