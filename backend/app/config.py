from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "sqlite+aiosqlite:///./devpulse.db"
    redis_url: str = "redis://localhost:6379/0"
    app_secret_key: str = ""
    credential_encryption_key: str = ""
    access_token_minutes: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
