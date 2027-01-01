# Catalog Service

Catalog owns the fictional travel inventory and promotions: airports, airlines, dated flights, hotels, room inventory, and holiday packages. It provides public read/search endpoints and a safe booking-item validation endpoint. Booking is the only service allowed to mutate Catalog reservations; Catalog reservation state and inventory remain Catalog-owned.

## Run, migrate and seed

From the repository root, configure `.env`, start the backend stack, then apply the Catalog migration and load deterministic demo records:

```bash
cp .env.example .env
docker compose up --build -d postgres redis catalog-service api-gateway
docker compose exec catalog-service python -m alembic -c alembic.ini upgrade head
docker compose exec catalog-service python -m app.db.seed
```

Catalog is published on port 8002 (`CATALOG_SERVICE_PORT`); its OpenAPI is at `http://localhost:8002/docs`. Liveness/readiness are `/health/live` and `/health/ready`. Local direct-run defaults to SQLite (`catalog_service.db`); Compose uses PostgreSQL. Catalog uses its own Alembic version table and may share the local PostgreSQL instance without sharing table ownership.

For host development, activate the root virtual environment and use `make catalog-migrate`, `make catalog-seed`, and `make catalog-test`. The seed is idempotent and uses stable UUIDs. A successful CLI seed invalidates only `groq:*` Redis entries, so optional AI inspiration can be regenerated without flushing other cache data.

## Public API

Catalog collection endpoints return `{items, page, page_size, total, pages}` with page numbers starting at 1 and `page_size` bounded to 100. All public routes are under `/api/v1`; common errors include a correlation ID and do not expose database exceptions.

- `GET /airports`, `GET /airports/{code}` — airport list/search and lookup.
- `GET /flights/search` — dated flight inventory with route, cabin, airline, stop, price and sort filters.
- `GET /hotels/search` — hotels with rooms satisfying guest/room counts, price, amenity, star/rating and refundability filters.
- `GET /holidays/search`, `/holidays/featured`, `/holidays/popular` — packages and collections, including flexible-date/season matching.
- `GET /promotions` — active, in-window promotion codes.
- `GET /booking-items/{item_type}/{item_id}` — fresh safe item price/availability data for a quote (`FLIGHT`, `HOTEL`, or `PACKAGE`). Hotel quote queries require `start_date` and `end_date`; packages require `start_date`.

Search results provide the Catalog selection ID Booking needs: flight UUID for a flight, the matching bookable room UUID for a hotel result, and package UUID for a holiday. The room—not the parent hotel—is the bookable hotel item. Booking quotes still revalidate the ID, dates, quantity, guests and current inventory; clients must not use displayed search prices as a quote.

Example:

```bash
curl 'http://localhost:8002/api/v1/flights/search?origin=LHR&destination=JFK&departure_date=2027-06-01&cabin_class=ECONOMY&sort=price'
curl 'http://localhost:8002/api/v1/hotels/search?destination=London&check_in=2027-06-01&check_out=2027-06-04&guests=2&amenity=wifi&refundable=true'
curl 'http://localhost:8002/api/v1/holidays/search?destination=Paris&start_date=2027-06-01&min_rating=4.0'
curl 'http://localhost:8002/api/v1/flights/search?origin=LHR&destination=KYO&departure_date=2027-06-01&cabin_class=ECONOMY'
curl 'http://localhost:8002/api/v1/hotels/search?destination=Kyoto&check_in=2027-06-01&check_out=2027-06-04&guests=2'
curl 'http://localhost:8002/api/v1/holidays/search?destination=Kyoto&start_date=2027-06-01'
curl 'http://localhost:8002/api/v1/holidays/featured?page_size=3'
curl 'http://localhost:8002/api/v1/promotions?page_size=10'
```

Repeated `amenity` query parameters require multiple amenities. The API Gateway exposes these Catalog reads at port 8000; use the Catalog port for direct service development.

## Booking-owned inventory reservations

The private `POST /booking-reservations`, `/booking-reservations/{booking_id}/confirm`, and `/booking-reservations/{booking_id}/release` operations atomically hold, confirm, or restore flight seats and hotel rooms. They require `X-Booking-Service-Token` plus an idempotency key. Set the same unpredictable local value as `CATALOG_BOOKING_SERVICE_TOKEN` and `BOOKING_CATALOG_SERVICE_TOKEN` through Compose. Never send this credential to the browser or expose reservation routes through the Gateway.

Catalog also tracks reservation allocations so retries, confirmation, and release can be made idempotent. Holiday packages currently have an advertised date window but no mutable stock counter.

## Seed contents and limitations

The idempotent seed creates 12 airports, 5 airlines, 90 flights across 10 routes, 17 hotels/32 rooms, 22 holiday packages, and 10 promotion codes. In addition to the original inventory, it includes Kyoto and Lisbon test routes, hotels/rooms, and holiday packages. These are deterministic fictional Catalog records with stable IDs, so they can be selected, quoted, reserved, and booked through the normal demo flow. They are not dynamic Groq responses or real travel offers. Featured/popular collections are ordered for the landing page.

- Flight `return_date` extends the date search window; Catalog does not pair round trips.
- Hotel room counts are static and are not held by individual stay dates; a successful booking reservation decrements available room counts in the demo flow.
- Package availability is an advertised window, not a live departure or stock allocation.
- Promotions are listed/validated by Payment behavior but Catalog does not consume a provider-side usage count.
- No travel provider or live inventory feed is connected.

## Tests

```bash
make catalog-test
ruff check services/catalog_service
```
