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

    # Privacy & Safety Controls (DRY_RUN=true globally overrides legacy live-write flags)
    allow_cloud_processing: bool = False  # Fail-closed: cloud processing disabled by default
    dry_run: bool = True  # Hard default: simulate external actions unless explicitly toggled off

    # Rate limits & deduplication defaults (persisted overrides live in RuntimeConfig SQLite table)
    daily_email_cap: int = 10
    daily_job_app_cap: int = 15
    professor_cooldown_days: int = 30
    followup_delay_days: int = 10

    # Cloud LLM provider API keys (optional; loaded strictly from env)
    gemini_api_key: str = ""
    openai_api_key: str = ""

    # Academic discovery API settings (optional)
    semantic_scholar_api_key: str = ""
    openalex_mailto: str = ""

    # Cryptographic approval HMAC key (never falls back to a hardcoded literal)
    approval_hmac_key: str = ""

    # Telegram quick-approve bridge (fail-closed if allowed chat IDs are empty)
    telegram_bot_token: str = ""
    telegram_allowed_chat_ids: str = ""

    # Dynamic 1-page LaTeX resume tailoring (optional local compiler)
    latex_compiler: str = ""  # "" = auto-detect (tectonic -> pdflatex -> xelatex)
    latex_compile_timeout_seconds: int = 30

    # Hands-free Voice HUD (optional faster-whisper + edge-tts)
    whisper_model: str = "base.en"
    tts_voice: str = "en-GB-RyanNeural"

    # Legacy live-write flags (still gated by dry_run=False and Approval Centre)
    calendar_writes_enabled: bool = False
    linkedin_publishes_enabled: bool = False
    calendar_write_policy_file: Path = BASE_DIR / "data" / "calendar_write_policy.json"

    # Config, profile, generated documents, screenshots, tokens & Hermes skills directories
    config_dir: Path = BASE_DIR / "config"
    models_config_file: Path = BASE_DIR / "config" / "models.yaml"
    user_profile_file: Path = BASE_DIR / "data" / "user_profile.yaml"
    documents_dir: Path = BASE_DIR / "data" / "documents"
    screenshots_dir: Path = BASE_DIR / "data" / "screenshots"
    master_resume_tex_file: Path = BASE_DIR / "data" / "master_resume.tex"
    resumes_tailored_dir: Path = BASE_DIR / "data" / "resumes" / "tailored"
    papers_arxiv_dir: Path = BASE_DIR / "data" / "papers" / "arxiv"
    dossiers_dir: Path = BASE_DIR / "data" / "dossiers"
    skill_backups_dir: Path = BASE_DIR / "data" / "skill_backups"
    hermes_skills_dir: Path = BASE_DIR / ".hermes" / "skills"
    token_dir: Path = BASE_DIR / "secrets" / "tokens"

    @property
    def gmail_scope_list(self) -> list[str]:
        return [s.strip() for s in self.gmail_scopes.split(",") if s.strip()]

    @property
    def calendar_scope_list(self) -> list[str]:
        return [s.strip() for s in self.calendar_scopes.split(",") if s.strip()]

    @property
    def telegram_allowed_chat_id_list(self) -> list[str]:
        return [s.strip() for s in self.telegram_allowed_chat_ids.split(",") if s.strip()]

    @property
    def effective_calendar_writes_enabled(self) -> bool:
        return (not self.dry_run) and bool(self.calendar_writes_enabled)

    @property
    def effective_linkedin_publishes_enabled(self) -> bool:
        return (not self.dry_run) and bool(self.linkedin_publishes_enabled)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    for sub in ("config", "data", "data/documents", "data/screenshots", "data/resumes/tailored", "data/papers/arxiv", "logs", "secrets", "secrets/tokens"):
        (BASE_DIR / sub).mkdir(parents=True, exist_ok=True)
    return settings
