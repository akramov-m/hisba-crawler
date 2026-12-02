# AGENTS.md

Guide for AI agents and developers working on `hisba-crawler`. Read this before changing code.

## What this service does

It crawls a fixed set of e-commerce sites once a day and collects every publicly listed product.
Each site's data is mapped into one unified `ProductDTO`. Every batch is **first saved to the
service's own PostgreSQL database** (the `products` table holds only the *current* state of each
product); the Kafka messages are saved **in the same transaction** (transactional outbox) and then
delivered with retries.

```
Scheduler / POST /crawls ─► SiteCrawler ─► Raw ─► ProductMapper ─► ProductDTO ─┬─► PostgreSQL: products (current state)
                                                                               └─► Kafka product-crawler ─► hisba-main
```

### Responsibility split (do not blur it)

| Service | Owns |
|---------|------|
| **hisba-crawler** (this repo, producer) | Fetching products from sites, normalising them into `ProductDTO`, storing the current state in `products`, publishing to Kafka, and owning the topic. |
| **hisba-main** (Java, consumer) | Consumes the topic and looks the product up by `(site.code, product.externalId)`, creating it when it does not exist. It writes the price into its `product-price-history` table keyed by its product id and the message's `scrapedAt` (an `Instant`). It converts times to local time only when showing them to clients. |

**Price history is NOT stored in this service.** Do not add history or snapshot tables here.

### Kafka contract (consumed by hisba-main)

**Every message must carry four things: the date, the site, the product (including its model),
and the price.** Never drop or rename any of these.

- Topic: `product-crawler`. Key: `site.code:product.externalId` (UTF-8), so every message for a
  product goes to the same partition, in order.
- Value: `ProductEvent` JSON (`infrastructure/kafka/message.py`), camelCase, grouped:
  ```
  schemaVersion, scrapedAt,
  site    { code, name, url, logoUrl },
  product { externalId, name, model, brand, brandImageUrl, category, url, imageUrl, attributes },
  price   { amount, oldAmount, discountPercent, currency, availability }
  ```
- `scrapedAt` is the ISO-8601 UTC **instant** of the crawl run (`2026-11-26T22:00:00Z`), identical
  for every product in that run, and it is the price-history time. Java reads it as `Instant`.
- `amount` / `oldAmount` / `discountPercent` are decimal **strings** (`"45.17"`); consumers parse
  them as `BigDecimal`. `amount` is what the customer pays now, `oldAmount` the crossed-out price.
  `discountPercent` is derived in `message.discount_percent` from those two, identically for every
  site (2 decimals, half-up), and is `null` without a discount.
- Optional fields (`site.logoUrl`, `model`, `brand`, `brandImageUrl`, `category`, `imageUrl`, `oldAmount`, `discountPercent`) are always present and
  may be `null`.
- `ProductEvent` is deliberately separate from the domain `ProductDTO`, so the domain can change
  without breaking consumers. Changes to `message.py` are contract changes; keep
  `tests/unit/infrastructure/test_kafka_message.py` (which pins the exact JSON) in sync.
- Delivery is at-least-once, so the consumer must deduplicate on `(product_id, scrapedAt)`.
- Adding an optional field is fine. Breaking changes require a new `schemaVersion` and a new topic
  (`product-crawler-v2`); never change the current topic in place.

Everything runs in one process, `hisba-crawler serve`: a FastAPI app (Swagger at `/docs`) with an
in-process APScheduler job for the daily crawl. Kafka is optional (`HISBA_KAFKA__ENABLED=false`).
When it is disabled, products are only saved to the DB.

## Commands

```bash
uv sync                                   # install deps (Python 3.12, uv)
uv run pytest                             # tests
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests                     # strict mode
uv run alembic upgrade head               # DB migrations
uv run hisba-crawler serve                # API + scheduler, Swagger at http://localhost:8081/docs
uv run hisba-crawler sites | crawl [-s NAME]
```

Kafka and PostgreSQL are external dependencies configured through `.env` (see `.env.example`).
**This repo intentionally has no `docker-compose.yml`.** A shared compose file for all Hisba
services is maintained separately, so do not add one here. This repo ships only its `Dockerfile`,
which builds one image. Its default command is `serve` (port 8081); migrations run from the same
image with the entrypoint `alembic upgrade head`.

