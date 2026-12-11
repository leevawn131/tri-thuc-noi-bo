from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "ai-qa-service"
    port: int = 8007

    identity_service_url: str = "http://identity-service:8001"
    document_service_url: str = "http://document-service:8002"
    embedding_service_url: str = "http://embedding-service:8005"
    retrieval_service_url: str = "http://retrieval-service:8006"
    conversation_service_url: str = "http://conversation-service:8008"

    ollama_base_url: str = "http://host.docker.internal:11435"
    ollama_llm_model: str = "qwen2.5:3b"
    ollama_timeout_seconds: float = 120.0

    retrieval_top_k: int = 5
    retrieval_score_threshold: float = 0.30

    jwt_secret: str = "knowdesk-dev-jwt-secret-change-in-production-2026"
    jwt_algorithm: str = "HS256"
    internal_service_token: str = "knowdesk-internal-service-token-change-me"


@lru_cache
def get_settings() -> Settings:
    return Settings()
