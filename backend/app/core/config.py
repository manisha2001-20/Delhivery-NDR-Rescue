"""Environment-driven settings. Nothing secret has a real default."""
from __future__ import annotations

import os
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
    # Header holding the visitor's address, set by a proxy that refuses or overwrites a client's own value.
    # Render (which sets RENDER=true) puts every service behind Cloudflare. Empty = not used.
    client_ip_header: str = Field(default_factory=lambda: "cf-connecting-ip" if os.environ.get("RENDER") else "")
    trusted_proxy_hops: int = 0  # n = the n-th X-Forwarded-For entry from the right, when the header above is absent
    log_format: str = "text"  # text | json (one JSON object per line)
    database_url: str = f"sqlite:///{(ROOT_DIR / 'backend' / 'ndr_rescue.db').as_posix()}"

    # TMS sandbox
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: str = ""  # the console's own tenant; eval requests bring their own key
    tms_rate_limit_per_minute: int = 30
    read_rate_limit_per_minute: int = 300   # anonymous reads per client (0 = off); the desk token is exempt
    write_rate_limit_per_minute: int = 120  # anonymous writes per client: evaluation API, token checks, playground
    # Evaluation messages are gated by the conversation's secret, so they get more room: a harness that runs
    # many conversations in parallel from one address must not be refused half-way.
    eval_message_rate_limit_per_minute: int = 600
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
    # The shared OPS_TOKEN keeps working until every member of staff has an account; then set this to false.
    legacy_desk_token: bool = True
    # What a visitor without an account sees. masked: every page, customer data masked. demo: the jury view, a short list of
    # pages without customer conversations, logs or sync, and only on the TMS sandbox. off: nothing. Empty: demo in
    # production, masked elsewhere.
    public_dashboard: str = Field(default="", pattern="^(|masked|demo|off)$")
    session_idle_minutes: int = Field(default=60, ge=5, le=1440)  # a session ends after this long without use ...
    session_max_hours: int = Field(default=12, ge=1, le=72)       # ... and after this long in any case
    # Customer data of closed cases is erased this long after the last activity (docs/SECURITY.md). 0 = never automatically.
    retention_days: int = Field(default=0, ge=0)
    log_retention_days: int = Field(default=90, ge=7)
    # PostgreSQL: disable | prefer | require | verify-ca | verify-full. Empty: require for a host name with a dot (public
    # internet), otherwise the driver's default (encrypted if the server offers it).
    database_sslmode: str = Field(default="", pattern="^(|disable|prefer|require|verify-ca|verify-full)$")
    run_migrations: bool = True  # false: the app's database user may not change the schema; migrate separately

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

    @field_validator("anthropic_api_key", "whatsapp_access_token", "whatsapp_phone_number_id", "whatsapp_app_secret",
                     "whatsapp_verify_token", "twilio_account_sid", "twilio_auth_token", "twilio_from_number",
                     "public_base_url", "pilot_test_phone", "tms_api_key", mode="before")
    @classmethod
    def _strip_credentials(cls, v):
        # Credentials pasted into a dashboard or .env often carry spaces, a newline or quotes; none of
        # those can be part of a key, so they are removed before use (and before validation below).
        return v.strip().strip('"').strip("'").strip() if isinstance(v, str) else v

    @field_validator("retention_days")
    @classmethod
    def _retention_is_not_a_typo(cls, v):
        if 0 < v < 30:
            raise ValueError("RETENTION_DAYS must be 0 (off) or at least 30")
        return v

    @property
    def public_mode(self) -> str:
        return self.public_dashboard or ("demo" if self.app_env == "production" else "masked")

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
    def llm_config_problems(self) -> list[str]:
        """Why the configured Claude settings cannot work (never echoes the key)."""
        if self.llm_provider != "anthropic" or not self.anthropic_api_key:
            return []
        p = []
        k = self.anthropic_api_key
        if _looks_like_placeholder(k):
            p.append("ANTHROPIC_API_KEY is a placeholder")
        elif not k.startswith("sk-ant-") or len(k) < 30 or any(c.isspace() for c in k):
            p.append("ANTHROPIC_API_KEY does not look like an Anthropic API key (sk-ant-...)")
        if not self.llm_model.startswith("claude-"):
            p.append("LLM_MODEL must be a Claude model id")
        if self.llm_effort not in ("low", "medium", "high", "xhigh", "max"):
            p.append("LLM_EFFORT must be low, medium, high, xhigh or max")
        if not 0 < self.llm_timeout_seconds <= 120:
            p.append("LLM_TIMEOUT_SECONDS must be between 0 and 120")
        if not 0 <= self.llm_min_confidence <= 1:
            p.append("LLM_MIN_CONFIDENCE must be between 0 and 1")
        return p

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider == "anthropic" and bool(self.anthropic_api_key) and not self.llm_config_problems

    @property
    def whatsapp_config_problems(self) -> list[str]:
        vals = [self.whatsapp_access_token, self.whatsapp_phone_number_id, self.whatsapp_app_secret,
                self.whatsapp_verify_token]
        if not any(vals):
            return []
        names = ["WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"]
        p = [f"{n} is not set" for n, v in zip(names, vals) if not v]
        p += [f"{n} is a placeholder" for n, v in zip(names, vals) if v and _looks_like_placeholder(v)]
        if self.whatsapp_phone_number_id and not self.whatsapp_phone_number_id.isdigit():
            p.append("WHATSAPP_PHONE_NUMBER_ID must be the numeric id from Meta (not the phone number with +)")
        if self.whatsapp_verify_token and len(self.whatsapp_verify_token) < 16:
            p.append("WHATSAPP_VERIFY_TOKEN should be at least 16 random characters")
        return p

    @property
    def twilio_config_problems(self) -> list[str]:
        if self.voice_provider != "twilio":
            return []
        import re
        p = []
        if not re.fullmatch(r"AC[0-9a-f]{32}", self.twilio_account_sid or ""):
            p.append("TWILIO_ACCOUNT_SID must be AC followed by 32 hex characters")
        if not self.twilio_auth_token or _looks_like_placeholder(self.twilio_auth_token):
            p.append("TWILIO_AUTH_TOKEN is not set")
        if not re.fullmatch(r"\+[1-9]\d{7,14}", self.twilio_from_number or ""):
            p.append("TWILIO_FROM_NUMBER must be an E.164 number such as +14155550100")
        if not self.public_base_url.startswith("https://"):
            p.append("PUBLIC_BASE_URL must be the https URL of this API (Twilio callbacks)")
        return p


def _looks_like_placeholder(v: str) -> bool:
    """Whole-value patterns only: a real random key may contain any short substring."""
    import re
    low = v.lower()
    return bool(re.match(r"^(your|my|insert|enter|replace|put)[-_ ]", low) or "<" in v or ">" in v
                or re.fullmatch(r"[x*.#-]{4,}", low) or re.search(r"[-_ ]here$", low)
                or low in {"changeme", "change-me", "placeholder", "secret", "token", "key", "none", "null", "test"})


@lru_cache
def get_settings() -> Settings:
    return Settings()