**This service is the producer and owner of the `product-crawler` topic.** On startup it creates
the topic if it is missing (`kafka.create_topic`, with configured partitions, replication factor
and retention). It never modifies an existing topic. Consumers in other services must not create it.

**All four checks (pytest, ruff check, ruff format --check, mypy) must pass before a change is done.**

## Architecture rules (non-negotiable)

1. **Dependencies point inward only:**
   `entrypoints → infrastructure / sites → application → domain`.
   - `domain/` imports nothing from the project except itself.
   - `application/` imports only `domain/` and the abstract contracts in `sites/base.py`.
     It never imports `infrastructure/`, httpx, aiokafka or SQLAlchemy.
   - Concrete classes are wired together **only** in `entrypoints/container.py` (the composition root).
   - API routers talk to the `Container` (use cases + `ReadQueries`), never to the DB session directly.
2. **`ProductDTO` is the contract.** Every site must produce it, and it is also the Kafka message
   schema. Adding an optional field is fine. Any breaking change (renaming, removing, changing a
   type, making a field required) requires bumping `SCHEMA_VERSION` and creating a new topic
   (`product-crawler-v2`).
3. **Crawlers navigate, mappers interpret.** A crawler must not parse prices, normalise values
   or apply business rules. A mapper must not do I/O.
4. **Site-specific code stays in its site package.** Never add `if site == "..."` branches to
   shared code. Helpers that several sites need go into `sites/_common/`.
5. **Persistence must be idempotent.** Re-running a crawl, or saving the same batch twice, must
   never create duplicate products, and an older version must never overwrite newer data.
6. **Save first, publish second, never lose a price.** Our DB is the source of truth. The Kafka
   message of a product is written to `outbox_events` in the *same transaction* as the product row,
   and only the relay talks to Kafka. A Kafka outage never fails a crawl or drops a message: the
   message stays queued and is retried. Delivery is at-least-once, so Kafka consumers must be
   idempotent, because the same product can be published more than once.
7. **Be polite to sites.** Every request goes through `HttpClient`, which applies the rate limit
   and retries. Never call httpx directly from a crawler. Respect `robots.txt` and the site's
   terms of use, and only collect public data.
8. **Money is `Decimal`, never `float`.** When converting from a float, go through `str`:
   `Decimal(str(x))`.
9. **Every time value is an Instant (UTC).** Sites show local dates and times; mappers must
   convert them with `domain.instant.local_to_instant(value, site_tz)` before they enter a
   `ProductDTO`. The `Instant` type rejects naive datetimes and normalises any offset to UTC. The DB
   stores `timestamptz`, and Kafka carries ISO-8601 with `Z`. Never send local dates or times:
   converting to local time for display is hisba-main's job.

## Module and function reference

### `config.py`
| Symbol | Purpose |
|--------|---------|
| `Settings` | Root settings loaded from env (`HISBA_` prefix, `__` for nesting, e.g. `HISBA_KAFKA__BOOTSTRAP_SERVERS`) and from `.env`. |
| `Settings.timezone` | Default `Asia/Tashkent`. It is used **only** to interpret the cron schedule. It never affects stored or sent times. |
| `KafkaSettings` / `DatabaseSettings` / `HttpSettings` / `CrawlSettings` / `SchedulerSettings` / `ApiSettings` | Grouped settings. Defaults are for local dev. `kafka.enabled` and `scheduler.enabled` switch those features off. |
| `get_settings()` | Cached singleton accessor. Use it only in entrypoints; pass settings down explicitly everywhere else. |

