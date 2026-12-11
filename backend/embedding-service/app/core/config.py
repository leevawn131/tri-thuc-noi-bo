from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "embedding-service"
    port: int = 8005
    embedding_provider: str = "fastembed"  # "fastembed" or "ollama"
    fastembed_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    fastembed_cache_path: str = "/app/.cache/fastembed"
    ollama_base_url: str = "http://host.docker.internal:11435"
    ollama_embedding_model: str = "bge-m3"
    internal_service_token: str = "knowdesk-internal-service-token-change-me"


@lru_cache
def get_settings() -> Settings:
    return Settings()
