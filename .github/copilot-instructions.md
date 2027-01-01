# Copilot Instructions

## Project Overview

This repository specifies a fictional travel-booking demo for learning
full-stack development, microservices, Docker, testing, and cloud deployment.
Use generated and seeded data only. Do not connect to real travel or payment
providers or process real transactions.

The planned product includes flight, hotel, holiday-package, and combined
flight-and-hotel searches; registration and login; saved searches; bookings;
booking updates and cancellation; mock card payments; and promotional credits.

## Technology Stack

### Frontend

- Angular, using the latest stable version when implementation begins.
- TypeScript with strict mode and standalone components.
- Angular Router, Reactive Forms, Signals where useful, and HttpClient.
- Route guards and HTTP interceptors.
- Angular Material or another actively maintained accessible UI library.

### Backend

- Python 3.14.8 and FastAPI.
- Pydantic v2 or the latest stable equivalent, SQLAlchemy 2.x, and Alembic.
- PostgreSQL and Redis.
- JWT-based authentication.
- pytest, pytest-asyncio, Ruff, Black, and MyPy or equivalent tooling.

### Infrastructure

- Docker and Docker Compose for local development.
- GitHub Actions for continuous integration.
- Azure Container Apps or AKS, or AWS ECS Fargate or EKS, as deployment
  options. No cloud platform has been selected.

## Service Boundaries

The planned services are `api-gateway`, `auth-service`, `catalog-service`,
`search-service`, `booking-service`, `payment-service`, and `user-service`.
Each service owns its data and should have its own application package,
configuration, tests, Dockerfile, and API documentation. Services must not
query another service's private tables directly.

Local services may share one PostgreSQL instance using separate schemas or
databases. Preserve clear ownership so services remain independently
deployable. See `docs/architecture.md` for responsibilities and data owners.

## Engineering Principles

- Work on one milestone at a time; do not build the whole application in one
  task.
- Inspect the repository and read relevant files under `docs/` before coding.
- Read `docs/product-requirements.md`, `docs/architecture.md`,
  `docs/data-model.md`, `docs/api-contracts.md`, and
  `docs/booking-workflow.md` before implementing application behavior.
- Explain the intended change and affected files before modifying them.
- Follow the architecture and API contracts unless an approved change is
  documented.
- Keep business logic out of controllers where practical; use dependency
  injection, Python type hints, and strict TypeScript.
- Prefer small, testable functions and focused, reviewable changes.
- Add tests for meaningful behavior and update documentation when behavior
  changes.
- Do not silently change architecture decisions or implement future milestones.

## Security Rules

- Never hard-code secrets or commit environment files containing secrets.
- Hash passwords; never store plaintext passwords.
- Never log passwords, access or refresh tokens, payment tokens, CVVs, or
  unnecessary personal data.
- Never accept or persist real card numbers or CVVs. Use mock payment tokens.
- Use fictional `.test` email addresses and fictional seed data only.
- Validate inputs, prevent mass assignment, and authorize protected routes.
- Use short-lived access tokens; rotate and revoke refresh tokens.
- Require idempotency for booking and payment operations.
- Use UTC timestamps and ISO 8601 representations.
- Return safe errors without internal exceptions or unnecessary personal data.

## Payment Rules

Payment behavior is mock-only. Supported deterministic tokens are
`mock_success_token`, `mock_declined_token`, `mock_failed_token`, and
`mock_timeout_token`. Never integrate a real payment provider unless the
product scope is explicitly changed.

All payment screens must display: **DEMO ONLY — no real payment will be
processed.**

## API and Testing Conventions

- Use `/api/v1`, RESTful resource naming, JSON, pagination, and consistent
  validation and error formats.
- Include correlation IDs in requests and errors.
- Document each FastAPI service with OpenAPI.
- Test backend behavior, authorization, database integration, booking state
  transitions, payment outcomes, promotional credits, and idempotency.
- Test frontend components, services, forms, route guards, interceptors,
  search, and booking flows.
- Use deterministic fixtures; tests must not depend on external travel or
  payment APIs.

## Docker Rules

- Use multi-stage builds where appropriate, small base images, and non-root
  users.
- Pin dependency versions and include health checks.
- Never include secrets in images.
- Keep development and production configuration separate.
- The planned full local stack should start with `docker compose up --build`.

## Task Procedure

1. Read relevant documentation and inspect the current repository state.
2. Summarize the intended change and list files to create or modify.
3. Implement only the requested scope and add or update tests.
4. Update related documentation and provide validation commands.
5. Report known limitations; never implement a future milestone without
   approval.