### `domain/`
| Symbol | Purpose |
|--------|---------|
| `product.ProductDTO` | Unified, immutable (`frozen`), strict (`extra="forbid"`) product model: identity (`site`, `external_id`), description (`name`, `model`, `brand`, `category`, `url`, `image_url`, `attributes`), price (`price`, `old_price`, `currency`, `availability`) and `scraped_at`. It validates prices (≥0, 2 decimals), the 3-letter currency (upper-cased), URLs, non-empty name/ids and an aware `scraped_at`. Mappers should fill `model` whenever the site exposes it, because hisba-main uses it to match products across sites. |
| `instant.Instant` | Pydantic type for time fields: it requires an aware datetime and converts it to UTC. |
| `instant.local_to_instant(value, tz)` | Converts a site's local `datetime` or `date` (a date means local midnight) in `tz` to a UTC instant. An aware datetime keeps its own offset. |
| `instant.now()` | Current UTC instant; the default clock for use cases. |
| `site.SiteInfo` | `code`, `name`, `url` of a source site. It is sent as the `site` block of every Kafka message. |
| `ProductDTO.key` | `"site:external_id"`, used as the Kafka message key so that all versions of a product go to the same partition (which keeps them ordered). |
| `ProductDTO.identity` | `(site, external_id)` tuple, used by the repository for lookups and deduplication. |
| `product.Availability` | `in_stock` / `out_of_stock` / `unknown`. |
| `product.utcnow()` | Default clock. It is injected into use cases so tests can control time. |
| `errors.MappingError` | Raised by mappers for unrecoverable bad raw data. The item is skipped and counted. |
| `crawl.CrawlReport` | Per-site result: `fetched`, `saved`, `published`, `failed`, `details_fetched`, `details_failed` (logged only, not stored in `crawl_runs`), `error`, timings. `ok` is false when there was an error **or zero products were saved** (zero almost always means the site's layout changed). |
| `crawl.CrawlStatus` | `running` / `success` / `failed`, derived from the report. |
| `ports.ProductRepository` | Port with `save_batch(products)` (must be idempotent), `find_details(site, ids)` (details fetched earlier, with their time) and `mark_details_fetched(site, ids, at)` (called after the batch is saved). |
| `details.ProductDetails` / `details.StoredDetails` | Model and brand from a product page / the same plus when they were fetched. |
| `ports.OutboxRelay` | Port with `relay() -> int`: delivers the Kafka messages queued by `save_batch` and returns how many the broker acknowledged. It does not raise when Kafka is down or rejects a message; those stay queued. |
| `ports.CrawlRunRepository` | Port with `start(report) -> run_id` and `finish(run_id, report)`. It records each crawl. |

### `application/`
| Symbol | Purpose |
|--------|---------|
| `crawl_site.CrawlSite.execute(site, crawler, mapper, details=None)` | Runs one site. It records a crawl run, iterates `crawler.crawl()` and maps each item, then for every `batch_size` products **saves the batch and its Kafka messages to the DB (one transaction), then calls the outbox relay** (if Kafka is enabled). Finally it finishes the crawl run. Every item in a run gets the same `scraped_at` (the run start time), which hisba-main uses as the price-history date. A `MappingError` or `ValidationError` affects only that item (`failed += 1`, crawl continues). Any other exception aborts the site and is recorded in `report.error` instead of being raised, so one broken site never stops the others. `relay=None` means Kafka is disabled. With a `details` fetcher, each batch goes through `DetailsEnricher` before it is saved. |
| `enrich_details.DetailsEnricher` | Fills `model`/`brand` for products the listing left without a model. Fresh stored details are reused with **no request**. A product goes stale after `crawl.details_max_age_days` (30) plus a stable per-product share of `crawl.details_refresh_spread_days` (10, via `spread_offset`, crc32 of the key), so refreshes are spread over days 30–40 instead of all on one day; missing or stale ones are fetched from the product page, falling back to stale details on failure. A failed product page never fails the crawl (`details_failed += 1`). After `crawl.details_max_consecutive_failures` (default 20) failures in a row it stops fetching for the rest of the run. Values from the listing always win. So a site costs one extra request per **new** product, not per product per day. |
| `crawl_sites.CrawlSites` | Runs several sites concurrently (`max_concurrent`) and guarantees the **same site never runs twice at once**. It is shared by the scheduler, the API and the CLI. |
| `CrawlSites.run(specs, skip_busy)` | Crawls the sites and waits for the reports (CLI, scheduler). With `skip_busy=True` it skips sites that are already running instead of raising. |
| `CrawlSites.launch(specs)` | Starts crawling in a background task and returns the site names immediately (API). It raises `SitesBusyError` synchronously, which the API turns into a 409. |
| `CrawlSites.running` / `aclose()` | Names of sites being crawled right now / cancel background crawls on shutdown. |
| `crawl_sites.FetcherFactory` | `SiteSpec -> async context manager yielding a Fetcher`. It is injected so the application layer never imports httpx. |

### Transactional outbox (no lost prices)
Before, a Kafka failure after the product upsert lost that day's price for hisba-main (the DB already held the
new price, but no message was ever sent again). Now:

