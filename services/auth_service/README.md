# Auth Service

Auth is the system of record for customer/admin identities, password hashes, access JWTs and refresh sessions. Other services validate access tokens and use Auth's introspection API to reject revoked sessions; they do not query Auth-owned tables. User profiles and preferences belong to User Service.

## Run and configure

From the repository root, create the root `.env` from `.env.example`, configure PostgreSQL and set a local JWT signing secret (`AUTH_JWT_SECRET_KEY`, at least 32 characters), then start the stack:

```bash
cp .env.example .env
docker compose up --build -d postgres redis auth-service api-gateway
docker compose exec auth-service python -m alembic -c services/auth_service/alembic.ini upgrade head
```

Compose publishes Auth on port 8001; the API Gateway is on port 8000. Auth OpenAPI is at `http://localhost:8001/docs`; gateway docs are at `http://localhost:8000/docs`. Auth readiness checks PostgreSQL. The local default when running without Compose is SQLite (`auth_service.db`).

| Setting | Purpose |
| --- | --- |
| `AUTH_DATABASE_URL` | Auth-owned database URL; Compose supplies PostgreSQL. |
| `AUTH_JWT_SECRET_KEY` | Required signing secret. Share the same local value with services that verify Auth tokens; never commit it. |
| `AUTH_JWT_ISSUER`, `AUTH_JWT_AUDIENCE` | Token issuer/audience claims; must match verifier settings. |
| `AUTH_ACCESS_TOKEN_MINUTES` | Access-token lifetime (default 15 minutes). |
| `AUTH_REFRESH_TOKEN_DAYS` | Refresh-session lifetime (default 7 days). |

## API and security

The gateway exposes these routes under `/api/v1/auth`:

- `POST /register` — create a customer account and issue access/refresh tokens.
- `POST /login` — authenticate and issue a token pair.
- `POST /refresh` — rotate a refresh token and return a new token pair.
- `POST /logout` — revoke the session represented by the supplied refresh token; works after the short-lived access token has expired.
- `GET /me` — return the authenticated user's safe profile.
- `GET /token/introspect` — internal token/session validation for other services.

Access tokens are short lived and carry their refresh-session identity. Refresh tokens are stored as hashes, rotated on refresh and revocable; an access token tied to a revoked session is rejected by introspection. The frontend persists tokens for the browser tab and enforces logout after 15 minutes without user input, revoking the refresh token even if the access token has expired. Never log raw tokens, passwords or password hashes. A client should clear local auth state if refresh fails.

## Local demo users

Optional seed users are `demo.customer@example.test` and `demo.admin@example.test`. Choose both passwords locally; each must be at least 12 characters. From the repository root, after the Auth migration:

```bash
export AUTH_DEMO_CUSTOMER_PASSWORD='<local-only-password>'
export AUTH_DEMO_ADMIN_PASSWORD='<local-only-password>'
python -m services.auth_service.scripts.seed_demo_users
```

The idempotent seed updates the seeded accounts' password hashes to the values supplied each time it runs. Never seed demo accounts in a public environment and never commit the passwords.

## Tests

```bash
make auth-test
ruff check services/auth_service
```

Auth tables and migrations are owned by this service. The User, Payment and Booking migrations reference the Auth user key for referential integrity, but service APIs remain responsible for cross-service behavior.
