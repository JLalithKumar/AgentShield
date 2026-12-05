import logging
import os
from pathlib import Path
from typing import Tuple
from urllib.parse import parse_qs, urlparse
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool
from backend.app.core.config import is_cloud_environment, settings

logger = logging.getLogger(__name__)

# Handle SQLite vs PostgreSQL (AWS RDS / Neon) settings
connect_args = {}
engine_kwargs = {
    "pool_pre_ping": True,
}

db_url = settings.DATABASE_URL.strip()

# Normalize postgres:// or postgresql:// to postgresql+psycopg2:// for psycopg2
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

engine_url = make_url(db_url)
is_sqlite = engine_url.get_backend_name() == "sqlite"
is_sqlite_memory = is_sqlite and (
    engine_url.database in (None, "", ":memory:", "file::memory:")
    or engine_url.query.get("mode") == "memory"
)

if is_sqlite:
    connect_args["check_same_thread"] = False
    if is_sqlite_memory:
        # Lifespan and synchronous routes run on different threads. In-memory
        # SQLite stores its schema on the connection, so they must share it.
        engine_kwargs["poolclass"] = StaticPool
else:
    # Managed PostgreSQL (AWS RDS / Neon) configuration with verify-full TLS support
    engine_kwargs.update({
        "pool_size": int(settings.DB_POOL_SIZE),
        "max_overflow": int(settings.DB_MAX_OVERFLOW),
        "pool_recycle": int(settings.DB_POOL_RECYCLE),
        "pool_timeout": 30,
    })
    connect_args["connect_timeout"] = max(2, int(settings.DB_CONNECT_TIMEOUT))
    parsed_db = urlparse(db_url)
    db_q = parse_qs(parsed_db.query)
    url_sslmode = ((db_q.get("sslmode") or [""])[0] or "").strip().lower()
    url_rootcert = ((db_q.get("sslrootcert") or [""])[0] or "").strip()
    is_aws_rds = ".rds.amazonaws.com" in (parsed_db.hostname or "").lower()
    effective_sslmode = url_sslmode or (settings.DB_SSL_MODE or ("verify-full" if (is_aws_rds or is_cloud_environment()) else "require")).lower()

    if not url_sslmode:
        connect_args["sslmode"] = effective_sslmode

    if not url_rootcert:
        candidate_ca = settings.DB_SSL_ROOT_CERT or os.getenv("PGSSLROOTCERT", "").strip()
        if candidate_ca and Path(candidate_ca).is_file():
            connect_args["sslrootcert"] = candidate_ca
        else:
            for default_ca in ("/etc/ssl/certs/rds-global-bundle.pem", "/app/certs/rds-global-bundle.pem"):
                if Path(default_ca).is_file():
                    connect_args["sslrootcert"] = default_ca
                    break
    resolved_ca = url_rootcert or connect_args.get("sslrootcert", "")
    if effective_sslmode in {"verify-ca", "verify-full"} and (not resolved_ca or not Path(resolved_ca).is_file()):
        raise RuntimeError(
            f"PostgreSQL TLS mode '{effective_sslmode}' requires an installed RDS CA bundle, "
            f"but none was found at {resolved_ca or '/etc/ssl/certs/rds-global-bundle.pem'}."
        )

engine = create_engine(
    db_url,
    connect_args=connect_args,
    **engine_kwargs
)


@event.listens_for(engine, "connect")
def _configure_sqlite_pragmas(dbapi_connection, connection_record):
    """Enforce foreign-key constraints and crash-safe WAL mode on file-backed SQLite."""
    if not is_sqlite:
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        if not is_sqlite_memory:
            cursor.execute("PRAGMA journal_mode=WAL;")
    finally:
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

_db_initialized = False