1. `PostgresProductRepository.save_batch` upserts the products **and** inserts one `outbox_events` row per product
   in one transaction. Unique `(site, external_id, scraped_at)` + `ON CONFLICT DO NOTHING` means saving a batch twice
   (a retry) queues each message once. A new crawl run has a new `scraped_at`, so it queues a new message.
2. `CrawlSite` calls `OutboxRelay.relay()` after every saved batch. Delivered rows get `published_at`; rows that
   fail stay pending with exponential backoff. `report.published` counts what was acknowledged now (it can
   include a backlog from earlier runs, and is lower than `saved` during an outage; that is not a crawl error).
3. A scheduler job (`outbox-relay`, every `outbox.interval_seconds`, default 60) retries pending rows and purges old
   delivered ones; `Container.start` / `stop` also relay once, so a restart after an outage catches up.
4. Delivery is **at-least-once**: if the process dies between the broker acknowledgement and the `published_at` update,
   the message is sent again. hisba-main ignores a repeated `(product, scrapedAt)` (unique constraint + exists check).
   The key stays `site:externalId`, so one product's messages still land on one partition in order.
- `GET /health` shows `outbox_pending`. A value that keeps growing means Kafka (or one poison message, see `last_error`
  in `outbox_events`) needs attention. Disabled Kafka (`HISBA_KAFKA__ENABLED=false`) writes no outbox rows.
- Migration `0007_outbox_events`. Tests: unit tests with in-memory fakes, plus `tests/integration/test_outbox_postgres.py`
  against a real PostgreSQL (atomic commit, idempotence, outage + backoff, per-message isolation, concurrent relays,
  purge); it is skipped unless `HISBA_TEST_DATABASE_URL` points at a throwaway database migrated to head
  (`HISBA_DATABASE__URL=<url> uv run alembic upgrade head`).

### API key
If `INTERNAL_API_KEY` (or `HISBA_INTERNAL_API_KEY`) is set, `/sites`, `/crawls` and `/products` require the header
`X-API-Key` (constant-time comparison, `401` otherwise); `/health` and the Swagger/OpenAPI docs stay open. Unset =
open, as before. `require_api_key` in `entrypoints/api/deps.py`.

### Demo sites
`dummyjson` and `books_toscrape` are public sandboxes (`SiteSpec.demo = True`), not real shops. They are **left out of
"all sites"**: the daily 03:00 crawl, `hisba-crawler crawl` without `-s` and `POST /crawls` without a body skip them, so they stop
adding junk products downstream. `HISBA_CRAWL__INCLUDE_DEMO_SITES=true` brings them back (for tests); naming a site
explicitly (`crawl -s dummyjson`, `{"sites": ["dummyjson"]}`) always works. Already stored demo data is not deleted.
`resolve_sites(names, include_demo=...)` in `sites/registry.py` is the one place that decides this.

