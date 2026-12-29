# TrendTrace AI technical audit

## Scope and repository state

The existing React/Vite application, FastAPI backend, SQLAlchemy persistence, deployment configuration, tests, and recent Git history were inspected before this implementation stage. The working tree began at PR #2's supplied commit (`28e6585203e5081a1b428ca74820009c77b572ae`).

- PR #2 remains open at that head on `trendtrace-complete-ai-upgrade`; this worktree uses a local branch name but starts from the same commit.
- PR #1 remains open at `d24d3e24f0653cb1eb01f62d9ef5f458f1b83ec0`. PR #2 already contains PR #1's ingestion commit, so updating PR #2 avoids a duplicate implementation.
- Neither PR has human review feedback. The observed Vercel check asks a team member to authorize the deployment; Netlify reports a pending deployment approval. These are external deployment approvals, not evidence that the revised production app works.
- The repository is a single frontend/backend project, not a new project: `src/` is the existing React application; `backend/` contains the API, ingestion, persistence, and optional media inference.

## What works

- The existing dashboard and navigation are retained. The API dashboard is backed by persisted provider responses and returns an honest empty feed when no records exist.
- FastAPI serves health, source status, dashboard, manual sync, related GDELT coverage search, and deepfake upload/history routes.
- The ingestion layer has provider-specific collectors for Reddit, YouTube, X, Instagram, Facebook, LinkedIn, GDELT, and RSS/Atom; it normalizes records and enforces a unique `(source, external_id)` key.
- The sync endpoint is protected by `SYNC_SECRET`; credentials are server-side settings, and the frontend does not receive them.
- SQLite is supported locally and PostgreSQL URLs are supported for durable hosting.
- Optional image/video inference uses a pinned Hugging Face model revision, stores result metadata rather than uploads, and describes its result as a model prediction. Prior work verified image inference; video/model generalization and production-host inference remain unverified.
- This revision adds public Bluesky search, configurable Mastodon search/hashtag collection, optional Google Trends RSS ingestion, source-specific sync history, keyword storage, paginated/filterable post reads, and actual-record analytics/trend endpoints.
- A versioned migration runner now preserves existing tables while applying schema updates. The opt-in in-process scheduler is suitable only for a persistent backend; it is disabled by default.

## Why live records were not appearing

- The previous data loop was request-driven: a dashboard request ran due syncs, and the browser refreshed on an interval. That is polling, not an always-running collector; no visitor means no source sync. This revision adds an opt-in scheduler for persistent hosts and keeps external cron as the serverless-safe option.
- Social platform collectors were gated by credentials and account/product permissions. In this worktree, no credentialed source settings were present, so Reddit, YouTube, X, Meta, and LinkedIn could not return records.
- The default News RSS feed did return real records (50 in the latest live sync); the public GDELT request failed after retries, and Bluesky's public endpoint returned HTTP 403. Therefore the currently observed sparse feed is explained by actual source availability, not by inserting fabricated placeholders.
- The earlier deployment architecture returned 404 for `/api/health` when only Vite assets were deployed. PR #2 includes FastAPI/Vercel configuration, but its current Vercel check is awaiting team authorization; no claim is made that the production API is now deployed.

## Partial or constrained behavior

- Reddit uses OAuth application credentials and the configured search expression. It does not yet expose a subreddit watchlist or user-level history controls.
- YouTube search discovers one page of recent videos and now fetches actual video statistics. Public comments are not fetched. Search pagination is deliberately not automatic so repeated polling does not unexpectedly consume extra quota.
- X, Meta, and LinkedIn connectors can read only what the configured account, API product, scopes, plan, and organization roles permit. An environment variable alone does not establish access.
- Bluesky uses the public AppView search endpoint. A live request from this environment returned HTTP 403, so the endpoint was not verified live here.
- Mastodon is instance-specific. A request to the configured test instance returned HTTP 422 in this environment; another instance or its access settings may behave differently. Keyword search can require an OAuth token; unauthenticated collection is limited to public hashtag timelines.
- Google Trends' official API is in a limited alpha. The optional RSS connector is separate, operator-configured, and not represented as the official Trends API.
- Sentiment remains a transparent English keyword heuristic. It is not multilingual, not a trained model, and not a claim-truth assessment.
- GDELT claim search returns related links only. It does not assess whether sources support or contradict a claim.
- Sync normally runs on dashboard requests when a source is due. The optional scheduler requires a persistent process and is not reliable inside short-lived serverless functions.
- The dashboard feed is bounded to the latest 200 records. The new posts/trends/analytics APIs query stored records with explicit pagination or date windows; no API response invents records or missing metrics.

