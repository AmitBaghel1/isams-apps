"""Runtime settings, read from environment variables or backend/.env."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Local Supabase Postgres started by `supabase start`.
    database_url: str = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
    # Comma-separated origins allowed to call the API from a browser.
    cors_origins: str = "http://localhost:3000"
    # The protected curriculum YAML files: repo-root config/ (mounted at /config in Docker).
    # Day 13: Gemini, backend only. Empty: the LLM endpoints answer 503.
    gemini_api_key: str = ""
    # Deploy 1: the Supabase project URL. Set, the API needs a Supabase sign-in token on every
    # request; empty (localhost, CI), the demo role switcher's X-Demo-User header is trusted.
    supabase_url: str = ""
    config_dir: Path = Path(__file__).resolve().parents[2] / "config"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