### `sites/`
| Symbol | Purpose |
|--------|---------|
| `base.Fetcher` | Protocol a crawler uses for network access: `get_text`, `get_json`, `post_json` (for APIs that read over POST). Lets crawlers be tested with fakes. |
| `base.SiteCrawler[RawT]` | Abstract class. Implement `crawl()` as an async generator that yields raw items. It receives a `Fetcher` as `self._fetcher`. |
| `base.ProductMapper[RawT]` | Abstract class. Implement `to_dto(raw, *, scraped_at)` as a pure function that converts a raw item to a `ProductDTO`. |
| `base.SiteSpec` | Site wiring: `name` (stable code), `title` (human-readable name), `base_url`, `crawler` class, `mapper` instance, `requests_per_second`, `enabled`, optional `details` (a `DetailFetcher` class), `headers` (sent with every request, e.g. the language the API should answer in). `info` returns its `SiteInfo`. |
| `base.DetailFetcher` | Optional abstract class for sites whose listing lacks model/brand. Implement `fetch(product) -> ProductDetails`: the request lives here, the parsing in a pure function in `mapper.py`. |
| `registry.SITES` | The single registry of all sites, keyed by name. |
| `registry.resolve_sites(names)` | Returns the requested specs, or all *enabled* specs when `names` is empty. Raises `ValueError` for unknown names. |
| `_common.model.extract_model(name, brand)` | Heuristic for sites without a model field: the Latin/digit words after the brand in the name, up to the first Cyrillic word, spec (`12/512GB`, `256 GB`, `65W`) or colour. Without the brand in the name the result must contain a digit. |
| `_common.model.normalize_model(raw, brand)` | Cleans a hand-filled model field (drops the brand prefix, trailing colours and anything after `,` / `(`); for a whole name or a leading spec it takes the last code-like word. |
| `_common.parsing.parse_price(text)` | Parses human-formatted prices (`"£51.77"`, `"1 250 000 so'm"`, `"12,500.00"`, `"12.500,50"`, `"99,90"`) into a `Decimal`. It raises `MappingError` when there are no digits. |

Reference adapters:

| Package | Shows how to handle |
|---------|---------------------|
| `books_toscrape/` | (demo site, see below) An HTML site. `parser.py` holds pure selectolax (lexbor) extraction functions (`parse_categories`, `parse_listing`). `crawler.py` walks categories and pagination. `mapper.py` extracts the id from the URL, the price, availability and rating. |
| `alifshop/` | A real marketplace (alifshop.uz) read through the JSON API its web app uses (`gw.alifshop.uz/web/`). The crawler fetches the category tree, walks every **leaf** category page by page (24 offers per page, ~1 700 requests) and skips offers it has already yielded. The raw item is `AlifListing` (leaf category + unvalidated offer dict). The mapper converts prices from **tiyin** (÷100), uses `moderated_offer_id` (UUID) as `external_id`, and puts the seller, discount and label in `attributes`. The listing has no brand or model, so `details.py` (`AlifShopDetails`) reads them from `client/moderated-offers/{slug}`; `mapper.parse_details` parses that response. The first crawl fetches ~36 000 product pages (~5 h at 2 rps); later crawls only fetch new offers. The site's `model` is filled by sellers and is sometimes coarse (`Redmi` for a Redmi Note 15). |
| `idea/` | idea.uz through its public JSON API (`api.idea.uz/api/v2/products`, 100 per page, ~19 requests). The category list is incomplete, so the crawler pages the whole catalog and repeats the pass while it still finds new products (the sort is unstable). `meta.total` counts duplicates (1 872 rows, 1 846 distinct). The model comes from the site's `name` field via `normalize_model`, falling back to `extract_model(title_name)`. |
| `openshop/` | openshop.uz through `web.openshop.uz/api/v1` (**POST**, `language: ru` header). 48 per page and a silent cap at page 50, so the crawler queries per top category (splitting a category above 2 400 products into its children) and stops when `meta.current_page` is not the page it asked for. Category = second tree level (the third is mostly brands). No model field: `extract_model(name, brand)`. `old_price == total` means no discount. |
| `dummyjson/` | (demo site, see below) A JSON API with offset pagination. The crawler yields raw dicts, and the mapper validates them against `RawDummyProduct`. A malformed item therefore counts as one failure instead of aborting the whole page. |

