from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "ocr-service"
    port: int = 8004
    ocr_languages: str = "vie+eng"
    pdf_dpi: int = 200
    internal_service_token: str = "knowdesk-internal-service-token-change-me"


@lru_cache
def get_settings() -> Settings:
    return Settings()
