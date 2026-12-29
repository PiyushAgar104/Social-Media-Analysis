from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./trendtrace.db"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,https://social-media-analysis-ai.vercel.app"
    SYNC_INTERVAL_SECONDS: int = 60
    SYNC_SECRET: str = ""
    ENABLE_SCHEDULER: bool = False
    SOCIAL_SEARCH_QUERY: str = "energy OR climate OR technology"
    YOUTUBE_SYNC_INTERVAL_SECONDS: int = 1200
    REDDIT_CLIENT_ID: str = ""
    REDDIT_CLIENT_SECRET: str = ""
    REDDIT_USER_AGENT: str = "TrendTraceAI/1.0 (by u/replace-with-your-reddit-username)"
    YOUTUBE_API_KEY: str = ""
    X_BEARER_TOKEN: str = ""
    NEWS_RSS_URLS: str = "https://news.google.com/rss/search?q=energy%20OR%20climate%20OR%20technology&hl=en-US&gl=US&ceid=US:en"
    GDELT_API_URL: str = "https://api.gdeltproject.org/api/v2"
    META_ACCESS_TOKEN: str = ""
    META_PAGE_ID: str = ""
    INSTAGRAM_USER_ID: str = ""
    META_API_VERSION: str = "v22.0"
    LINKEDIN_ACCESS_TOKEN: str = ""
    LINKEDIN_AUTHOR_URN: str = ""
    LINKEDIN_API_VERSION: str = "202601"
    BLUESKY_API_URL: str = "https://public.api.bsky.app"
    MASTODON_INSTANCE_URL: str = ""
    MASTODON_ACCESS_TOKEN: str = ""
    GOOGLE_TRENDS_RSS_URL: str = "https://trends.google.com/trending/rss?geo=US"
    DEEPFAKE_MODEL_ID: str = "prithivMLmods/Deep-Fake-Detector-v2-Model"
    DEEPFAKE_MODEL_REVISION: str = "3a99ae26f52c7ac7c3a53103b6cf3a8b617f7093"
    DEEPFAKE_CACHE_DIR: str = ""
    DEEPFAKE_MAX_UPLOAD_MB: int = 50
    DEEPFAKE_VIDEO_MAX_FRAMES: int = 8

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
