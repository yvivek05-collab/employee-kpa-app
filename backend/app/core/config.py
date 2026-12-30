from functools import lru_cache
from typing import Literal
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://kpa:kpa@localhost:5432/kpa"
    jwt_secret: str = Field(min_length=32)
    access_token_expire_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=30)
    session_idle_minutes: int = Field(default=60, ge=5)
    failed_login_limit: int = Field(default=5, ge=1)
    lock_minutes: int = Field(default=15, ge=1)
    password_min_length: int = Field(default=12, ge=12)
    cookie_secure: bool = True
    cors_origins: list[str] = ["http://localhost:5173"]
    frontend_url: str = "http://localhost:5173"
    admin_login_email: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl"] = "starttls"
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@example.org"
    api_docs: bool = True
    # Evidence files are stored in this folder (server: /var/lib/kpa/evidence).
    evidence_dir: str = "var/evidence"
    # ClamAV daemon socket; uploads are scanned when it exists ("not scanned" otherwise).
    clamd_socket: str = "/var/run/clamav/clamd.ctl"
    # Reads video length for the maximum-duration rule; skipped if not installed.
    ffprobe_path: str = "ffprobe"

    @field_validator("jwt_secret")
    @classmethod
    def real_secret(cls, value):
        # Refuse to start with the placeholder copied from .env.example.
        if "REPLACE_WITH" in value or "CHANGE_ME" in value:
            raise ValueError("JWT_SECRET still holds the example placeholder")
        return value


@lru_cache
def settings() -> Settings:
    return Settings()
