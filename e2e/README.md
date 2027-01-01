# Browser and integration tests

The Playwright suite runs against the locally running Docker Compose stack and
the Angular development server. It covers the main search navigation, signed-out
route protection, mobile layout, service health endpoints, and a complete
fictional hotel booking using mock payment.

```sh
docker compose up --build --detach --wait
# Apply service migrations and seed the Catalog as described in the root README.
cd frontend/travel-web && npm ci
cd ../../e2e
npm ci
npx playwright install chromium
npm test
```

The suite creates unique fictional `.test` accounts and does not call real travel
or payment providers. On failure it retains screenshots, traces, and video in
`test-results/artifacts/`; the Playwright HTML report is written to
`playwright-report/`.
