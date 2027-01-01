
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )
    app_name: str = "Multi-Node DAG Orchestrator"
    environment: str = "development"
    log_level: str = "INFO"
    
    database_url: SecretStr
    test_database_url: SecretStr | None = None
    kafka_bootstrap_servers: str = "localhost:9092"

    jwt_secret_key: SecretStr
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    session_absolute_expire_days: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]

@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]