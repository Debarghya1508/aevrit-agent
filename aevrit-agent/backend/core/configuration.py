"""AEVRIT core configuration — pydantic-settings, env-driven, loopback defaults."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_prefix="AEVRIT_",
        extra="ignore",
    )

    app_name: str = "AEVRIT"
    app_version: str = "3.5.1"
    debug: bool = True

    host: str = "127.0.0.1"  # loopback-only by default (privacy requirement)
    port: int = 8000
    frontend_url: str = "http://localhost:5173"

    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'aevrit.db').as_posix()}"
    timezone: str = "Asia/Kolkata"

    # Gmail OAuth
    google_cloud_project_id: str = "aevrit"
    gmail_client_secret_file: str = ""  # absolute path to client_secret_*.json
    gmail_scopes: str = (
        "https://www.googleapis.com/auth/gmail.readonly,"
        "https://www.googleapis.com/auth/gmail.send,"
        "https://www.googleapis.com/auth/gmail.compose"
    )
    # Google Calendar OAuth (minimum read-only scope by default)
    calendar_scopes: str = "https://www.googleapis.com/auth/calendar.readonly"

    # Social platform official-API credentials (all optional — companion mode by default)
    whatsapp_phone_number_id: str = ""       # WhatsApp Business Cloud API Phone Number ID
    whatsapp_access_token: str = ""          # WhatsApp System User access token
    whatsapp_verify_token: str = ""          # Webhook hub.verify_token
    whatsapp_app_secret: str = ""            # X-Hub-Signature-256 HMAC verification
    linkedin_client_id: str = ""             # LinkedIn 'Share on LinkedIn' app client ID
    linkedin_client_secret: str = ""

    # Security
    secret_key: str = "change-me-in-production"
    approval_expiry_minutes: int = 60

    # Hermes runtime
    hermes_home: Path = Path.home() / "AppData" / "Local" / "hermes"
    hermes_default_model: str = "gemini-3.5-flash-lite"

    # Privacy controls
    allow_cloud_processing: bool = False  # Fail-closed: cloud processing disabled by default

    calendar_writes_enabled: bool = False
    linkedin_publishes_enabled: bool = False
    calendar_write_policy_file: Path = BASE_DIR / "data" / "calendar_write_policy.json"

    # Generated documents, tokens & Hermes project skills directories
    documents_dir: Path = BASE_DIR / "data" / "documents"
    hermes_skills_dir: Path = BASE_DIR / ".hermes" / "skills"
    token_dir: Path = BASE_DIR / "secrets" / "tokens"

    @property
    def gmail_scope_list(self) -> list[str]:
        return [s.strip() for s in self.gmail_scopes.split(",") if s.strip()]

    @property
    def calendar_scope_list(self) -> list[str]:
        return [s.strip() for s in self.calendar_scopes.split(",") if s.strip()]


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    for sub in ("data", "logs", "secrets", "secrets/tokens", "data/documents"):
        (BASE_DIR / sub).mkdir(parents=True, exist_ok=True)
    return settings
