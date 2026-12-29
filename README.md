# TrendTrace AI

TrendTrace collects publicly available search results and content from accounts you are authorized to access, stores normalized records, and presents source-by-source sync status. The dashboard displays provider responses only; it does not insert synthetic posts or preview analytics.

## Local development

Requirements: Node.js 20+ and Python 3.10+.

1. Copy `.env.example` to `.env`. Leave credentials blank to start with configured News RSS and Google Trends RSS feeds; GDELT is attempted separately and may be unavailable.
2. Install and start the API:

   ```powershell
   python -m pip install -r requirements.txt
   python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
   ```

3. In a second terminal, install and start the frontend:

   ```powershell
   npm ci
   npm run dev
   ```

4. Open `http://localhost:5173` and inspect the source status cards. Dashboard requests sync due providers; **Refresh dashboard** reloads current data and syncs providers whose cadence is due.

Run backend tests with `python -m unittest discover -s tests -v`; check the frontend with `npm run build` and `npm run lint`.

## Architecture

```mermaid
flowchart LR
  P[Public APIs and RSS] --> C[Provider collectors]
  C --> N[Normalize and deduplicate]
  N --> D[(SQLite or PostgreSQL)]
  D --> A[FastAPI analytics and status API]
  A --> U[React dashboard polling every 30 seconds]
  F[Image or video upload] --> M[Optional local ViT inference]
  M --> D
  Q[Claim text] --> G[GDELT related-coverage search]
  G --> U
```

Provider polling is request-driven by default, not a continuous stream. A provider failure does not invalidate other provider results. Source cards distinguish credentials, permissions, failed attempts, last successful sync, and current-run fetched/inserted/updated/duplicate/failed counts. Each stored item shows whether it has been observed in a successful provider fetch; older persisted items are not retroactively called verified. Deepfake inference is optional and executed by the backend; model output is stored as metadata only. Claim search retrieves related coverage and does not make a truth judgment.

## Repository layout

| Path | Purpose |
|---|---|
| `backend/main.py` | FastAPI routes, dashboard aggregation, claim search, deepfake API |
| `backend/ingestion.py` | Provider-specific collectors, normalization, deduplication, source status |
| `backend/database.py` | SQLAlchemy models, database engine, schema initialization |
| `backend/config.py` | Environment-based settings |
| `backend/deepfake.py` | Optional model loading, media decoding, inference |
| `src/` | React, TypeScript, styling, and dashboard |
| `tests/` | Collector, API, validation, and persistence tests |
| `requirements.txt` | Core backend dependencies |
| `requirements-deepfake.txt` | Optional local inference dependencies |

### Optional image/video deepfake inference

The standard backend requirements do not install the large machine-learning runtime. To enable the optional local model, install its dependencies and preload the pinned weights:

```powershell
python -m pip install -r requirements-deepfake.txt
python -m backend.deepfake
```

