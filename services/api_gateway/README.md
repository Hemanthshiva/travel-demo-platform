# API Gateway

The FastAPI Gateway is the single HTTP entry point for the Angular SPA and backend API clients. It proxies requests to the owning service, applies CORS, normalizes/propagates `X-Correlation-ID`, maps upstream connection failures to a safe dependency error, and serves one merged Swagger UI. It contains no business data or business workflow logic.

## Run locally

From the repository root, configure `.env` and start the dependencies and services:

```bash
cp .env.example .env
docker compose up --build -d
```

The Gateway is available at `http://localhost:8000`, with consolidated OpenAPI documentation at `/docs`, `/openapi.json`, and service-specific source schemas under `/openapi/{service}.json`. Liveness and readiness are `/health/live` and `/health/ready`. Readiness reports the Gateway process; downstream health is exposed by each service's own endpoint.

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `AUTH_SERVICE_URL` | `http://auth-service:8000` | Auth upstream. |
| `CATALOG_SERVICE_URL` | `http://catalog-service:8000` | Catalog upstream. |
| `SEARCH_SERVICE_URL` | `http://search-service:8000` | Search upstream. |
| `USER_SERVICE_URL` | `http://user-service:8000` | User upstream. |
| `BOOKING_SERVICE_URL` | `http://booking-service:8000` | Booking upstream. |
| `PAYMENT_SERVICE_URL` | `http://payment-service:8000` | Payment upstream. |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:4200` | Comma-separated browser-origin allowlist. |

Compose publishes Gateway port 8000; individual upstreams use ports 8001–8006 on the host. Inside Compose, all upstream URLs use service names and port 8000.

## Routes and forwarding

| Gateway path | Owner |
| --- | --- |
| `/api/v1/auth/*` | Auth |
| Catalog reads under `/api/v1/airports`, `/flights`, `/hotels`, `/holidays`, `/promotions`, and `/booking-items` | Catalog |
| `/api/v1/search/*` | Search |
| `/api/v1/user/*` | User |
| `/api/v1/bookings/*` | Booking |
| `/api/v1/payments/*` | Payment (exposed for the demo; normally called by Booking) |

The Gateway forwards Bearer authorization, query strings and request bodies where needed, as well as correlation IDs. It preserves `Idempotency-Key` and `Idempotent-Replay` for Booking/Payment operations. The Catalog inventory reservation/confirm/release endpoints are deliberately not proxied and are omitted from consolidated OpenAPI; only Booking may call those mutations using the shared Catalog–Booking service token.

The gateway creates a UUID correlation ID when none is supplied (or when an invalid one is supplied) and returns it in `X-Correlation-ID`. CORS allows the development methods and headers needed by the SPA. Keep the production allowlist narrow; do not use CORS as an authorization control.

## OpenAPI and development

The merged Swagger UI fetches schemas from Auth, Catalog, Search, User, Booking and Payment, namespaces component/operation names, adapts server paths for gateway use, and filters private Catalog reservation operations. If `/docs` shows a dependency error, check service health and container logs first.

Gateway code is in `app/main.py`; configuration is injected through Compose environment values. Run its tests from the repository root with:

```bash
python -m pytest services/api_gateway
ruff check services/api_gateway
```

The Gateway should remain a thin router. Add business rules and persistence to the service that owns that domain, then proxy the new public route here only if clients need it.
