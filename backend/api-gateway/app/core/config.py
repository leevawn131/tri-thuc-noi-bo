from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "api-gateway"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    identity_service_url: str = "http://identity-service:8001"
    document_service_url: str = "http://document-service:8002"
    processing_service_url: str = "http://processing-service:8003"
    ocr_service_url: str = "http://ocr-service:8004"
    embedding_service_url: str = "http://embedding-service:8005"
    retrieval_service_url: str = "http://retrieval-service:8006"
    ai_qa_service_url: str = "http://ai-qa-service:8007"
    conversation_service_url: str = "http://conversation-service:8008"

    jwt_secret: str = "knowdesk-dev-jwt-secret-change-in-production-2026"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 120
    internal_service_token: str = "knowdesk-internal-service-token-change-me"

    cookie_secure: bool = False
    trust_proxy_headers: bool = False
    gateway_login_rate_limit_per_minute: int = 30
    gateway_api_rate_limit_per_minute: int = 300

    @property
    def auth_cookie_max_age_seconds(self) -> int:
        return max(60, int(self.jwt_access_token_expire_minutes) * 60)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
