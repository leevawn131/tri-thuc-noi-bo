from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "processing-service"
    port: int = 8003

    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_default_user: str = "knowdesk"
    rabbitmq_default_pass: str = "knowdesk_password"
    rabbitmq_queue_document_processing: str = "document.processing"

    document_service_url: str = "http://document-service:8002"
    identity_service_url: str = "http://identity-service:8001"
    ocr_service_url: str = "http://ocr-service:8004"
    embedding_service_url: str = "http://embedding-service:8005"
    retrieval_service_url: str = "http://retrieval-service:8006"

    internal_service_token: str = "knowdesk-internal-service-token-change-me"
    chunk_max_chars: int = 700
    chunk_overlap_chars: int = 120
    processing_max_concurrency: int = 2
    ollama_base_url: str = "http://host.docker.internal:11435"
    ollama_llm_model: str = "qwen2.5:3b"
    ollama_metadata_model: str = ""
    ollama_timeout_seconds: float = 240.0
    deployment_license_mode: str = "academic"  # "academic" or "commercial"
    allow_non_commercial_models: bool = False

    enable_logical_structure: bool = True
    enable_document_relations: bool = True
    enable_staged_index_cutover: bool = True
    auto_retrofit_legacy_store: bool = False

    @property
    def effective_metadata_model(self) -> str:
        return (self.ollama_metadata_model or "").strip() or self.ollama_llm_model

    @property
    def rabbitmq_url(self) -> str:
        return (
            f"amqp://{self.rabbitmq_default_user}:{self.rabbitmq_default_pass}"
            f"@{self.rabbitmq_host}:{self.rabbitmq_port}/"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
