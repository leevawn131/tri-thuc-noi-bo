from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "conversation-service"
    port: int = 8008

    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "knowdesk_ai"
    postgres_user: str = "knowdesk"
    postgres_password: str = "knowdesk_password"

    identity_service_url: str = "http://identity-service:8001"
    document_service_url: str = "http://document-service:8002"

    jwt_secret: str = "knowdesk-dev-jwt-secret-change-in-production-2026"
    jwt_algorithm: str = "HS256"
    internal_service_token: str = "knowdesk-internal-service-token-change-me"

    @property
    def database_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
