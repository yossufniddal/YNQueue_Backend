from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    db_host: str = "161.35.66.137"
    db_port: int = 1433
    db_name: str = "QueueManagement"
    db_user: str = "sa"
    db_password: str = ""

    http_host: str = "0.0.0.0"
    http_port: int = 8000

    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 12

    cors_origins: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.jwt_secret:
        raise RuntimeError("JWT_SECRET is required (set it in .env)")
    if not s.db_password:
        raise RuntimeError("DB_PASSWORD is required (set it in .env)")
    return s
