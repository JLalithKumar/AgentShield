from datetime import datetime, timedelta
from types import SimpleNamespace
import pytest
from backend.app.services.approver_identity import approver_identity
from backend.app.services.deployment_controller import is_release_approver
from tests.release_approver_helpers import configure_test_approver

EMAIL = "reserved.approver@agentshield.org"


def test_reserved_approver_cannot_self_register(client, monkeypatch):
    monkeypatch.setenv("AGENTSHIELD_RELEASE_APPROVERS", EMAIL)
    resp = client.post("/api/auth/register", json={"full_name": "Reserved Account", "email": EMAIL.upper(), "password": "StrongPassword123!"})
    assert resp.status_code == 403, resp.text


def test_email_only_account_has_no_release_authority(client, db, monkeypatch):
    from backend.app.database.models import User
    monkeypatch.delenv("AGENTSHIELD_RELEASE_APPROVERS", raising=False)
    monkeypatch.delenv("AGENTSHIELD_RELEASE_APPROVER_IDENTITIES", raising=False)
    response = client.post("/api/auth/register", json={"full_name": "Ordinary Account", "email": EMAIL, "password": "StrongPassword123!"})
    assert response.status_code == 201, response.text
    user = db.query(User).filter(User.email == EMAIL).one()
    monkeypatch.setenv("AGENTSHIELD_RELEASE_APPROVERS", EMAIL)
    assert not is_release_approver(user)
    response = client.post("/api/deployments", json={"agent_id": "banking-assistant", "candidate_version_id": "missing", "execution_mode": "live_single"}, headers={"X-CSRF-Token": client.cookies.get("agentshield_csrf", "")})
    assert response.status_code == 403, response.text


def test_explicit_admin_binding_allows_verified_account(db, monkeypatch):
    user = configure_test_approver(db, monkeypatch, EMAIL)
    assert is_release_approver(user)
    monkeypatch.delenv("AGENTSHIELD_RELEASE_APPROVERS")
    assert not is_release_approver(user)


@pytest.mark.parametrize("field,value", [("id", 99), ("email", "other@agentshield.org"), ("created_at", datetime(2000, 1, 1)), ("password_hash", "changed"), ("is_active", False)])
def test_binding_rejects_changed_account(field, value, monkeypatch):
    values = dict(id=1, email=EMAIL, created_at=datetime(2026, 1, 1), password_hash="synthetic-test-only-hash", is_active=True)
    monkeypatch.setenv("AGENTSHIELD_RELEASE_APPROVERS", EMAIL)
    monkeypatch.setenv("AGENTSHIELD_RELEASE_APPROVER_IDENTITIES", approver_identity(SimpleNamespace(**values)))
    values[field] = value
    assert not is_release_approver(SimpleNamespace(**values))


def test_malformed_identity_config_fails_closed(db, monkeypatch):
    user = configure_test_approver(db, monkeypatch, EMAIL)
    monkeypatch.setenv("AGENTSHIELD_RELEASE_APPROVER_IDENTITIES", approver_identity(user) + ",invalid")
    assert not is_release_approver(user)