## Missing or not verified

- No general TikTok discovery connector: Display API is for an authorized creator's own video list, while Research API access is eligibility- and approval-gated.
- No general-purpose public-web crawler. Configured RSS/Atom and GDELT are supported; arbitrary site crawling is intentionally not enabled.
- No Alembic deployment workflow; the repository uses an explicit, versioned SQLAlchemy migration runner (`schema_migrations`) to preserve the existing schema.
- No durable distributed task queue or multi-region scheduler lease. The database's per-source `Syncing` claim prevents ordinary overlapping runs, but a multi-process production scheduler needs operational validation.
- No claim evidence ranking, source-quality scoring, misinformation verdict, topic model, named entity recognition, or language-aware sentiment.
- Webcam capture depends on browser permission and HTTPS/localhost. Video sampling is frame-based and does not analyze temporal consistency or audio. Audio deepfake detection is unsupported.
- Production deployment, live credentialed integrations, scheduled production collection, and deployed deepfake inference are not verified. See [Data sources and setup](DATA_SOURCES.md) for per-platform access requirements.

## Existing components reused

| Component | Reuse |
|---|---|
| `src/App.tsx`, `src/index.css` | Existing TrendTrace dashboard, navigation, visual language, responsive layout, feed, charts, claims panel, and media workflow |
| `backend/ingestion.py` | Normalization, source adapters, unique-key upserts, request limits, status handling, and sync coordination |
| `backend/database.py` | Existing SQLAlchemy engine/models extended with sync history, tracked keywords, snapshots, and collection timestamps |
| `backend/main.py` | Existing FastAPI app extended with posts, trends, analytics, keyword, and sync-history endpoints |
| `backend/deepfake.py` | Existing optional pinned model implementation; no replacement model was introduced |
| `vercel.json`, `pyproject.toml` | Existing Vercel/FastAPI deployment shape retained; serverless execution is not treated as a durable scheduler |

## Changed areas and required configuration

Implementation changes are limited to `.env.example`, `README.md`, `backend/config.py`, `backend/database.py`, `backend/ingestion.py`, `backend/main.py`, the new `backend/migrations.py` and `backend/scheduler.py`, `src/App.tsx`, tests, and the two documents under `docs/`.

Credentialed integrations use `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`, `YOUTUBE_API_KEY`, `X_BEARER_TOKEN`, authorized Meta token/account IDs, and LinkedIn token/author URN. Bluesky uses its public endpoint; Mastodon requires a configured instance and may require an access token; Google Trends RSS is optional. Database, CORS, scheduler, sync-secret, and deepfake settings are documented in `.env.example`.

## Deployment and verification boundaries

Use persistent PostgreSQL for production records. Keep `ENABLE_SCHEDULER=false` on Vercel/serverless; trigger authenticated `POST /api/sync` using a trusted external scheduler instead. Set `ENABLE_SCHEDULER=true` only on a continuously running backend process and test shutdown/restart and database availability there.

Automated mocks validate response parsing and error paths; they do not prove external connectivity or approval. In the actual public-source sync from this worktree, News RSS returned and persisted 50 feed items; GDELT remained unavailable after retries; Bluesky's public endpoint returned HTTP 403 (an upstream denial, not proof that Bluesky requires credentials). A separate unauthenticated Mastodon endpoint probe returned HTTP 422; no Mastodon instance is configured. No Reddit, YouTube, X, Meta, or LinkedIn credentials were present, so those APIs were not called. The PR's Vercel deployment check is waiting for team authorization, and the Netlify deployment is pending approval; production health and persistence remain unverified. Re-run the exact tests and build commands in `README.md` after changes.
