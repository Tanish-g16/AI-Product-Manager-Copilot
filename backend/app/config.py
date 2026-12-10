from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def _origins() -> list[str]:
    value = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    return [x.strip() for x in value.split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development").lower())
    mongodb_uri: str = field(default_factory=lambda: os.getenv("MONGODB_URI", "").strip())
    mongodb_database: str = field(default_factory=lambda: os.getenv("MONGODB_DATABASE", "prodexa").strip())
    jwt_secret: str = field(default_factory=lambda: os.getenv("JWT_SECRET", "").strip())
    jwt_expire_minutes: int = field(default_factory=lambda: int(os.getenv("JWT_EXPIRE_MINUTES", "1440")))
    oauth_session_secret: str = field(default_factory=lambda: os.getenv("OAUTH_SESSION_SECRET", "").strip())
    backend_public_url: str = field(default_factory=lambda: os.getenv("BACKEND_PUBLIC_URL", "http://localhost:8000").rstrip("/"))
    google_client_id: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_ID", "").strip())
    google_client_secret: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_SECRET", "").strip())
    microsoft_client_id: str = field(default_factory=lambda: os.getenv("MICROSOFT_CLIENT_ID", "").strip())
    microsoft_client_secret: str = field(default_factory=lambda: os.getenv("MICROSOFT_CLIENT_SECRET", "").strip())
    microsoft_tenant_id: str = field(default_factory=lambda: os.getenv("MICROSOFT_TENANT_ID", "common").strip())
    ai_service_url: str = field(default_factory=lambda: os.getenv("AI_SERVICE_URL", "http://localhost:8001").rstrip("/"))
    ai_service_api_key: str = field(default_factory=lambda: os.getenv("AI_SERVICE_API_KEY", "").strip())
    cors_origins: list[str] = field(default_factory=_origins)
    max_import_records: int = field(default_factory=lambda: int(os.getenv("MAX_IMPORT_RECORDS", "20000")))
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", "").strip())
    smtp_port: int = field(default_factory=lambda: int(os.getenv("SMTP_PORT", "587")))
    smtp_user: str = field(default_factory=lambda: os.getenv("SMTP_USER", "").strip())
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", "").strip())
    mail_from: str = field(default_factory=lambda: os.getenv("MAIL_FROM", "").strip())
    frontend_url: str = field(default_factory=lambda: os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/"))
    mongodb_tls_ca_file: str = field(default_factory=lambda: os.getenv("MONGODB_TLS_CA_FILE", "").strip())


def get_settings() -> Settings:
    return Settings()
