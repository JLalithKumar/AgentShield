"""Server-controlled release approver binding; never infer authority from email alone."""
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from backend.app.core.config import settings


def approver_identity(user):
    """Bind the persistent account identity and current password credential version."""
    uid = getattr(user, "id", None)
    email = str(getattr(user, "email", "") or "").strip().lower()
    created = getattr(user, "created_at", None)
    password_hash = getattr(user, "password_hash", None)
    if type(uid) is not int or uid <= 0 or not email or not isinstance(created, datetime) or not password_hash:
        return None
    if created.tzinfo is not None:
        created = created.astimezone(timezone.utc).replace(tzinfo=None)
    payload = json.dumps(["agentshield-release-approver-v1", uid, email, created.isoformat(timespec="microseconds"), password_hash], separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def is_bound_release_approver(user):
    if not user or not getattr(user, "is_active", False):
        return False
    email = str(getattr(user, "email", "") or "").strip().lower()
    if email not in settings.RELEASE_APPROVER_EMAILS:
        return False
    raw = os.getenv("AGENTSHIELD_RELEASE_APPROVER_IDENTITIES", "")
    entries = [entry.strip().lower() for entry in raw.split(",") if entry.strip()]
    if not entries or any(not re.fullmatch(r"[0-9a-f]{64}", entry) for entry in entries):
        return False
    identity = approver_identity(user)
    return identity is not None and identity in entries
