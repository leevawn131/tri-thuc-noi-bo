from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    service_name: str = "identity-service"
    port: int = 8001

    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "knowdesk_ai"
    postgres_user: str = "knowdesk"
    postgres_password: str = "knowdesk_password"

    jwt_secret: str = "knowdesk-dev-jwt-secret-change-in-production-2026"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 10080  # 1 week
    internal_service_token: str = "knowdesk-internal-service-token-change-me"
    enable_demo_seed: bool | None = None

    login_max_attempts_per_account: int = 5
    login_max_attempts_per_ip: int = 20
    login_window_seconds: int = 300
    login_lockout_seconds: int = 900

    @property
    def should_seed_demo_users(self) -> bool:
        if self.enable_demo_seed is not None:
            return bool(self.enable_demo_seed)
        return self.app_env.lower() in {"development", "dev", "demo", "test"}

    @property
    def database_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
