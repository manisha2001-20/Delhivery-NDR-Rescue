"""Environment-driven settings. Nothing secret has a real default."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


def default_data_dir() -> str:
    """The original challenge pack (data/source, never committed) when present, otherwise the public,
    PII-free data/sample (synthetic NDR events + the 300 gold conversations). DATA_DIR overrides both."""
    private = ROOT_DIR / "data" / "source"
    if (private / "ndr_events.jsonl").exists() and (private / "sample_conversations.jsonl").exists():
        return str(private)
    return str(ROOT_DIR / "data" / "sample")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    tms_webhook_token: str = ""  # shared secret in the TMS webhook URL (?token=...)
    # Pilot test mode: your own 10-digit number. Sandbox NDRs created from the console with channel
    # 'whatsapp' are delivered to it (and 'Call now' calls it) instead of the placeholder customer phone.
    pilot_test_phone: str = ""
    trusted_proxy_hops: int = 0  # 1 on Render: client IP = right-most X-Forwarded-For entry
    log_format: str = "text"  # text | json (one JSON object per line)
    database_url: str = f"sqlite:///{(ROOT_DIR / 'backend' / 'ndr_rescue.db').as_posix()}"

    # TMS sandbox
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: str = ""  # the console's own tenant; eval requests bring their own key
    tms_rate_limit_per_minute: int = 30
    tms_timeout_seconds: float = 15.0
    tms_max_retries: int = 5

    # LLM (optional: the agent falls back to its rule-based understanding)
    llm_provider: str = "anthropic"  # anthropic | none
    anthropic_api_key: str = ""
    llm_model: str = "claude-opus-5-6"
    llm_effort: str = "low"
    llm_timeout_seconds: float = 10.0  # per attempt; a chat reply must not hang on the LLM
    llm_max_retries: int = 1           # SDK retries on 429/5xx/connection errors
    llm_min_confidence: float = 0.6    # below this the LLM's label is ignored
    llm_breaker_failures: int = 3      # consecutive failures that open the circuit breaker
    llm_breaker_cooldown_seconds: int = 120
    # USD per million tokens, used for cost-per-rescue reporting
    llm_input_usd_per_mtok: float = 4.0
    llm_output_usd_per_mtok: float = 20.0
    usd_to_inr: float = 85.0
    # per-message channel cost (WhatsApp utility template, INR); 0 to ignore
    channel_cost_inr_per_message: float = 0.0

    # Security
    secret_key: str = Field(default="dev-only-change-me")
    ops_token: str = "demo-ops-token"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Background jobs
    enable_background_jobs: bool = True
    sync_interval_seconds: int = 600
    auto_contact_new_ndrs: bool = True
    reminder_after_minutes: int = 120
    handoff_after_reminder_minutes: int = 240
    ops_contact: str = "Dellivery support on 1800-000-0000"
    # "phone": a STOP silences every shipment of that phone number (production behaviour).
    # Evaluator tenants always use "shipment": sandbox-created NDRs share one placeholder phone.
    opt_out_scope: str = "phone"
    # Bonus: outbound voice call after the reminder goes unanswered. none | simulated | twilio
    # "simulated" records the request only; nothing is dialled and the UI says so.
    voice_provider: str = "none"
    voice_max_attempts: int = 2          # per NDR, across retries
    voice_retry_after_minutes: int = 60  # wait before retrying a no-answer / busy / failed call
    voice_quiet_start_hour: int = 20     # IST: no calls from 20:00 ...
    voice_quiet_end_hour: int = 9        # ... until 09:00
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    public_base_url: str = ""            # https URL of this API, for provider callbacks

    # WhatsApp Business Cloud API (optional; the web chat works without it)
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""        # verifies X-Hub-Signature-256 on webhooks
    whatsapp_verify_token: str = ""      # echoed back during webhook verification
    whatsapp_api_version: str = "v21.0"
    whatsapp_opener_template: str = ""   # approved utility template for the first, business-initiated message
    # Language code the template was approved in, for every conversation (Meta's test template
    # hello_world exists only as en_US). Empty: per conversation language (en, hi, ta).
    whatsapp_template_language: str = ""
    # Body variables of the template, in order: any of brand, item, awb. Empty for hello_world.
    whatsapp_template_params: str = ""
    # Pilot guard: real messages go only to these numbers (comma separated). Sandbox NDRs all carry
    # one placeholder phone that may belong to a real person, so an empty list sends nothing.
    whatsapp_recipient_allowlist: str = ""
    whatsapp_max_send_attempts: int = 3

    data_dir: str = Field(default_factory=default_data_dir)

    @field_validator("ops_token", mode="before")
    @classmethod
    def _strip_ops_token(cls, v):
        # A token pasted into a hosting dashboard can carry a stray space or newline; that whitespace
        # is never part of the secret. Stripped before the production strength check, so a token
        # that is only whitespace still counts as empty and is refused.
        return v.strip() if isinstance(v, str) else v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]  # tolerate a pasted "https://x.vercel.app/"

    @property
    def whatsapp_enabled(self) -> bool:
        return all([self.whatsapp_access_token, self.whatsapp_phone_number_id, self.whatsapp_app_secret,
                    self.whatsapp_verify_token])

    @property
    def pilot_phone(self) -> str:
        from app.core.phones import normalize_phone
        return normalize_phone(self.pilot_test_phone) if self.pilot_test_phone else ""

    @property
    def whatsapp_allowlist(self) -> set[str]:
        from app.core.phones import normalize_phone
        return {normalize_phone(p) for p in self.whatsapp_recipient_allowlist.split(",") if p.strip()}

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider == "anthropic" and bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
