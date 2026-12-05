import ipaddress
import logging
import os
from pathlib import Path
from typing import List, Optional
from urllib.parse import parse_qs, urlparse

logger = logging.getLogger(__name__)

_CLOUD_ENV_NAMES = {"staging", "production", "prod", "aws"}
_GOVERNANCE_ENVS = {"sandbox", "staging", "production"}


def is_cloud_environment() -> bool:
    """Return True when executing in a managed cloud / staging / production environment."""
    app_env = (os.getenv("APP_ENV") or os.getenv("AGENTSHIELD_ENV") or "").strip().lower()
    if app_env in _CLOUD_ENV_NAMES:
        return True
    if any(
        os.getenv(var)
        for var in (
            "AWS_EXECUTION_ENV",
            "ECS_CONTAINER_METADATA_URI",
            "ECS_CONTAINER_METADATA_URI_V4",
            "RENDER",
            "RENDER_EXTERNAL_URL",
        )
    ):
        return True
    if os.getenv("AGENTSHIELD_REQUIRE_STABLE_RECEIPT_SECRET", "").strip().lower() == "true":
        return True
    return False


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    PROJECT_NAME: str = "AgentShield Backend"
    PROJECT_VERSION: str = "1.0.0"
    API_V1_STR: str = "/api"
    APP_ENV: str = (os.getenv("APP_ENV") or os.getenv("AGENTSHIELD_ENV") or "local").strip().lower()

    # Database & RDS PostgreSQL TLS
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./agentshield.db")
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "5"))
    DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW", "10"))
    DB_POOL_RECYCLE: int = int(os.getenv("DB_POOL_RECYCLE", "300"))
    DB_CONNECT_TIMEOUT: int = int(os.getenv("DB_CONNECT_TIMEOUT", "10"))
    DB_SSL_MODE: str = os.getenv("DB_SSL_MODE", "").strip()
    DB_SSL_ROOT_CERT: str = os.getenv("DB_SSL_ROOT_CERT", os.getenv("PGSSLROOTCERT", "")).strip()

    # CORS
    CORS_ORIGIN_REGEX: Optional[str] = os.getenv(
        "CORS_ORIGIN_REGEX",
        r"^https:\/\/.*\.onrender\.com$",
    ).strip() or None

    @property
    def CORS_ORIGINS(self) -> List[str]:
        base = [
            "http://localhost:5173",
            "http://localhost:3000",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:3000",
            "http://localhost:8000",
        ]
        extra = os.getenv("CORS_ORIGINS", "")
        if extra:
            for item in extra.split(","):
                item = item.strip()
                if item and item not in base:
                    base.append(item)
        return base

    # Reverse Proxy / CloudFront + ALB Header Trust
    @property
    def TRUST_PROXY_HEADERS(self) -> bool:
        return _env_bool("TRUST_PROXY_HEADERS", is_cloud_environment())

    @property
    def TRUSTED_PROXY_HOSTS(self) -> str:
        return os.getenv("TRUSTED_PROXY_HOSTS", "127.0.0.1,::1").strip()

    def get_trusted_proxy_hosts(self) -> List[str]:
        """Parse explicit trusted proxy IPs/CIDRs; rejects wildcards."""
        raw = self.TRUSTED_PROXY_HOSTS
        if not raw:
            return []
        return [item.strip() for item in raw.split(",") if item.strip()]

    # Execution & Live AI Runtime
    DEFAULT_TIMEOUT_SECONDS: int = int(os.getenv("DEFAULT_TIMEOUT_SECONDS", "90"))
    ENABLE_LIVE_LLM: bool = os.getenv(
        "AGENTSHIELD_LIVE_LLM", os.getenv("ENABLE_LIVE_LLM", "false")
    ).lower() == "true"

    # Provider Configuration (Credentials remain strictly server-side)
    LLM_DEFAULT_PROVIDER: str = os.getenv("LLM_DEFAULT_PROVIDER", "ollama")
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    OLLAMA_TIMEOUT_SECONDS: float = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "90"))
    OLLAMA_NUM_CTX: int = int(os.getenv("OLLAMA_NUM_CTX", "4096"))
    OLLAMA_KEEP_ALIVE: str = os.getenv("OLLAMA_KEEP_ALIVE", "15m")

    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_BASE_URL: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    GROQ_TIMEOUT_SECONDS: float = float(os.getenv("GROQ_TIMEOUT_SECONDS", "45"))
    GROQ_REASONING_EFFORT: str = os.getenv("GROQ_REASONING_EFFORT", "low").strip().lower()
    GROQ_MIN_REASONING_TOKENS: int = int(os.getenv("GROQ_MIN_REASONING_TOKENS", "1024"))

    CEREBRAS_API_KEY: str = os.getenv("CEREBRAS_API_KEY", "")
    CEREBRAS_BASE_URL: str = os.getenv("CEREBRAS_BASE_URL", "https://api.cerebras.ai/v1")
    CEREBRAS_MODEL: str = os.getenv("CEREBRAS_MODEL", "qwen-3.8-27b")
    CEREBRAS_TIMEOUT_SECONDS: float = float(os.getenv("CEREBRAS_TIMEOUT_SECONDS", "45"))
    LLM_MAX_RETRIES: int = int(os.getenv("LLM_MAX_RETRIES", "4"))

    # SSRF Protection: explicit allowlist of permissible LLM hostnames
    @property
    def LLM_ALLOWED_HOSTS(self) -> List[str]:
        base = ["localhost", "127.0.0.1", "host.docker.internal", "ollama", "api.groq.com", "api.cerebras.ai"]
        extra = os.getenv("LLM_ALLOWED_HOSTS", "")
        for item in extra.split(","):
            h = item.strip().lower()
            if h and h not in base:
                base.append(h)
        return base

    # Evaluation Orchestration & Release Governance
    EVALUATION_MAX_CONCURRENCY: int = int(os.getenv("EVALUATION_MAX_CONCURRENCY", "2"))
    EVALUATION_JOB_TIMEOUT_SECONDS: int = int(os.getenv("EVALUATION_JOB_TIMEOUT_SECONDS", "300"))
    EVALUATION_FULL_JOB_TIMEOUT_SECONDS: int = int(os.getenv("EVALUATION_FULL_JOB_TIMEOUT_SECONDS", "600"))

    @property
    def AGENT_DEFAULT_ENVIRONMENT(self) -> str:
        raw = (os.getenv("AGENT_DEFAULT_ENVIRONMENT") or "").strip().lower()
        if raw:
            if raw not in _GOVERNANCE_ENVS:
                raise ValueError(
                    f"Invalid AGENT_DEFAULT_ENVIRONMENT {raw!r}; expected one of {sorted(_GOVERNANCE_ENVS)}."
                )
            return raw
        app_env = (os.getenv("APP_ENV") or os.getenv("AGENTSHIELD_ENV") or "").strip().lower()
        if app_env in {"staging", "production"}:
            return app_env
        return "sandbox"

    APPROVAL_MAX_AGE_SECONDS: int = int(os.getenv("AGENTSHIELD_APPROVAL_MAX_AGE_SECONDS", "86400"))
    # Protected system agents unconditionally enforce approver authorization; legacy flag cannot disable it.
    REQUIRE_SYSTEM_APPROVER: bool = True

    @property
    def RELEASE_APPROVER_EMAILS(self) -> List[str]:
        raw = os.getenv("AGENTSHIELD_RELEASE_APPROVERS", "")
        return [item.strip().lower() for item in raw.split(",") if item.strip()]

    # Authentication & Session Security
    SESSION_COOKIE_NAME: str = "agentshield_session"
    CSRF_COOKIE_NAME: str = "agentshield_csrf"
    SESSION_MAX_AGE_SECONDS: int = 60 * 60 * 24 * 7  # 7 days

    # Default COOKIE_SECURE to True automatically when deployed on AWS / Render / staging / production
    @property
    def COOKIE_SECURE(self) -> bool:
        return _env_bool("COOKIE_SECURE", is_cloud_environment())

    COOKIE_SAMESITE: str = os.getenv("COOKIE_SAMESITE", "lax")

    # Brute-force & Abuse Rate Limiting
    RATE_LIMIT_LOGIN_MAX: int = int(os.getenv("RATE_LIMIT_LOGIN_MAX", "10"))
    RATE_LIMIT_LOGIN_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_LOGIN_WINDOW_SECONDS", "60"))
    RATE_LIMIT_REGISTER_MAX: int = int(os.getenv("RATE_LIMIT_REGISTER_MAX", "5"))
    RATE_LIMIT_REGISTER_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_REGISTER_WINDOW_SECONDS", "60"))
    RATE_LIMIT_EVALUATIONS_MAX: int = int(os.getenv("RATE_LIMIT_EVALUATIONS_MAX", "30"))
    RATE_LIMIT_EVALUATIONS_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_EVALUATIONS_WINDOW_SECONDS", "60"))
    RATE_LIMIT_CHAT_MAX: int = int(os.getenv("RATE_LIMIT_CHAT_MAX", "60"))
    RATE_LIMIT_CHAT_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_CHAT_WINDOW_SECONDS", "60"))

    def validate_cloud_configuration(self) -> None:
        """Verify mandatory cloud security prerequisites fail closed in managed environments."""
        if not is_cloud_environment():
            return
        from backend.app.services.hashing import require_stable_receipt_signing_secret

        require_stable_receipt_signing_secret()

        default_env = self.AGENT_DEFAULT_ENVIRONMENT
        app_env = (os.getenv("APP_ENV") or os.getenv("AGENTSHIELD_ENV") or self.APP_ENV or "").strip().lower()
        if app_env in {"staging", "production"} and default_env != app_env:
            raise RuntimeError(
                f"Governance environment mismatch: APP_ENV='{app_env}' requires "
                f"AGENT_DEFAULT_ENVIRONMENT='{app_env}', got '{default_env}'."
            )

        if self.TRUST_PROXY_HEADERS:
            hosts = self.get_trusted_proxy_hosts()
            if not hosts or any(h == "*" for h in hosts):
                raise RuntimeError(
                    "TRUSTED_PROXY_HOSTS must specify explicit proxy IPs or CIDRs in cloud environments; "
                    "'*' wildcard trust is prohibited."
                )
            for entry in hosts:
                try:
                    ipaddress.ip_network(entry, strict=False)
                except ValueError as exc:
                    raise RuntimeError(
                        f"TRUSTED_PROXY_HOSTS contains invalid IP/CIDR entry {entry!r}: {exc}"
                    ) from exc

        db_url = (os.getenv("DATABASE_URL") or self.DATABASE_URL or "").strip()
        if db_url and not db_url.startswith("sqlite"):
            parsed = urlparse(db_url)
            qparams = parse_qs(parsed.query)
            sslmode = ((qparams.get("sslmode") or [""])[0] or os.getenv("DB_SSL_MODE") or self.DB_SSL_MODE or "").strip().lower()
            is_rds_or_ecs = (
                ".rds.amazonaws.com" in (parsed.hostname or "").lower()
                or bool(os.getenv("ECS_CONTAINER_METADATA_URI") or os.getenv("ECS_CONTAINER_METADATA_URI_V4"))
            )
            if is_rds_or_ecs and sslmode != "verify-full":
                raise RuntimeError(
                    f"AWS RDS PostgreSQL requires sslmode='verify-full' TLS verification; got {sslmode or 'unset'!r}."
                )
            if sslmode in {"verify-ca", "verify-full"}:
                sslrootcert = (
                    (qparams.get("sslrootcert") or [""])[0]
                    or os.getenv("DB_SSL_ROOT_CERT")
                    or os.getenv("PGSSLROOTCERT")
                    or self.DB_SSL_ROOT_CERT
                ).strip()
                candidates = (
                    [sslrootcert] if sslrootcert else ["/etc/ssl/certs/rds-global-bundle.pem", "/app/certs/rds-global-bundle.pem"]
                )
                if not any(c and Path(c).is_file() for c in candidates):
                    raise RuntimeError(
                        f"PostgreSQL TLS mode '{sslmode}' requires a readable RDS CA bundle at {candidates}."
                    )

        approvers = self.RELEASE_APPROVER_EMAILS
        ident_raw = os.getenv("AGENTSHIELD_RELEASE_APPROVER_IDENTITIES", "").strip()
        if approvers and not ident_raw:
            logger.warning(
                "AGENTSHIELD_RELEASE_APPROVERS configured without bound AGENTSHIELD_RELEASE_APPROVER_IDENTITIES; "
                "all privileged promotions remain fail-closed until bound."
            )


settings = Settings()
