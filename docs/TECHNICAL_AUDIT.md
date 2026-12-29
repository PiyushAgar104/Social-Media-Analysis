# TrendTrace AI technical audit

## Scope and repository state

The existing React/Vite application, FastAPI backend, SQLAlchemy persistence, deployment configuration, tests, and recent Git history were inspected before this implementation stage. The work began from PR #2's supplied history and now includes the previously pushed commit `3313e7bcb4263ee753f492d7610c0c7b2f62497c`; the remaining changes described here are uncommitted in this worktree for PR #2.

- PR #2 remains open at the pushed head `3313e7bcb4263ee753f492d7610c0c7b2f62497c` on `trendtrace-complete-ai-upgrade`; this worktree uses a local session branch name based on that commit.
- PR #1 remains open at `d24d3e24f0653cb1eb01f62d9ef5f458f1b83ec0`. PR #2 already contains PR #1's ingestion commit, so updating PR #2 avoids a duplicate implementation.
- No merge or production deployment was performed. The prior Vercel deployment returned 404 for the API, and its repository check required team authorization; production behavior remains unverified.
- The repository is a single frontend/backend project, not a new project: `src/` is the existing React application; `backend/` contains the API, ingestion, persistence, and optional media inference.

## What works

- The existing dashboard and navigation are retained. The API dashboard is backed by persisted provider responses and returns an honest empty feed when no records exist.
- FastAPI serves health, source status, dashboard, manual sync, related GDELT coverage search, and deepfake upload/history routes.
- The ingestion layer has provider-specific collectors for Reddit, YouTube, X, Instagram, Facebook, LinkedIn, GDELT, and RSS/Atom; it normalizes records and enforces a unique `(source, external_id)` key.
- The sync endpoint is protected by `SYNC_SECRET`; credentials are server-side settings, and the frontend does not receive them.
- SQLite is supported locally and PostgreSQL URLs are supported for durable hosting.
- Optional image/video inference uses a pinned Hugging Face model revision, stores result metadata rather than uploads, and describes its result as a model prediction. Actual image and video API inference was exercised in this worktree; model accuracy and production-host inference remain unverified.
- This revision adds public Bluesky search, configurable Mastodon search/hashtag collection, optional Google Trends RSS ingestion, source-specific sync history, keyword storage, paginated/filterable post reads, and actual-record analytics/trend endpoints.
- Source status now distinguishes last attempt from last success, shows per-run fetched/inserted/updated/duplicate/failed counts, and recovers stale `Syncing` rows into a retryable error state. Feed records are marked live-fetch-verified only when they are returned by a successful provider fetch.
- A versioned migration runner now preserves existing tables while applying schema updates, including migration v4 for sync metrics and record provenance. The opt-in in-process scheduler is suitable only for a persistent backend; it remains disabled by default.
- The dashboard retains its TrendTrace navigation and analytics layout while using tracked keywords from the API, reporting source/run history, filtering generic RSS terms, and implementing actual light/dark theme styles.

## Why live records were not appearing

- The previous data loop was request-driven: a dashboard request ran due syncs, and the browser refreshed on an interval. That is polling, not an always-running collector; no visitor means no source sync. This revision adds an opt-in scheduler for persistent hosts and keeps external cron as the serverless-safe option. An isolated local scheduler run verified collection without any API/dashboard request.
- A source was marked `Syncing` before its request completed; a stopped or failed process could leave that persisted state behind. The dashboard now detects attempts older than the bounded request/retry window, writes an error history entry, and allows a later due sync to retry.
- Social platform collectors were gated by credentials and account/product permissions. In this worktree, no credentialed source settings were present, so Reddit, YouTube, X, Meta, and LinkedIn could not return records.
- The default News RSS feed returned 50 real records, the default Google Trends RSS feed returned 10, and the public `mastodon.social` `#climate` feed returned 40. An isolated scheduled run persisted all 100 records; a local API read returned 109 total rows, including 101 with successful live-fetch timestamps and 8 historical rows still unverified.
- The public GDELT request failed after retries, and Bluesky's public endpoint returned HTTP 403. Provider-specific availability, not fabricated placeholders, determines the dashboard's active records.
- The earlier deployment architecture returned 404 for `/api/health` when only Vite assets were deployed. PR #2 includes FastAPI/Vercel configuration, but no production deployment or production API verification was performed.

## Partial or constrained behavior

