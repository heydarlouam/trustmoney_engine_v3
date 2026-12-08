from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TM_", env_file=".env", extra="ignore")

    env: str = "development"
    database_path: Path = Path("./var/trustmoney_engine.sqlite3")
    engine_worker_token: str = Field(min_length=32)
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    price_feed_ws_url: str = ""
    price_feed_token: str = ""
    price_staleness_seconds: float = Field(default=5.0, gt=0, allow_inf_nan=False)
    price_startup_timeout_seconds: float = Field(default=15.0, gt=0, allow_inf_nan=False)
    max_concurrent_accounts: int = Field(default=16, ge=1, le=32)
    http_host: str = "127.0.0.1"
    http_port: int = 8080


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings_factory: Callable[..., Settings] = Settings
    return settings_factory()
