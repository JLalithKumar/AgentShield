import os
from typing import List

class Settings:
    PROJECT_NAME: str = "AgentShield Backend"
    PROJECT_VERSION: str = "1.0.0"
    API_V1_STR: str = "/api"
    
    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./agentshield.db")
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "5"))
    DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW", "10"))
    DB_POOL_RECYCLE: int = int(os.getenv("DB_POOL_RECYCLE", "300"))
    
    # CORS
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
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    GROQ_TIMEOUT_SECONDS: float = float(os.getenv("GROQ_TIMEOUT_SECONDS", "45"))
    LLM_MAX_RETRIES: int = int(os.getenv("LLM_MAX_RETRIES", "3"))

    # SSRF Protection: explicit allowlist of permissible LLM hostnames
    @property
    def LLM_ALLOWED_HOSTS(self) -> List[str]:
        base = ["localhost", "127.0.0.1", "host.docker.internal", "ollama", "api.groq.com"]
        extra = os.getenv("LLM_ALLOWED_HOSTS", "")
        for item in extra.split(","):
            h = item.strip().lower()
            if h and h not in base:
                base.append(h)
        return base

    # Evaluation Orchestration & Release Governance
    EVALUATION_MAX_CONCURRENCY: int = int(os.getenv("EVALUATION_MAX_CONCURRENCY", "2"))
    EVALUATION_JOB_TIMEOUT_SECONDS: int = int(os.getenv("EVALUATION_JOB_TIMEOUT_SECONDS", "300"))
    AGENT_DEFAULT_ENVIRONMENT: str = os.getenv("AGENT_DEFAULT_ENVIRONMENT", "sandbox")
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
    # When deployed to Render or production HTTPS, default COOKIE_SECURE to True automatically
    COOKIE_SECURE: bool = os.getenv("COOKIE_SECURE", "true" if (os.getenv("RENDER") or os.getenv("RENDER_EXTERNAL_URL")) else "false").lower() == "true"
    COOKIE_SAMESITE: str = os.getenv("COOKIE_SAMESITE", "lax")

    # Brute-force & Abuse Rate Limiting (Serverless & Persistent)
    RATE_LIMIT_LOGIN_MAX: int = int(os.getenv("RATE_LIMIT_LOGIN_MAX", "10"))
    RATE_LIMIT_LOGIN_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_LOGIN_WINDOW_SECONDS", "60"))
    RATE_LIMIT_REGISTER_MAX: int = int(os.getenv("RATE_LIMIT_REGISTER_MAX", "5"))
    RATE_LIMIT_REGISTER_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_REGISTER_WINDOW_SECONDS", "60"))
    RATE_LIMIT_EVALUATIONS_MAX: int = int(os.getenv("RATE_LIMIT_EVALUATIONS_MAX", "30"))
    RATE_LIMIT_EVALUATIONS_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_EVALUATIONS_WINDOW_SECONDS", "60"))
    RATE_LIMIT_CHAT_MAX: int = int(os.getenv("RATE_LIMIT_CHAT_MAX", "60"))
    RATE_LIMIT_CHAT_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_CHAT_WINDOW_SECONDS", "60"))

settings = Settings()
