"""Application configuration. Every secret comes from the environment — never from source."""
from __future__ import annotations

from functools import lru_cache
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_postgres_url(url: str | None) -> str | None:
    """Normalize Render/PaaS postgres:// scheme to postgresql:// without altering hostname or credentials."""
    if not url or not isinstance(url, str):
        return url
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql://" + cleaned[len("postgres://"):]
    return cleaned


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "apps/api/.env", "../../.env"), env_file_encoding="utf-8", extra="ignore"
    )

    # ---------- runtime ----------
    ENV: Literal["development", "test", "staging", "production"] = Field(
        default="development",
        validation_alias=AliasChoices("ENV", "ENVIRONMENT", "APP_ENV"),
    )

    @field_validator("ENV", mode="before")
    @classmethod
    def _normalize_env(cls, v: Any) -> str:
        if isinstance(v, str):
            v_clean = v.strip().lower()
            if v_clean in ("prod", "production"):
                return "production"
            if v_clean in ("dev", "development"):
                return "development"
            if v_clean in ("stage", "staging"):
                return "staging"
            if v_clean in ("test", "testing"):
                return "test"
            return v_clean
        return v
    APP_NAME: str = "Winners Creek API"
    API_V1_PREFIX: str = "/api/v1"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    INSTITUTION_TIMEZONE: str = "Asia/Kolkata"

    # ---------- CORS ----------
    CORS_ORIGINS: str = "http://localhost:3000"

    # ---------- PostgreSQL (Primary Production Database) ----------
    DATABASE_URL: str = "postgresql://postgres@localhost:5432/cnc"
    MIGRATION_DATABASE_URL: str | None = None
    # true (default): the API and worker apply pending migrations when they start.
    # false: migrations run as a separate step (python -m app.db.postgres) before
    # deploy, e.g. an ECS one-off task; the app then only checks they are applied
    # and does not need MIGRATION_DATABASE_URL.
    RUN_MIGRATIONS_ON_STARTUP: bool = True
    USE_POSTGRES: bool = True
    PG_POOL_MIN_SIZE: int = 5
    PG_POOL_MAX_SIZE: int = 20

    @field_validator("DATABASE_URL", "MIGRATION_DATABASE_URL", mode="before")
    @classmethod
    def _normalize_pg_urls(cls, v: Any) -> Any:
        return normalize_postgres_url(v) if isinstance(v, str) else v

    # ---------- MongoDB ----------
    MONGODB_URL: str = "mongodb://localhost:27017"
    MONGODB_DB: str = "eedi_lms"
    # Dev/CI escape hatch: run against an in-process Mongo-compatible store when no server is
    # reachable. Refused in production (see validator below) so it can never mask a misconfig.
    USE_INMEMORY_DB: bool = False

    # ---------- Redis ----------
    REDIS_URL: str = "redis://localhost:6379/0"
    USE_FAKE_REDIS: bool = False

    # ---------- JWT / sessions ----------
    JWT_SECRET: str = "dev-only-insecure-secret-change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_TTL_MINUTES: int = 15
    REFRESH_TOKEN_TTL_DAYS: int = 7
    REFRESH_COOKIE_NAME: str = "eedi_refresh"
    REFRESH_COOKIE_PATH: str = "/api/v1/auth"
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    COOKIE_DOMAIN: str | None = None

    # ---------- password / lockout ----------
    PASSWORD_MIN_LENGTH: int = 8
    MAX_FAILED_LOGINS: int = 5
    LOCKOUT_MINUTES: int = 15
    LOGIN_RATE_LIMIT: str = "10/minute"
    # How many reverse proxies in front of the API append to X-Forwarded-For.
    # 0 = legacy behaviour (trust the left-most entry, which a client can forge).
    # Set to the real hop count once the proxy chain is confirmed (e.g. 1 behind
    # a single AWS ALB). Used for rate limits, lockouts and audit logs.
    TRUSTED_PROXY_HOPS: int = 0
    OTP_TTL_MINUTES: int = 10
    OTP_MAX_SENDS_PER_HOUR: int = 5

    # ---------- storage (Supabase / S3 / Local) ----------
    STORAGE_DRIVER: Literal["supabase", "s3", "local"] = "s3"
    SUPABASE_URL: str | None = None
    SUPABASE_ANON_KEY: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: str | None = None
    SUPABASE_STORAGE_BUCKET: str = "cnc-lms-files"
    S3_BUCKET: str = "eedi-lms-private"
    S3_REGION: str = "ap-south-1"
    S3_ENDPOINT_URL: str | None = None
    AWS_ACCESS_KEY_ID: str | None = None
    AWS_SECRET_ACCESS_KEY: str | None = None
    SIGNED_URL_TTL_SECONDS: int = 900
    LOCAL_STORAGE_ROOT: str = "./.storage"

    # ---------- AI & Speech-to-Text ----------
    AI_PROVIDER: Literal["gemini", "groq", "anthropic", "openai", "huggingface", "mock"] = "gemini"
    AI_API_KEY: str | None = None
    AI_MODEL: str = "gemini-3.5-flash"
    GEMINI_API_KEY: str | None = None
    GROQ_API_KEY: str | None = None
    GROQ_MODEL: str = "qwen/qwen3.8-27b"
    AI_BASE_URL: str | None = None
    AI_TIMEOUT_SECONDS: int = 45
    STT_PROVIDER: Literal["groq", "whisper", "deepgram", "mock"] = "groq"
    STT_API_KEY: str | None = None
    STT_MODEL: str = "whisper-large-v3-turbo"
    AI_REQUIRE_EVIDENCE: bool = True

    # ---------- email ----------
    EMAIL_VERIFICATION_ENABLED: bool = True
    LOGIN_EMAIL_OTP_ENABLED: bool = False  # Feature flag: when False, skips login-time email OTP gate
    EMAIL_PROVIDER: Literal["console", "smtp", "nodemailer"] = "console"
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    EMAIL_FROM: str = "no-reply@eedilms.app"
    PUBLIC_WEB_URL: str = "http://localhost:3000"
    # Node.js Nodemailer microservice (EMAIL_PROVIDER=nodemailer)
    EMAIL_SERVICE_URL: str | None = None          # e.g. https://cnc-email-service.onrender.com
    EMAIL_SERVICE_API_KEY: str | None = None       # Shared secret — set this in both services
    EMAIL_SERVICE_TIMEOUT_SECONDS: int = 10

    # ---------- push ----------
    FCM_ENABLED: bool = False
    FCM_SERVER_KEY: str | None = None

    # ---------- workers / queue ----------
    QUEUE_NAME: str = "eedi:jobs"
    QUEUE_EAGER: bool = False  # run jobs inline (tests only)
    JOB_MAX_ATTEMPTS: int = 3
    REPORT_ASYNC_ROW_THRESHOLD: int = 5000

    # ---------- business rules ----------
    ATTENDANCE_DEFAULTER_THRESHOLD: float = 75.0
    CERTIFICATE_MIN_ATTENDANCE: float = 75.0
    CERTIFICATE_MIN_AVG_SCORE: float = 60.0
    WEAK_STUDENT_THRESHOLD: float = 50.0
    EVALUATION_EDIT_WINDOW_HOURS: int = 72
    BULK_IMPORT_MAX_ROWS: int = 5000
    SCORING_VERSION: str = "1.0.0"
    EEDI_TRAINER_WEIGHT: float = 0.6
    EEDI_AI_WEIGHT: float = 0.4

    # ---------- dev ----------
    ALLOW_DEV_ENDPOINTS: bool = True
    PUBLIC_SIGNUP_ENABLED: bool = True
    SELF_SIGNUP_ROLES: str = "STUDENT"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def self_signup_roles(self) -> list[str]:
        return [r.strip().upper() for r in self.SELF_SIGNUP_ROLES.split(",") if r.strip()]

    @property
    def is_production(self) -> bool:
        return self.ENV == "production"

    @field_validator("JWT_SECRET")
    @classmethod
    def _reject_default_secret_in_prod(cls, v: str, info) -> str:
        if info.data.get("ENV") == "production" and "dev-only" in v:
            raise ValueError("JWT_SECRET must be set to a strong value in production")
        return v

    def assert_production_safe(self) -> None:
        """Fail fast on configurations that are fine in dev but unacceptable in production."""
        if not self.is_production:
            return
        problems: list[str] = []
        rt_url = normalize_postgres_url(self.DATABASE_URL) or ""
        mig_url = normalize_postgres_url(self.MIGRATION_DATABASE_URL) or ""
        rt_parsed = urlparse(rt_url) if rt_url else None
        mig_parsed = urlparse(mig_url) if mig_url else None

        if not rt_url or "postgresql" not in rt_url or not rt_parsed or not rt_parsed.hostname or not rt_parsed.path.lstrip("/"):
            problems.append("DATABASE_URL must be a valid PostgreSQL connection string with host and database in production")
        if not mig_url and not self.RUN_MIGRATIONS_ON_STARTUP:
            pass  # migrations run as a separate step; the schema-owner URL is not needed here
        elif not mig_url or "postgresql" not in mig_url or not mig_parsed or not mig_parsed.hostname or not mig_parsed.path.lstrip("/"):
            problems.append("MIGRATION_DATABASE_URL must be configured as a valid PostgreSQL connection string with host and database in production")
        elif mig_url == rt_url:
            problems.append("MIGRATION_DATABASE_URL must not be identical to DATABASE_URL in production (least-privilege role separation required)")
        elif rt_parsed and mig_parsed:
            if rt_parsed.username and mig_parsed.username and rt_parsed.username == mig_parsed.username:
                problems.append("MIGRATION_DATABASE_URL must use a separate PostgreSQL role from DATABASE_URL in production")
            if rt_parsed.path.lstrip("/") != mig_parsed.path.lstrip("/"):
                problems.append("MIGRATION_DATABASE_URL and DATABASE_URL must target the same PostgreSQL database in production")
            if rt_parsed.hostname != mig_parsed.hostname:
                problems.append("MIGRATION_DATABASE_URL and DATABASE_URL must target the same PostgreSQL host in production")
        if self.USE_INMEMORY_DB:
            problems.append("USE_INMEMORY_DB must be false in production")
        if self.USE_FAKE_REDIS:
            problems.append("USE_FAKE_REDIS must be false in production")
        if self.STORAGE_DRIVER != "s3":
            problems.append("STORAGE_DRIVER must be 's3' in production")
        else:
            if not self.S3_BUCKET or self.S3_BUCKET == "eedi-lms-private":
                problems.append("S3_BUCKET must be set to your active S3 bucket name in production")
            if bool(self.AWS_ACCESS_KEY_ID) != bool(self.AWS_SECRET_ACCESS_KEY):
                problems.append("Both AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY must be set if using static credentials")
            if self.S3_ENDPOINT_URL and not (self.AWS_ACCESS_KEY_ID and self.AWS_SECRET_ACCESS_KEY):
                problems.append(
                    "S3_ENDPOINT_URL (e.g. Cloudflare R2) needs AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY"
                )
        if self.ALLOW_DEV_ENDPOINTS:
            problems.append("ALLOW_DEV_ENDPOINTS must be false in production")
        if not self.COOKIE_SECURE:
            problems.append("COOKIE_SECURE must be true in production")
        if "dev-only" in self.JWT_SECRET:
            problems.append("JWT_SECRET is still the development default")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
