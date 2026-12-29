# TrendTrace AI

TrendTrace collects publicly available search results and content from accounts you are authorized to access, stores normalized records, and presents source-by-source sync status. Live mode contains provider responses only; it does not fill missing connections with preview posts. Demo mode is separately labeled and contains synthetic examples.

## Local development

Requirements: Node.js 20+ and Python 3.11+.

1. Copy `.env.example` to `.env`. Leave credentials blank to start with the public News RSS and GDELT sources.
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

4. Open `http://localhost:5173`, select **LIVE MODE**, and inspect the source status cards. Sync starts on the first live dashboard request and repeats when due.

Run backend tests with `python -m unittest discover -s tests -v`; check the frontend with `npm run build` and `npm run lint`.

## Live data, cadence, and persistence

The backend uses official HTTP APIs or configured RSS/Atom feeds. It polls when a live dashboard is requested and a source is due (60 seconds by default); the dashboard refreshes every 30 seconds. This is polling, not a provider push stream. The authenticated `POST /api/sync` endpoint can trigger a sync when `SYNC_SECRET` is configured; send it in the `X-Sync-Secret` header.

Every item is normalized and upserted by provider and external ID. Provider sync errors are kept separate so one failed API does not discard other sources' successful results. `DATABASE_URL` defaults to local SQLite for development; configure a managed PostgreSQL database for Vercel because serverless local files are not durable across instances or deployments. Set `DATABASE_URL` to the provider's PostgreSQL connection string.

Available connectors and required configuration:

| Source | Access |
|---|---|
| News RSS | Public RSS/Atom; set one or more newline-separated URLs in `NEWS_RSS_URLS`. A Google News RSS search is the default. |
| GDELT | Public DOC API; configured by default. |
| Reddit | Reddit API app credentials: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`. |
| YouTube | YouTube Data API key: `YOUTUBE_API_KEY`; quota limits apply. Search defaults to a 20-minute sync cadence to conserve quota (`YOUTUBE_SYNC_INTERVAL_SECONDS`). |
| X | X API v2 recent-search bearer token: `X_BEARER_TOKEN`; account tier and API access are required. |
| Instagram | Authorized Instagram Graph API access token and account ID: `META_ACCESS_TOKEN`, `INSTAGRAM_USER_ID`. |
| Facebook | Authorized Facebook Page Graph API access token and Page ID: `META_ACCESS_TOKEN`, `META_PAGE_ID`. |
| LinkedIn | Authorized organization Posts API token and author URN: `LINKEDIN_ACCESS_TOKEN`, `LINKEDIN_AUTHOR_URN`; set a currently supported `LINKEDIN_API_VERSION`. |

Meta and LinkedIn connectors read only the authorized account or organization configured by the operator. They do not search arbitrary users. Any connector without credentials or access remains **Not Configured** or reports its actual sync error. Provider API access, permissions, quotas, RSS availability, database provisioning, and Vercel account limits are external prerequisites; configured credentials alone do not prove a successful connection.

Interaction counts are displayed only when the provider returned them. An X verified badge is shown only when the API explicitly supplied it; other identities are labeled unverified. Geographic summaries use only source-provided location values. Sentiment is a transparent keyword heuristic, not an AI model or truth assessment. No misinformation classifier is configured, so live content is not assigned risk or truth scores.

The dashboard/API does not implement end-user authentication. Before connecting any source that could return non-public account content, protect the Vercel deployment with Vercel Deployment Protection or put the API behind an authenticated gateway. Do not expose authorized-account data through a public deployment.

## Vercel deployment

The deployed frontend previously returned `404` for `/api/health`: it was published as a Vite-only site while the FastAPI backend was not part of the deployment. This repository now configures Vercel to build the Vite assets and export `backend.main:app` as the FastAPI application, serving API routes and frontend assets together.

1. Import or reconnect this repository in Vercel with the repository root as the project root. Keep the framework preset on automatic detection; `pyproject.toml` specifies the FastAPI entrypoint and frontend build command.
2. Add production environment variables in Vercel Project Settings. At minimum configure `DATABASE_URL` to a persistent PostgreSQL service. Add the source credentials you have permission to use. Keep secrets in server-side Vercel environment variables; never prefix credentials with `VITE_`.
3. Redeploy the production branch. Confirm `https://social-media-analysis-ai.vercel.app/api/health` returns JSON with `"status":"ok"`, then open `/api/sources` and check each source's status and last sync. Verify live records through `/api/dashboard?mode=live`.
4. If the frontend and API are deployed on different origins, set the frontend build variable `VITE_API_BASE_URL` to the backend origin and set `CORS_ORIGINS` on the API to the exact frontend origin. For the single-origin Vercel setup, leave `VITE_API_BASE_URL` blank.
5. To trigger scheduled refreshes independent of dashboard visitors, call the authenticated `POST /api/sync` endpoint from a trusted scheduler and configure `SYNC_SECRET`. The app's normal dashboard polling still syncs due sources automatically.

Vercel function duration and database connection limits depend on the Vercel plan and database provider. Provider credentials and API approval are not present in the repository, so those sources cannot be reported as connected until configured and successfully synced.
