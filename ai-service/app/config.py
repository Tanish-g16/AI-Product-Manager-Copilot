"""Settings are read from environment variables each time get_settings() is called."""
import os
from pathlib import Path
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def _list(name: str, default: str = "") -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development").strip().lower())
    api_key: str = field(default_factory=lambda: os.getenv("AI_SERVICE_API_KEY", "").strip())
    cors_origins: list[str] = field(default_factory=lambda: _list("CORS_ORIGINS", "http://localhost:5173"))
    max_records: int = field(default_factory=lambda: _int("MAX_RECORDS", 20000))
    max_text_chars: int = field(default_factory=lambda: _int("MAX_TEXT_CHARS", 5000))
    sentiment_backend: str = field(default_factory=lambda: os.getenv("SENTIMENT_BACKEND", "lexicon").strip().lower())
    sentiment_model: str = field(default_factory=lambda: os.getenv("SENTIMENT_MODEL", "").strip())
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "none").strip().lower())
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "").strip())
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    openrouter_api_key: str = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY", "").strip())
    openrouter_site_url: str = field(default_factory=lambda: os.getenv("OPENROUTER_SITE_URL", "").strip())
    openrouter_app_name: str = field(default_factory=lambda: os.getenv("OPENROUTER_APP_NAME", "NEXORA").strip())
    llm_timeout: float = field(default_factory=lambda: _float("LLM_TIMEOUT_SECONDS", 18.0))
    llm_max_completion_tokens: int = field(default_factory=lambda: _int("LLM_MAX_COMPLETION_TOKENS", 4096))
    llm_allow_deterministic_fallback: bool = field(
        default_factory=lambda: os.getenv("LLM_ALLOW_DETERMINISTIC_FALLBACK", "false").strip().lower() == "true"
    )
    agent_evidence_model: str = field(default_factory=lambda: os.getenv("AGENT_EVIDENCE_MODEL", "").strip())
    agent_strategy_model: str = field(default_factory=lambda: os.getenv("AGENT_STRATEGY_MODEL", "").strip())
    agent_prioritization_model: str = field(default_factory=lambda: os.getenv("AGENT_PRIORITIZATION_MODEL", "").strip())
    agent_delivery_model: str = field(default_factory=lambda: os.getenv("AGENT_DELIVERY_MODEL", "").strip())
    agent_synthesis_model: str = field(default_factory=lambda: os.getenv("AGENT_SYNTHESIS_MODEL", "").strip())
    jira_base_url: str = field(default_factory=lambda: os.getenv("JIRA_BASE_URL", "").strip().rstrip("/"))
    jira_email: str = field(default_factory=lambda: os.getenv("JIRA_EMAIL", "").strip())
    jira_api_token: str = field(default_factory=lambda: os.getenv("JIRA_API_TOKEN", "").strip())
    jira_project_key: str = field(default_factory=lambda: os.getenv("JIRA_PROJECT_KEY", "").strip())


def get_settings() -> Settings:
    return Settings()