The configured model is [`prithivMLmods/Deep-Fake-Detector-v2-Model`](https://huggingface.co/prithivMLmods/Deep-Fake-Detector-v2-Model), published under Apache-2.0. The first preload downloads the pinned model revision from Hugging Face and requires network access and several hundred megabytes of disk space. The API loads the model lazily if it has not been preloaded. Uploads are processed by the backend and the database stores result metadata, not uploaded media. The image model returns an uncalibrated classifier score, not proof of manipulation. For video it averages scores from up to `DEEPFAKE_VIDEO_MAX_FRAMES` sampled frames; it does not analyze temporal consistency or audio. Webcam sampling uses the browser camera API and needs localhost or an HTTPS origin. On deployments that do not install the optional dependencies and model, inference reports unavailable rather than a fabricated result.

## Live data, cadence, and persistence

The backend uses official HTTP APIs or configured RSS/Atom feeds. It polls when a live dashboard is requested and a source is due (60 seconds by default); the dashboard refreshes every 30 seconds. **Refresh dashboard** reloads persisted data and syncs only providers whose cadence is due. This is polling, not a provider push stream. The authenticated `POST /api/sync` endpoint can trigger a sync when `SYNC_SECRET` is configured; send it in the `X-Sync-Secret` header. An optional standard-library in-process scheduler can be enabled with `ENABLE_SCHEDULER=true` on a persistent backend; it was exercised against live RSS and Mastodon sources in a local isolated database. Leave it disabled on Vercel/serverless and use an external scheduler instead.

Every item is normalized and upserted by provider and external ID. Provider sync errors are kept separate so one failed API does not discard other sources' successful results. Sync attempts are persisted in `sync_history`; database changes are applied through the versioned migration runner and recorded in `schema_migrations`. `DATABASE_URL` defaults to local SQLite for development; configure a managed PostgreSQL database for Vercel because serverless local files are not durable across instances or deployments. Set `DATABASE_URL` to the provider's PostgreSQL connection string.

Available connectors and required configuration:

| Source | Access |
|---|---|
| News RSS | Public RSS/Atom; set one or more newline-separated URLs in `NEWS_RSS_URLS`. A Google News RSS search is the default; 50 items were fetched live in this worktree. |
| Google Trends RSS | Public, unofficial Trends RSS endpoint set by `GOOGLE_TRENDS_RSS_URL`; this is not the official limited-alpha API. Ten items were fetched live in this worktree. |
| GDELT | Public DOC API; configured by default, but the live endpoint was unavailable after bounded retries in this worktree. |
| Reddit | Reddit API app credentials: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, and descriptive `REDDIT_USER_AGENT`. |
| YouTube | YouTube Data API key: `YOUTUBE_API_KEY`; quota limits apply. Search defaults to a 20-minute sync cadence to conserve quota (`YOUTUBE_SYNC_INTERVAL_SECONDS`). |
| X | X API v2 recent-search bearer token: `X_BEARER_TOKEN`; account tier and API access are required. |
| Instagram | Authorized Instagram Graph API access token and account ID: `META_ACCESS_TOKEN`, `INSTAGRAM_USER_ID`. |
| Facebook | Authorized Facebook Page Graph API access token and Page ID: `META_ACCESS_TOKEN`, `META_PAGE_ID`. |
| LinkedIn | Authorized organization Posts API token and author URN: `LINKEDIN_ACCESS_TOKEN`, `LINKEDIN_AUTHOR_URN`; set a currently supported `LINKEDIN_API_VERSION`. |
| Bluesky | Public AppView keyword search; optional endpoint override: `BLUESKY_API_URL`. |
| Mastodon | Configurable instance: `MASTODON_INSTANCE_URL`; status search may require `MASTODON_ACCESS_TOKEN` and instance permissions. Without a token, use hashtag terms for public tag feeds. The public `mastodon.social` hashtag feed returned 40 records for `#climate` in this worktree. |

Meta and LinkedIn connectors read only the authorized account or organization configured by the operator. They do not search arbitrary users. Any connector without credentials or access remains **Credentials Required**, **Permission Required**, or reports its actual sync error. In one local API verification, the database contained 109 records, of which 101 had a successful live-fetch timestamp and 8 remained unverified historical rows. This count is local to that worktree, not a production or deployment result. Provider API access, permissions, quotas, RSS availability, database provisioning, and Vercel account limits are external prerequisites; configured credentials alone do not prove a successful connection. See [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) for source-specific scope, quotas, and setup, and [docs/TECHNICAL_AUDIT.md](docs/TECHNICAL_AUDIT.md) for implementation status and known limitations.

Interaction counts are displayed only when the provider returned them. An X verified badge is shown only when the API explicitly supplied it; other identities are labeled unverified. Geographic summaries use only source-provided location values. Sentiment is a transparent keyword heuristic, not an AI model or truth assessment. No misinformation classifier is configured, so live content is not assigned risk or truth scores.

The dashboard/API does not implement end-user authentication. Before connecting any source that could return non-public account content, protect the Vercel deployment with Vercel Deployment Protection or put the API behind an authenticated gateway. Do not expose authorized-account data through a public deployment.

Claim verification is not configured. The claim panel can search GDELT for related public news coverage, but it does not extract claims or classify results as supporting or contradicting evidence. Do not treat related coverage as a truth verdict.

## Vercel deployment

The deployed frontend previously returned `404` for `/api/health`: it was published as a Vite-only site while the FastAPI backend was not part of the deployment. This repository configures Vercel to build the Vite assets and export `backend.main:app` as the FastAPI application, serving API routes and frontend assets together. Production behavior has not been reverified; do not consider this deployment ready until the hosted health, source, database, and API routes are tested.

1. Import or reconnect this repository in Vercel with the repository root as the project root. Keep the framework preset on automatic detection; `pyproject.toml` specifies the FastAPI entrypoint and frontend build command.
2. Add production environment variables in Vercel Project Settings. At minimum configure `DATABASE_URL` to a persistent PostgreSQL service. Add the source credentials you have permission to use. Keep secrets in server-side Vercel environment variables; never prefix credentials with `VITE_`.
3. After the repository's deployment approval is granted, deploy and confirm `https://social-media-analysis-ai.vercel.app/api/health` returns JSON with `"status":"ok"`, then open `/api/sources` and check each source's status and last sync. Verify live records through `/api/dashboard?mode=live`. A prior deployment check was waiting for authorization; no deployment was performed during this work.
4. If the frontend and API are deployed on different origins, set the frontend build variable `VITE_API_BASE_URL` to the backend origin and set `CORS_ORIGINS` on the API to the exact frontend origin. For the single-origin Vercel setup, leave `VITE_API_BASE_URL` blank.
5. To trigger scheduled refreshes independent of dashboard visitors, call the authenticated `POST /api/sync` endpoint from a trusted scheduler and configure `SYNC_SECRET`. The app's normal dashboard polling still syncs due sources automatically.
6. Deepfake inference is optional and is not included in the default deployment dependencies. A serverless deployment may not have enough storage, memory, or execution time for the several-hundred-megabyte model. Use a protected backend with the optional dependencies installed for inference; do not assume the deployed endpoint can load the model until it has been tested there.

Vercel function duration and database connection limits depend on the Vercel plan and database provider. Provider credentials and API approval are not present in the repository, so those sources cannot be reported as connected until configured and successfully synced.

## API endpoints

| Method and path | Purpose |
|---|---|
| `GET /api/health` | Health and application version |
| `GET /api/sources` | Current configured source status |
| `GET /api/posts` | Persisted posts with source, keyword, date filters, and offset pagination |
| `GET /api/trends` | Mention counts, available engagement, and tracked-keyword sync snapshots |
| `GET /api/analytics` | Platform and heuristic sentiment counts from persisted records |
| `GET /api/keywords` | List tracked keywords |
| `POST /api/keywords` | Add a tracked keyword |
| `GET /api/sync/history` | Recent per-source sync outcomes |
| `GET /api/dashboard` | Live persisted records and calculated dashboard values; triggers due source sync |
| `POST /api/sync` | Manually sync providers; requires `X-Sync-Secret` |
| `GET /api/claims/search?claim=...` | Search related GDELT coverage; no truth classification |
| `POST /api/deepfake/analyze` | Multipart image/video model inference |
| `GET /api/deepfake/history?limit=20` | Stored model result metadata |
