# API Testing Control Plane

A standalone, local-first FastAPI application for running predefined,
read-only HTTP checks against the travel app's API Gateway. The control API
uses HTTPX for outbound requests and only accepts named environment profiles
and allowlisted suites. It does not accept arbitrary URLs, paths, request
bodies, commands, or upstream bearer tokens.

## Requirements

- Python 3.14.8
- A running API Gateway for local checks (`docker compose up --build`)

## Install and configure

From this directory:

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Replace `API_TESTING_RUNNER_API_TOKEN` in `.env` with a unique, random secret.
Do not commit `.env` or use real customer credentials. For dev/staging, set
operator-controlled base URLs and optional test-user bearer tokens:

- `API_TESTING_DEV_BASE_URL` and `API_TESTING_DEV_BEARER_TOKEN`
- `API_TESTING_STAGING_BASE_URL` and `API_TESTING_STAGING_BEARER_TOKEN`

The runner API never returns these values. Authenticated suite credentials are
only sent to the configured target selected by its profile name.

## Run locally

Bind to loopback; do not expose the runner API on a public interface:

```sh
uvicorn api_testing.main:app --host 127.0.0.1 --port 8010
```

Open `http://127.0.0.1:8010/docs` for the control API's interactive docs.
Every route that lists environments or starts/polls runs requires the
`X-API-Testing-Token` header. `/health/live` is unauthenticated.

List configured profiles:

```sh
curl http://127.0.0.1:8010/api/v1/environments \
  -H "X-API-Testing-Token: $API_TESTING_RUNNER_API_TOKEN"
```

Start a run and poll for results:

```sh
RUN_ID=$(
  curl -sS http://127.0.0.1:8010/api/v1/runs \
    -H "X-API-Testing-Token: $API_TESTING_RUNNER_API_TOKEN" \
    -H "Content-Type: application/json" \
    -d '{"environment":"local","suites":["health","contract","catalog"]}' \
  | python -c 'import json,sys; print(json.load(sys.stdin)["run_id"])'
)

curl "http://127.0.0.1:8010/api/v1/runs/$RUN_ID" \
  -H "X-API-Testing-Token: $API_TESTING_RUNNER_API_TOKEN"
```

Available suites:

- `health`: gateway liveness and readiness.
- `contract`: fetch and validate the consolidated OpenAPI document.
- `catalog`: read one page of public airport data.
- `catalog-detail`: read a sample airport, booking item, featured/popular
  holidays, and promotions.
- `authenticated`: read the current user's bookings and profile; requires a
  test-user bearer token configured for the selected profile.
- `bookings`: read the current user's bookings; requires a configured
  test-user bearer token.
- `payments`: read the current user's saved demo cards, credits, and
  transactions; requires a configured test-user bearer token.
- `search`: read sample flight, hotel, holiday, combined-search, and suggestion
  results.
- `user`: read the current user's profile and saved searches; requires a
  configured test-user bearer token.

All suites use `GET` only, follow no redirects, use bounded timeouts, and record
status summaries rather than response bodies. Protected suites require an
operator-configured test-user bearer token. Runs are bounded by
`API_TESTING_MAX_CONCURRENT_RUNS`, and the in-process run history is bounded by
`API_TESTING_MAX_STORED_RUNS`. A process restart clears run history; for
multi-process or durable execution, replace the in-memory run manager with a
shared database and worker queue.

## Quality checks

```sh
ruff check .
ruff format --check .
mypy api_testing tests
python -m pytest -q
```
