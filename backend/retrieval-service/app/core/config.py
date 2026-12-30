from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "retrieval-service"
    port: int = 8006
    qdrant_host: str = "qdrant"
    qdrant_port: int = 6333
    qdrant_collection: str = "knowdesk_documents"
    internal_service_token: str = "knowdesk-internal-service-token-change-me"
    enable_staged_index_cutover: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