- Reddit uses OAuth application credentials and the configured search expression. It does not yet expose a subreddit watchlist or user-level history controls.
- YouTube search discovers one page of recent videos and now fetches actual video statistics. Public comments are not fetched. Search pagination is deliberately not automatic so repeated polling does not unexpectedly consume extra quota.
- X, Meta, and LinkedIn connectors can read only what the configured account, API product, scopes, plan, and organization roles permit. An environment variable alone does not establish access.
- Bluesky uses the public AppView search endpoint. A live request from this environment returned HTTP 403; this is reported as an upstream denial, not proof that credentials are required.
- Mastodon is instance-specific. Public hashtag collection succeeded on `mastodon.social` for `#climate` without a token; full-text status search can require an OAuth token and instance permissions.
- Google Trends' official API is in a limited alpha. The default RSS connector is separate and is not represented as the official Trends API.
- Sentiment remains a transparent English keyword heuristic. It is not multilingual, not a trained model, and not a claim-truth assessment.
- GDELT claim search returns related links only. It does not assess whether sources support or contradict a claim.
- Sync normally runs on dashboard requests when a source is due. The optional scheduler successfully ran RSS and Mastodon fetches in a local persistent process against temporary SQLite; it is not reliable inside short-lived serverless functions.
- The dashboard feed is bounded to the latest 200 records. The new posts/trends/analytics APIs query stored records with explicit pagination or date windows; no API response invents records or missing metrics.

## Missing or not verified

- No general TikTok discovery connector: Display API is for an authorized creator's own video list, while Research API access is eligibility- and approval-gated.
- No general-purpose public-web crawler. Configured RSS/Atom and GDELT are supported; arbitrary site crawling is intentionally not enabled.
- No Alembic deployment workflow; the repository uses an explicit, versioned SQLAlchemy migration runner (`schema_migrations`) to preserve the existing schema.
- No durable distributed task queue or multi-region scheduler lease. The database's per-source `Syncing` claim prevents ordinary overlapping runs, but a multi-process production scheduler needs operational validation.
- No claim evidence ranking, source-quality scoring, misinformation verdict, topic model, named entity recognition, or language-aware sentiment.
- Actual image and video inference was run through the FastAPI upload API with the pinned model revision. The image used the repository's `hero.png`; the video was a temporary AVI made from repeated frames of that image. Both predictions were returned and persisted in a temporary test database. This verifies loading, preprocessing, frame sampling, prediction, API persistence, and history serialization, but it does not establish model accuracy or video generalization.
- Webcam capture depends on browser permission and HTTPS/localhost. Video sampling is frame-based and does not analyze temporal consistency or audio. Audio deepfake detection is unsupported.
- Production deployment, live credentialed integrations, scheduled production collection, and deployed deepfake inference are not verified. See [Data sources and setup](DATA_SOURCES.md) for per-platform access requirements.

## Existing components reused

| Component | Reuse |
|---|---|
| `src/App.tsx`, `src/index.css` | Existing TrendTrace dashboard, navigation, visual language, responsive layout, feed, charts, claims panel, and media workflow, incrementally extended with source/run transparency and working light/dark themes |
| `backend/ingestion.py` | Normalization, source adapters, unique-key upserts, request limits, status handling, and sync coordination |
| `backend/database.py` | Existing SQLAlchemy engine/models extended with sync history, tracked keywords, snapshots, and collection timestamps |
| `backend/main.py` | Existing FastAPI app extended with posts, trends, analytics, keyword, and sync-history endpoints |
| `backend/deepfake.py` | Existing optional pinned model implementation; no replacement model was introduced |
| `vercel.json`, `pyproject.toml` | Existing Vercel/FastAPI deployment shape retained; serverless execution is not treated as a durable scheduler |

## Changed areas and required configuration

Implementation changes are limited to `.env.example`, `README.md`, `backend/config.py`, `backend/database.py`, `backend/ingestion.py`, `backend/main.py`, the new `backend/topics.py`, `backend/migrations.py` and `backend/scheduler.py`, `src/App.tsx`, tests, and the two documents under `docs/`.

Credentialed integrations use `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`, `YOUTUBE_API_KEY`, `X_BEARER_TOKEN`, authorized Meta token/account IDs, and LinkedIn token/author URN. Bluesky uses its public endpoint; Mastodon requires a configured instance and may require an access token; Google Trends RSS has a public default feed and is not the official Trends API. Database, CORS, scheduler, sync-secret, and deepfake settings are documented in `.env.example`.

## Deployment and verification boundaries

Use persistent PostgreSQL for production records. Keep `ENABLE_SCHEDULER=false` on Vercel/serverless; trigger authenticated `POST /api/sync` using a trusted external scheduler instead. Set `ENABLE_SCHEDULER=true` only on a continuously running backend process and test shutdown/restart and database availability there.

Automated verification passed: 41 backend tests, frontend production build, and frontend lint. The build still reports a JavaScript chunk over 500 kB. Separate live verification fetched and persisted 50 News RSS items, 10 Google Trends RSS items, and 40 public Mastodon hashtag records from the background scheduler without a manual API request; a local API read verified persisted rows and source status/history. GDELT remained unavailable after retries; Bluesky returned HTTP 403. No Reddit, YouTube, X, Meta, or LinkedIn credentials were configured, so those APIs were not called. Actual image and video inference passed through the API using a temporary SQLite database; the sample AVI used repeated frames from repository artwork and does not establish accuracy. The prior Vercel health endpoint returned 404, and no deployment approval or production verification was obtained.
