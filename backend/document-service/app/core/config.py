from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "document-service"
    port: int = 8002

    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "knowdesk_ai"
    postgres_user: str = "knowdesk"
    postgres_password: str = "knowdesk_password"

    minio_host: str = "minio"
    minio_api_port: int = 9000
    minio_root_user: str = "knowdesk_minio"
    minio_root_password: str = "knowdesk_minio_password"
    minio_bucket: str = "knowdesk-documents"
    minio_secure: bool = False

    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_default_user: str = "knowdesk"
    rabbitmq_default_pass: str = "knowdesk_password"
    rabbitmq_queue_document_processing: str = "document.processing"

    retrieval_service_url: str = "http://retrieval-service:8006"
    identity_service_url: str = "http://identity-service:8001"

    jwt_secret: str = "knowdesk-dev-jwt-secret-change-in-production-2026"
    jwt_algorithm: str = "HS256"
    internal_service_token: str = "knowdesk-internal-service-token-change-me"

    max_file_size_bytes: int = 50 * 1024 * 1024  # 50 MB

    enable_logical_structure: bool = True
    enable_document_relations: bool = True
    enable_clause_effective_resolver: bool = True
    auto_retrofit_legacy_store: bool = False

    @property
    def database_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def minio_endpoint(self) -> str:
        return f"{self.minio_host}:{self.minio_api_port}"

    @property
    def rabbitmq_url(self) -> str:
        return (
            f"amqp://{self.rabbitmq_default_user}:{self.rabbitmq_default_pass}"
            f"@{self.rabbitmq_host}:{self.rabbitmq_port}/"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
