"""
AgentShield — Neon Serverless PostgreSQL & SQLite Initialization Script
Usage:
    python scripts/init_neon_db.py [DATABASE_URL] [--seed]

Features:
- Idempotent schema initialization for Neon PostgreSQL (SSL/TLS) and SQLite.
- Never logs or exposes database credentials.
- Creates and verifies all 13 relational tables:
    1.  users
    2.  auth_sessions
    3.  agents
    4.  agent_versions
    5.  deployments
    6.  deployment_requests
    7.  deployment_audit_logs
    8.  banking_tool_receipts
    9.  agent_executions
    10. evaluation_runs
    11. scenario_results
    12. evidence_traces
    13. rate_limit_records
- Verifies required columns, foreign keys, and indexes safely without altering Round 2 production data.
"""
import os
import sys
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

# Add project root to path
repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from backend.app.database import models  # noqa: F401 - register all ORM models
from backend.app.database.session import sync_schema_migrations

EXPECTED_TABLES = [
    "users",
    "auth_sessions",
    "agents",
    "agent_versions",
    "deployments",
    "deployment_requests",
    "deployment_audit_logs",
    "banking_tool_receipts",
    "agent_executions",
    "evaluation_runs",
    "scenario_results",
    "evidence_traces",
    "rate_limit_records",
]

REQUIRED_COLUMNS_CHECK = {
    "agent_versions": {"version_id", "agent_id", "config_hash", "system_prompt", "provider", "model_id", "enabled_tools_json"},
    "deployments": {"deployment_id", "agent_id", "environment", "active_version_id", "active_config_hash", "approved_evaluation_id"},
    "banking_tool_receipts": {
        "receipt_id",
        "correlation_id",
        "execution_id",
        "tool_invocation_id",
        "agent_version_id",
        "transaction_reference",
        "payload_hash",
        "receipt_hmac",
        "result_timestamp",
    },
    "agent_executions": {"execution_id", "correlation_id", "version_id", "config_hash", "receipt_ids_json"},
}


def mask_database_url(raw_url: str) -> str:
    """Safely mask credentials in any SQLAlchemy URL, including passwords containing '@'."""
    try:
        parts = urlsplit(raw_url)
        if "@" not in parts.netloc:
            return raw_url
        _, host_port = parts.netloc.rsplit("@", 1)
        return urlunsplit((parts.scheme, f"***:***@{host_port}", parts.path, parts.query, ""))
    except Exception:
        return "<masked-database-url>"


def init_neon_database(database_url: Optional[str] = None, *, seed: bool = False) -> bool:
    target_url = database_url or os.getenv("DATABASE_URL")

    if not target_url:
        print("[ERROR] No DATABASE_URL provided.")
        print("Please provide a Neon connection string as an argument or set DATABASE_URL.")
        print('Example: python scripts/init_neon_db.py "postgresql://<username>:<password>@<neon-host>/<database>?sslmode=require"')
        return False

    target_url = target_url.strip()
    if target_url.startswith("postgres://"):
        target_url = target_url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif target_url.startswith("postgresql://"):
        target_url = target_url.replace("postgresql://", "postgresql+psycopg2://", 1)

    connect_args = {}
    if target_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    elif "sslmode" not in target_url.lower():
        connect_args["sslmode"] = "require"

    print("\n=======================================================")
    print("AgentShield — Neon PostgreSQL Schema Provisioning")
    print("=======================================================")
    print(f"Target Database : {mask_database_url(target_url)}")

    start_time = time.time()
    try:
        engine = create_engine(
            target_url,
            connect_args=connect_args,
            pool_pre_ping=True,
        )
        with engine.connect() as conn:
            if target_url.startswith("sqlite"):
                conn.execute(text("PRAGMA foreign_keys=ON;"))
                result = conn.execute(text("SELECT sqlite_version();")).scalar()
                db_kind = "SQLite"
            else:
                result = conn.execute(text("SELECT version();")).scalar()
                db_kind = "PostgreSQL"
            latency = (time.time() - start_time) * 1000
            print(f"[SUCCESS] Connected in {latency:.1f}ms")
            print(f"{db_kind} Version: {str(result)[:60]}...")
    except Exception as exc:
        print(f"[FAILED] Could not connect to database: {exc}")
        return False

    print("\nApplying idempotent schema migrations (create_all + column/index sync)...")
    sync_schema_migrations(engine)

    if seed:
        from backend.app.services.seed_service import ensure_default_agent_seeded

        SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = SessionFactory()
        try:
            ensure_default_agent_seeded(db)
            print("[INFO] Idempotent default baseline seed verified.")
        finally:
            db.close()

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    print("\nDatabase Schema Verification:")
    all_ok = True
    for tbl in EXPECTED_TABLES:
        if tbl in existing_tables:
            cols = {c["name"] for c in inspector.get_columns(tbl)}
            missing_req = REQUIRED_COLUMNS_CHECK.get(tbl, set()) - cols
            idx_count = len(inspector.get_indexes(tbl))
            fk_count = len(inspector.get_foreign_keys(tbl))
            if missing_req:
                print(f"  [!] {tbl.ljust(22)} MISSING COLUMNS: {sorted(missing_req)}")
                all_ok = False
            else:
                print(f"  [OK] {tbl.ljust(22)} ({len(cols)} cols, {fk_count} FKs, {idx_count} indexes)")
        else:
            print(f"  [X] {tbl.ljust(22)} MISSING TABLE!")
            all_ok = False

    engine.dispose()

    if all_ok:
        print("\n[SUCCESS] Database schema is completely initialized and verified!")
        return True
    print("\n[WARNING] Schema verification detected missing tables or columns.")
    return False


if __name__ == "__main__":
    cli_args = [a for a in sys.argv[1:] if a != "--seed"]
    should_seed = "--seed" in sys.argv[1:]
    url_arg = cli_args[0] if cli_args else None
    success = init_neon_database(url_arg, seed=should_seed)
    sys.exit(0 if success else 1)
