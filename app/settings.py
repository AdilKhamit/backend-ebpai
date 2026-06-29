from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="EPB_",
        extra="ignore",
    )

    app_name: str = "EPB AI Backend"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./epb_ai.sqlite3"
    jwt_secret: str = "dev-secret-change-before-deploy"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 14
    upload_dir: str = "uploads"
    seed_demo_data: bool = True
    seed_admin_email: str = "admin@company.kz"
    seed_admin_password: str | None = None
    integration_api_key: str | None = None
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )
    cors_origin_regex: str | None = (
        r"^https://.*\.netlify\.app$|"
        r"^http://192\.168\.\d{1,3}\.\d{1,3}:5173$"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