### `infrastructure/`
| Symbol | Purpose |
|--------|---------|
| `http.HttpClient` | httpx implementation of `Fetcher`. Applies the per-site rate limit, the User-Agent and timeouts, follows redirects, decodes brotli (installed via `httpx[brotli]`, because some CDNs send `br` even when it was not requested), and retries with exponential backoff and jitter on transport errors and on status 408/425/429/5xx. Use it as an async context manager. |
| `http.rate_limiter.RateLimiter.acquire()` | Spaces requests at least `1/rps` apart. Safe across concurrent tasks. |
| `kafka.message.ProductEvent` | The Kafka contract: `schemaVersion`, `scrapedAt` (UTC instant) and the `site`, `product` and `price` blocks, in camelCase. `from_dto(dto, site_info)` builds it. |
| `kafka.serialization` | `encode_key`, `encode_value` and `decode_value` define the wire format: the key is `site:external_id` and the value is `ProductEvent` JSON. |
| `kafka.producer.KafkaEventSink` | Sends already encoded messages (key/value bytes) with `acks=all`, idempotence and gzip. `send` returns a future resolved by the broker acknowledgement. `start` ensures the topic exists, then connects; if the broker is down at that moment the next `send` tries again, so the service starts and crawls during an outage. |
| `outbox.encoder.ProductEventEncoder` | `ProductDTO` → `OutboxEntry` (`site`, `external_id`, `scraped_at`, Kafka key, JSON payload built from `ProductEvent`). |
| `outbox.relay.PostgresOutboxRelay` | Claims due rows (`FOR UPDATE SKIP LOCKED`, so concurrent relays never double-send), sends them, marks acknowledged rows `published_at`, and backs off failed ones individually (30 s doubling to 1 h, `attempts`, `last_error`). `purge()` deletes delivered rows after `outbox.retention_days`. |
| `kafka.topics.ensure_topic(admin, settings)` | Creates the products topic when it is missing; returns `True` if it created it. An existing topic, or one created concurrently by another instance (`TopicAlreadyExistsError`), is fine. Any other broker error is raised. Partitions and configs of an existing topic are never changed. |
| `kafka.topics.ensure_products_topic(settings)` | Opens an `AIOKafkaAdminClient` and calls `ensure_topic`. |
| `db.models.ProductRow` | Table `products`: current state, one row per `(site, external_id)`. |
| `db.models.CrawlRunRow` | Table `crawl_runs`: one row per site crawl with its status, counters and error. |
| `db.repository.PostgresProductRepository.save_batch` | Upserts the newest version of each product on `(site, external_id)`. It updates only when `last_seen_at` is not older, so an out-of-order write never overwrites newer data. `first_seen_at` is never updated. No history is written. |
| `db.repository.latest_per_product` | Collapses a batch to the newest message per product, because Postgres rejects an upsert that touches the same row twice. |
| `db.crawl_runs.PostgresCrawlRunRepository` | `CrawlRunRepository` implementation: inserts a `running` row, then updates it with the final report. |
| `db.queries.ReadQueries` | Read-only queries for the API: `list_products` (filter by site and name search, paginated), `get_product`, `list_crawl_runs`, `ping`. |
| `db.session` | Creates the async engine and the session factory. |

### `entrypoints/`
| Symbol | Purpose |
|--------|---------|
| `container.Container` | Composition root. It owns the DB engine and the Kafka producer (only when `kafka.enabled`), and wires the repositories, `CrawlSite`, `CrawlSites` (with an `HttpClient` per site) and `ReadQueries`. Call `start()` before use and `stop()` on shutdown. |
| `container.configure_logging(level)` | Sets the log format and quietens noisy libraries. |
| `scheduler.create_scheduler(settings, crawler)` | APScheduler job: a daily crawl of all enabled sites (`skip_busy=True`, `max_instances=1`, coalesce). It logs failing sites; the alerting hook is still a TODO. |
| `api.app.create_app(settings, container)` | FastAPI factory. The lifespan starts the container and the scheduler (if enabled) and stops them on shutdown. Tests can pass a fake container. |
| `api.deps.ContainerDep` | FastAPI dependency that returns the `Container` from `app.state`. |
| `api.schemas` | Request and response models (`ProductOut`, `CrawlRunOut`, ...). They are explicit API contracts and are never returned as raw ORM rows. |
| `api.routers.health` | `GET /health`: database ping (503 if it is down), whether Kafka and the scheduler are enabled, and which sites are running. |
| `api.routers.sites` | `GET /sites`: registered adapters and whether each one is running. |
| `api.routers.crawls` | `POST /crawls` (202; 400 for an unknown site, 409 if a site is already running) and `GET /crawls` (history). |
| `api.routers.products` | `GET /products` (filtering and pagination), `GET /products/{id}`. |
| `cli` | Typer commands: `serve` (uvicorn, API + scheduler), `crawl` (one-off run; exit code 1 if any site is not ok), `sites`. |

