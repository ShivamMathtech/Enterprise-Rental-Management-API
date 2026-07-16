from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Enterprise Rental Management API"
    app_version: str = "1.0.0"
    environment: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    secret_key: str = "change-this-secret-in-production-at-least-32-characters"
    access_token_minutes: int = 30
    refresh_token_days: int = 14
    database_url: str = "sqlite:///./rental_management.db"
    redis_url: str = ""
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    trusted_hosts: str = "localhost,127.0.0.1,testserver"
    default_currency: str = "USD"
    default_tax_rate: float = 12.0
    max_login_attempts: int = 5
    lockout_minutes: int = 15
    grace_period_minutes: int = 30

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    @property
    def cors_origins_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

    @property
    def trusted_hosts_list(self) -> list[str]:
        return [x.strip() for x in self.trusted_hosts.split(",") if x.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
