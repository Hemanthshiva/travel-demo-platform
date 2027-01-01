# Search Service

Search is the read-only orchestration API for flights, hotels, holidays, combined flight–hotel candidates and airport/destination suggestions. It calls Catalog over HTTP; it has no PostgreSQL tables and must not read Catalog's database directly. Flight and hotel pages use Redis caching. Optional Groq-backed inspiration is disabled by default and cached separately from Catalog inventory.

## Run locally

From the repository root:

```bash
cp .env.example .env
docker compose up --build -d postgres redis catalog-service search-service api-gateway
docker compose exec catalog-service python -m alembic -c alembic.ini upgrade head
docker compose exec catalog-service python -m app.db.seed
```

Search is published on port 8003; the Gateway proxies `/api/v1/search/*` at port 8000. Direct OpenAPI is `http://localhost:8003/docs`; readiness checks Redis and Catalog. Search requires no migration. The Catalog seed is required to see deterministic inventory results.

## Search routes and results

All routes are under `/api/v1/search`. Collection pages use `{items, page, page_size, total, pages}`; backend query schemas accept page sizes up to 100. The Angular UI caps flight pages at 10 (choosing 5 or 10) and uses separate limits for hotel/holiday pages.

- `GET /flights` — route/date, traveller and cabin criteria; optional price, airline, stops and sort (`price`, `departure`, `duration`). `return_date` only extends the search date window; Search does not pair outbound/return legs.
- `GET /hotels` — destination/stay, room/guest criteria; price, ratings, amenities, refundable and sort (`price`, `rating`, `distance`). Distance is a demo ordering based on matching hotel coordinates, not a routed distance to a geocoded city centre.
- `GET /holidays` — destination/date/duration, traveller, price/rating, package type, flexible/season and sort criteria. Response adds `source` (`catalog`, `groq`, `mixed`) and optional `recommendations` for broad searches.
- `GET /combined` — outbound flights, destination-city hotel candidates and compatible bundles. Not paginated or cached; returns up to 100 flight and 100 hotel candidates per search.
- `GET /suggestions?q=...` — airport code/name and destination suggestions.

Catalog-backed items include `source_item_id` so the frontend can create an actual Catalog selection. A flight uses its flight UUID; a hotel uses the ID for the matching lowest-priced bookable room; a holiday uses its package UUID. Generated flights, hotels, and holiday packages instead receive an `ai_<uuid>` selection ID and a complete fictional snapshot; Booking validates the snapshot and uses it for a demo quote without contacting Catalog. All paths use server-side quote creation rather than trusting a result-card price.

The Catalog seed includes deterministic bookable test inventory for Kyoto and Lisbon (flights, rooms, and packages). These fictional records provide complete demo booking scenarios with stable Catalog selection IDs. Optional Groq-generated flights, hotel stays, and holiday packages are also fictional bookable demo data, but stay separate from Catalog inventory.

The frontend allows combined checkout only when both component IDs are present and their currencies match. Search keeps bundle component prices/currencies separate and never invents a converted total.

Example requests:

```bash
curl 'http://localhost:8000/api/v1/search/flights?origin=LHR&destination=CDG&departure_date=2027-06-01&sort=price&page_size=10'
curl 'http://localhost:8000/api/v1/search/hotels?destination=Paris&check_in=2027-06-01&check_out=2027-06-04&rooms=1&guests=2&amenities=wifi&sort=rating'
curl 'http://localhost:8000/api/v1/search/holidays?destination=Paris&start_date=2027-06-01&travellers=2&rating_min=4.0&flexible=true&season_tag=summer'
curl 'http://localhost:8000/api/v1/search/combined?origin=LHR&destination=JFK&departure_date=2027-06-01&return_date=2027-06-05&travellers=2&rooms=1'
curl 'http://localhost:8000/api/v1/search/suggestions?q=Par&limit=10'
```

## Catalog-first and optional Groq behavior

Flight/hotel results come from Catalog, with bounded AI demo results when eligible first pages have no matches; hotel pages can also be filled to the configured minimum when Catalog returns only a short list. Filters that require inventory facts (for example airline, ratings, refundable status, amenities or distance) do not receive fabricated substitutes. Combined search uses the same AI fallback as standalone search and creates bundles only when the flight and hotel currencies match. Holiday searches use Catalog on every request and can fill results below the configured minimum or append generated packages to broad searches. All AI results include booking-required fields, future itinerary/stay dates, an `ai_<uuid>` ID and a demo snapshot; Booking uses the snapshot for quote, payment, and booking without reserving Catalog inventory.

All AI results are marked with `is_ai_generated` and are bookable only as demo data in this test application. Their prices, itineraries, stays, and package availability are fictional, fixed at generation time, and are not supplier offers or live inventory.

Groq is an optional external provider. Enabling it sends destination/date, duration, traveller count and selected search criteria outside this application. Consider privacy, network availability, provider terms, rate limits and cost. Keep `GROQ_API_KEY` server-side; it must never appear in Angular environment files.

| Setting | Default | Purpose |
| --- | --- | --- |
| `SEARCH_CATALOG_BASE_URL` | `http://catalog-service:8000` | Catalog upstream. |
| `SEARCH_REDIS_URL` | `redis://redis:6379/1` | Redis cache. |
| `SEARCH_CATALOG_TIMEOUT_SECONDS` | 10 | Catalog request timeout; transient connection failures retry once. |
| `SEARCH_FLIGHT_HOTEL_CACHE_TTL_SECONDS` | 300 | Flight/hotel response TTL. |
| `SEARCH_HOLIDAY_CACHE_TTL_SECONDS` | 900 | Legacy configuration; holiday Catalog pages are fetched live. |
| `GROQ_FALLBACK_ENABLED` | false | Enable optional AI fallback. |
| `GROQ_API_KEY` | unset | Server-side provider credential. |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Provider model identifier. |
| `GROQ_MIN_RESULTS_BEFORE_FALLBACK` | 4 | Threshold/bound for generated ideas. |
| `GROQ_CACHE_TTL_HOURS` | 24 | AI idea cache duration (1–168 hours). |

Set provider values in the root `.env` used by Compose, then recreate Search. AI generation has a 15-second timeout and SDK retries. `groq_refresh=true` requests fresh holiday packages; `nocache=true` bypasses flight/hotel page and AI caches. A Redis outage disables caching but does not prevent Catalog results from being returned.

## Caching

Flight and hotel result-cache namespaces use `flights:v3` and `hotels:v4` for responses containing bookable AI demo snapshots; pages expire after the configured TTL (300 seconds by default). Separate `groq:flights:*`, `groq:hotels:*`, and `groq:holidays:*` keys hold validated AI recommendations. Holiday Catalog pages are always fetched live. Catalog seeding invalidates only `groq:*` keys using `SCAN` and batched `UNLINK`, not all Redis data. Combined search/suggestions are uncached.

## Tests

```bash
make search-test
ruff check services/search_service
```

## Limitations

- All catalog records are static fictional data. Hotel room counts are not date-specific; holiday availability is only an advertised window.
- Distance sorting fetches matching hotels and uses a deterministic centroid estimate; it is capped at 5,000 rows.
- Combined bundles are unpaginated and do not convert currencies.
- Search has no Catalog change-event consumer; cache expiration is the fallback for flight/hotel changes.