## How to add a new site

1. Create `src/hisba_crawler/sites/<site_name>/` with these files:
   - `raw.py`: the raw shape. For HTML sites, a dataclass of unparsed strings; for JSON sites, a
     pydantic model with `extra="ignore"`.
   - `parser.py` (HTML sites only): pure functions `html, page_url → raw items`. Resolve relative
     links with `urljoin`.
   - `crawler.py`: subclass of `SiteCrawler[Raw]` that handles navigation and pagination only.
   - `mapper.py`: subclass of `ProductMapper[Raw]` that does all cleaning. Use `parse_price`, set
     `currency` explicitly, and choose a **stable** `external_id` (the site's own product id,
     never a list position). Put extra site-specific fields in `attributes: dict[str, str]`.
   - `__init__.py`: `SPEC = SiteSpec(name=SITE, ...)` with a conservative `requests_per_second`
     (≤ 2 unless the site allows more).
   - `details.py` (only if the listing lacks the model): subclass of `DetailFetcher` that reads
     model/brand from the product page, and set `details=` in the spec. **Always look for the
     model**: hisba-main and the AI service match products across sites by it.
2. Register the spec in `sites/registry.py`.
3. Add tests in `tests/unit/sites/test_<site_name>.py`: save a real HTML or JSON sample in
   `tests/fixtures/`, then test the parser and the mapper against it. Use a fake `Fetcher` for the
   pagination logic.
4. Run it against the live site once: `uv run hisba-crawler crawl -s <site_name>`.

Tips: prefer the site's internal JSON API (find it in DevTools → Network) over HTML. Site names
are `snake_case` and must never change after release, because they are part of the product
identity.

## Database changes

- Change `infrastructure/db/models.py` **and** add a new Alembic revision in
  `migrations/versions/` (`uv run alembic revision --autogenerate -m "..."`, then review it).
  Never edit a migration that has already been applied.
- Keep the naming convention defined in `models.NAMING_CONVENTION`.
- If you add a column to `products`, also add it to `_UPDATABLE` / `_product_values` in the
  repository when it should be refreshed on every crawl.

## Code style

- Python 3.12, using PEP 695 generics (`class SiteCrawler[RawT]`), `X | None` and `StrEnum`.
- Line length is 100. Lint with ruff (`E,F,W,I,B,UP,SIM,RUF,ASYNC`) and format with ruff format.
- mypy strict: every function has full type hints, and no `# type: ignore` without a reason.
- Fully async I/O. No blocking calls (`requests`, `time.sleep`) in async code.
- Constructor injection: pass dependencies in and never create them inside a use case.
- Logs use `key=value` style messages: `logger.info("crawl finished site=%s ...", site)`.
- Keep comments for *why* something is done, not *what* it does.

## Testing rules

- Unit tests do not touch the network, Kafka or Postgres. Use the fakes in `tests/fakes.py`
  (`InMemoryRepository`, `InMemoryPublisher` (an outbox relay fake), `InMemoryCrawlRuns`, `ListCrawler`, `IdMapper`,
  `NullFetcher`) and HTML/JSON fixtures.
- Test the API with `TestClient` and a fake container: `create_app(settings, fake_container)`
  (see `tests/unit/api/test_api.py`).
- Use `tests/conftest.py::make_product(**overrides)` to build valid DTOs.
- Every mapper needs tests for the happy path and for malformed input.
- pytest-asyncio is in `auto` mode, so plain `async def test_...` works.

## Known gaps / TODO

- Alerting (Telegram/Slack) when a site's report is not ok.
- If Kafka fails mid-crawl, the products are saved in the DB but not published, and nothing
  re-publishes them. The fix is an outbox table.
- API authentication.
- A Playwright-based `Fetcher` for JS-rendered sites.
- Integration tests against real Postgres and Kafka (testcontainers).
- Publishing to a real Kafka broker has not been verified yet. The DB and API were verified
  locally against PostgreSQL 17.