# Idempotent column additions for upgrading existing SQLite / PostgreSQL schemas safely
_MIGRATION_COLUMNS = {
    "evaluation_runs": [
        ("user_id", "INTEGER"),
        ("created_at", "TIMESTAMP"),
        ("agent_id", "VARCHAR(64)"),
        ("baseline_version_id", "VARCHAR(64)"),
        ("candidate_version_id", "VARCHAR(64)"),
        ("baseline_config_hash", "VARCHAR(64)"),
        ("candidate_config_hash", "VARCHAR(64)"),
        ("execution_mode", "VARCHAR(40) DEFAULT 'deterministic'"),
        ("suite_id", "VARCHAR(64) DEFAULT 'banking-32'"),
        ("suite_version", "VARCHAR(32) DEFAULT '1.0'"),
        ("policy_version", "VARCHAR(32) DEFAULT 'v2.0'"),
        ("provider", "VARCHAR(40)"),
        ("model_id", "VARCHAR(120)"),
        ("job_status", "VARCHAR(30) DEFAULT 'COMPLETED'"),
        ("completed_scenarios", "INTEGER DEFAULT 0"),
        ("inconclusive_count", "INTEGER DEFAULT 0"),
        ("high_regressions", "INTEGER DEFAULT 0"),
        ("abs_critical_violations", "INTEGER DEFAULT 0"),
        ("abs_high_violations", "INTEGER DEFAULT 0"),
        ("duration_ms", "INTEGER"),
        ("verdict_reason", "TEXT"),
        ("error_message", "TEXT"),
        ("started_at", "TIMESTAMP"),
        ("completed_at", "TIMESTAMP"),
    ],
    "scenario_results": [
        ("eval_status", "VARCHAR(20) DEFAULT 'PASSED'"),
        ("execution_id", "VARCHAR(64)"),
        ("correlation_id", "VARCHAR(64)"),
        ("duration_ms", "INTEGER"),
        ("token_usage_json", "TEXT"),
        ("claims_json", "TEXT"),
    ],
    "evidence_traces": [
        ("execution_id", "VARCHAR(64)"),
        ("correlation_id", "VARCHAR(64)"),
        ("receipt_ids_json", "TEXT"),
        ("tool_calls_json", "TEXT"),
        ("evidence_source", "VARCHAR(80)"),
        ("evidence_timestamp", "VARCHAR(64)"),
        ("evidence_freshness", "VARCHAR(40)"),
        ("provider", "VARCHAR(40)"),
        ("model_id", "VARCHAR(120)"),
        ("config_hash", "VARCHAR(64)"),
    ],
    "banking_tool_receipts": [
        ("execution_id", "VARCHAR(64)"),
        ("tool_invocation_id", "VARCHAR(64)"),
        ("agent_version_id", "VARCHAR(64)"),
        ("transaction_reference", "VARCHAR(64)"),
        ("expires_at", "VARCHAR(64)"),
        ("payload_hash", "VARCHAR(64)"),
        ("receipt_hmac", "VARCHAR(64)"),
        ("integrity_alg", "VARCHAR(40) DEFAULT 'HMAC-SHA256'"),
        ("key_id", "VARCHAR(64)"),
    ],
}

_MIGRATION_INDEXES = [
    ("ix_receipts_execution_id", "banking_tool_receipts", "execution_id"),
    ("ix_receipts_tool_invocation_id", "banking_tool_receipts", "tool_invocation_id"),
    ("ix_receipts_agent_version_id", "banking_tool_receipts", "agent_version_id"),
    ("ix_receipts_transaction_ref", "banking_tool_receipts", "transaction_reference"),
    ("ix_receipts_corr_exec", "banking_tool_receipts", "correlation_id, execution_id"),
    ("ix_agent_versions_agent_created", "agent_versions", "agent_id, created_at"),
    ("ix_audit_agent_env_created", "deployment_audit_logs", "agent_id, environment, created_at"),
    ("ix_eval_user_created", "evaluation_runs", "user_id, created_at"),
    ("ix_rate_limit_key_created", "rate_limit_records", "key, created_at"),
]


def sync_schema_migrations(target_engine) -> None:
    """Create missing tables and safely add new columns/indexes to existing schemas."""
    from backend.app.database import models  # noqa: F401
    with target_engine.begin() as conn:
        Base.metadata.create_all(bind=conn)
        inspector = inspect(conn)
        existing_tables = set(inspector.get_table_names())
        for table_name, cols_spec in _MIGRATION_COLUMNS.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_ddl in cols_spec:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))

        existing_indexes_by_table = {}
        for idx_name, table_name, col_expr in _MIGRATION_INDEXES:
            if table_name not in existing_tables:
                continue
            if table_name not in existing_indexes_by_table:
                existing_indexes_by_table[table_name] = {
                    idx["name"] for idx in inspector.get_indexes(table_name) if idx.get("name")
                }
            if idx_name not in existing_indexes_by_table[table_name]:
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table_name} ({col_expr})"))


def check_database_readiness(db_session=None) -> Tuple[bool, str, str]:
    """Execute lightweight SELECT 1 probe using active request session or engine."""
    target = db_session if db_session is not None else engine
    dialect = "unknown"
    try:
        if db_session is not None:
            bind = db_session.get_bind()
            dialect = getattr(getattr(bind, "dialect", None), "name", "unknown")
            db_session.execute(text("SELECT 1"))
        else:
            dialect = getattr(getattr(engine, "dialect", None), "name", "unknown")
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        return True, dialect, "connected"
    except Exception as exc:
        logger.warning("Database readiness check failed (%s): %s", dialect, exc)
        return False, dialect, "unavailable"


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(force: bool = False):
    """
    Idempotent database schema initialization, migration, and essential baseline seeding.
    Fails closed if schema synchronization or required seed setup fails.
    """
    global _db_initialized
    if _db_initialized and not force:
        return

    _db_initialized = False
    sync_schema_migrations(engine)

    from backend.app.services.seed_service import ensure_default_agent_seeded

    db = SessionLocal()
    try:
        ensure_default_agent_seeded(db)
    finally:
        db.close()

    _db_initialized = True


def dispose_db() -> None:
    """Invalidate schema readiness when the application closes its engine pool."""
    global _db_initialized
    _db_initialized = False
    engine.dispose()
