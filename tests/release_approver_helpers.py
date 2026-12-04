"""Explicit test-only administrator provisioning, not an authorization mock."""
from backend.app.core.security import hash_password
from backend.app.database.models import User
from backend.app.services.approver_identity import approver_identity


def configure_test_approver(db, monkeypatch, email):
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        user = User(full_name="Test Release Approver", email=email,
                    password_hash=hash_password("StrongPassword123!"), is_active=True)
        db.add(user)
        db.commit()
        db.refresh(user)
    fingerprint = approver_identity(user)
    assert fingerprint
    monkeypatch.setenv("AGENTSHIELD_RELEASE_APPROVERS", email)
    monkeypatch.setenv("AGENTSHIELD_RELEASE_APPROVER_IDENTITIES", fingerprint)
    return user
