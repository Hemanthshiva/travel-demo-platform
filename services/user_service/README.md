# User Service

User owns customer profile preferences and saved searches. It verifies Auth JWT claims locally and calls Auth's token-introspection API to reject revoked sessions; it never queries Auth-owned tables. Profile and saved-search access is scoped to the authenticated token subject. Cross-user access returns `403 ACCESS_DENIED`.

## Run and migrate

Configure the root `.env` with the same `AUTH_JWT_SECRET_KEY`, issuer and audience values used by Auth. User's foreign key references Auth's `users.id`, so migrate Auth before User:

```bash
cp .env.example .env
docker compose up --build -d postgres redis auth-service search-service user-service api-gateway
docker compose exec auth-service python -m alembic -c services/auth_service/alembic.ini upgrade head
docker compose exec user-service python -m alembic -c alembic.ini upgrade head
```

User is available on port 8004 (`USER_SERVICE_PORT`) and through the Gateway at `/api/v1/user/*`; OpenAPI is at `http://localhost:8004/docs`. Readiness checks PostgreSQL and Search. Without Compose it defaults to a local SQLite database.

| Setting | Purpose |
| --- | --- |
| `USER_DATABASE_URL` | User-owned database URL; Compose supplies PostgreSQL. |
| `USER_AUTH_BASE_URL` | Auth token-introspection upstream. |
| `USER_SEARCH_BASE_URL` | Search upstream used to run saved criteria. |
| `AUTH_JWT_SECRET_KEY`, `AUTH_JWT_ISSUER`, `AUTH_JWT_AUDIENCE` | Must match Auth token signing/claims. |

For host-based development use `make user-migrate`, `make user-seed`, and `make user-test`. The seed authenticates via Auth's API and adds stable sample criteria; set the local Auth demo customer's password first.

## API

All routes are under `/api/v1/user` and require a valid, non-revoked Auth access token.

- `GET /profile` — read or create the caller's default profile (`GBP`, `en-GB`, notifications off).
- `PATCH /profile` — update only supplied preferences.
- `POST /saved-searches` — create a validated, named search.
- `GET /saved-searches` — list/search-type-filter the caller's saved searches with pagination.
- `GET /saved-searches/{id}` — retrieve an owned search.
- `PATCH /saved-searches/{id}` — rename or replace validated criteria.
- `POST /saved-searches/{id}/run` — rerun through Search and return current typed search results.
- `DELETE /saved-searches/{id}` — delete an owned search.

Supported search types include flight, hotel, holiday and combined. Criteria are normalized and validated against the Search contracts (route/date bounds, lodging dates, price/rating limits, holiday flexibility/season tags). A saved search contains criteria, not a snapshot of prior results. Reruns preserve Search provenance and optional holiday recommendations. Search unavailability is returned as a dependency error.

```bash
curl -H "Authorization: Bearer $ACCESS_TOKEN" \
  http://localhost:8000/api/v1/user/profile

curl -X POST -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"display_name":"Paris summer","search_type":"HOLIDAY","search_parameters":{"destination":"Paris","start_date":"2027-07-01","travellers":2}}' \
  http://localhost:8000/api/v1/user/saved-searches
```

## Data ownership and tests

User owns `user_profile` and `saved_search`, with its own Alembic version table. It references the Auth user key only for referential integrity. It does not own booking details or access another user's records.

```bash
make user-test
ruff check services/user_service
```
