import logging
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

# Handle SQLite vs PostgreSQL / Neon settings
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

if db_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False
else:
    # Serverless PostgreSQL / Neon configuration
    engine_kwargs.update({
        "pool_size": int(settings.DB_POOL_SIZE),
        "max_overflow": int(settings.DB_MAX_OVERFLOW),
        "pool_recycle": int(settings.DB_POOL_RECYCLE),
        "pool_timeout": 30,
    })
    if "sslmode" not in db_url.lower():
        connect_args["sslmode"] = "require"

engine = create_engine(
    db_url,
    connect_args=connect_args,
    **engine_kwargs
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

_db_initialized = False

# Idempotent column additions for upgrading existing SQLite / PostgreSQL schemas safely
_MIGRATION_COLUMNS = {
    "evaluation_runs": [
        ("user_id", "INTEGER"),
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
}


def sync_schema_migrations(target_engine) -> None:
    """Create missing tables and safely add new columns to existing schemas."""
    from backend.app.database import models  # noqa: F401
    Base.metadata.create_all(bind=target_engine)

    try:
        inspector = inspect(target_engine)
        existing_tables = set(inspector.get_table_names())
        with target_engine.connect() as conn:
            for table_name, cols_spec in _MIGRATION_COLUMNS.items():
                if table_name not in existing_tables:
                    continue
                existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
                for col_name, col_ddl in cols_spec:
                    if col_name not in existing_cols:
                        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))
            conn.commit()
    except Exception as exc:
        logger.warning(f"Database schema inspection/migration warning: {exc}")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(force: bool = False):
    """
    Idempotent database schema initialization and safe forward migration.
    """
    global _db_initialized
    if _db_initialized and not force:
        return

    sync_schema_migrations(engine)

    try:
        from backend.app.services.seed_service import ensure_default_agent_seeded
        db = SessionLocal()
        try:
            ensure_default_agent_seeded(db)
        finally:
            db.close()
    except Exception as exc:
        logger.warning(f"Default agent seeding skipped/deferred: {exc}")

    _db_initialized = True
