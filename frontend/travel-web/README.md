# Angular travel booking UI

A standalone Angular SPA for the fictional Travel App. It uses strict TypeScript, standalone components, lazy-loaded routes, signals, reactive forms, Angular Material, and the API Gateway. It contains customer-facing search, account, booking, and demo checkout flows.

## Requirements and commands

Use Node.js supported by the installed Angular CLI (Node 24 LTS is suitable). From `frontend/travel-web`:

```bash
npm ci
npm start
npm test
npm run build
```

The development server runs at `http://localhost:4200`. Start the backend Compose stack separately; by default the UI calls `http://localhost:8000/api/v1`. Configure gateway `CORS_ALLOWED_ORIGINS` in the repository-root `.env` if using a different browser origin.

`npm test` runs the Angular/Vitest suite once. `npm run build` creates a production build. The production environment in `src/environments/environment.prod.ts` uses the same-origin `/api/v1`; production hosting must route that path to an API Gateway. No production deployment is configured here.

## Application routes

| Path | Purpose | Access |
| --- | --- | --- |
| `/` | Catalog-backed featured packages, destinations and promotions | Public |
| `/search/flights` | Flight search and result cards | Public |
| `/search/hotels` | Hotel/room search | Public |
| `/search/holidays` | Holiday packages and optional separate AI inspiration | Public |
| `/search/combined` | Compatible flight + hotel bundles | Public |
| `/login`, `/register` | Customer authentication | Guest-only |
| `/dashboard`, `/profile`, `/saved-searches` | Customer workspace | Authenticated |
| `/checkout` | Quote and mock booking checkout | Authenticated |
| `/bookings`, `/bookings/:id` | Booking list and detail/actions | Authenticated |

Route definitions are in `src/app/app.routes.ts`. UI code is organized under `core` (auth, API clients, guards and models), `features` (route-level views), and `shared` (reusable components and pipes).

## Search and booking behavior

The UI sends requests through `SearchApiService` and `CatalogApiService` to the gateway. Flight searches default to 10 results per page, offer 5- and 10-result page sizes, and clamp URL page sizes above 10. Hotel and holiday pages use their own page-size defaults. Search results and filters are driven by the backend contracts; the frontend does not invent missing inventory fields.

Catalog-backed flight, hotel, and holiday results include a `source_item_id`. For hotel results this ID identifies the matching room, not the parent hotel. Selecting a result keeps the customer on the results page and shows a selection summary; **Continue to booking** then opens the authenticated checkout flow. Booking obtains a fresh Catalog-backed quote before a booking is created. Compatible combined bundles can be selected only when both IDs are present and both components use the same currency. Availability and the final price are revalidated by the backend.

AI-generated flights, hotel stays, and holiday packages are marked as examples and carry an `ai_<uuid>` ID plus a complete snapshot. Booking validates the snapshot and creates a quote without claiming live Catalog inventory. These fictional demo results use the regular mock payment, confirmation, and cancellation flow. The AI fallback is controlled by backend configuration and is not required for the app to run.

## Configuration

The development API origin is `src/environments/environment.ts`; production uses `src/environments/environment.prod.ts`. `environment.template.ts` is a reference for local customization. These values are public browser configuration—never put API keys, passwords, JWT signing secrets or service credentials in frontend files.

No frontend API key is needed. The backend's gateway must allow the browser's origin. See the root README and [Local Development](../../docs/local-development.md) for Compose, migrations and seed accounts.

## Authentication and demo checkout

The UI restores the access/refresh token pair from tab-scoped `sessionStorage`, so reloading the page keeps the user signed in in that tab. Expiring access tokens are rotated through Auth and the new token pair is persisted. User input activity resets a 15-minute idle timer; after 15 minutes without activity the UI clears the session and revokes its refresh token. Closing the tab ends the browser session. Tokens in `sessionStorage` remain readable to JavaScript, so production deployments should prefer a hardened HttpOnly-cookie session design.

Checkout provides a card-entry layout for demo details and can autofill the signed-in user's saved fictional Visa, Mastercard, and American Express profiles. If the account has no profiles yet, checkout provisions six safe demo card profiles for that authenticated user. Card number and CVC are validated only in browser memory against the selected user's saved profile; they are not sent to the API or persisted. Use only the fictional saved-card entries—never enter real card details. Payment uses the backend's mock contract and may apply eligible promotional credit. The Payment seed also provisions profiles for the configured demo customer. The UI must display **DEMO ONLY — no real payment will be processed**. A successful demo checkout creates a Booking record and reserves supported inventory in the local fictional Catalog; it is not an external travel reservation or financial payment.

For a local account, either register a fictional address ending in `.test`, or seed Auth with a locally chosen `AUTH_DEMO_CUSTOMER_PASSWORD` and sign in as `demo.customer@example.test`. No password is published in this repository.

## Tests and maintenance

Component tests live beside their Angular components as `*.spec.ts`. Add/update tests for result rendering, disabled AI selections, Catalog IDs, checkout draft composition, and any changed API behavior. Run `npm test` and `npm run build` after frontend changes. The repository's current GitHub Actions workflow covers backend/Compose validation; run these frontend commands locally when editing this app.

## Known limitations

- Travel inventory is seeded/static demo data; search does not call real providers.
- Hotel availability is not held by stay dates. Package availability is an advertised date window and has no stock counter.
- Combined results are not paginated by Search and unlike currencies are not converted; the UI does not offer quote checkout for mixed-currency pairs.
- Authentication state is memory-only. Hosting, reverse proxy setup and production session configuration are outside this demo.
