def test_root_health_endpoint(client):
    """Requirement 1: Health endpoint check at /health with DB awareness."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["readiness"] == "ready"
    assert data["database"] == "connected"
    assert "AgentShield" in data["service"]


def test_api_health_endpoint(client):
    """Requirement 1: Health endpoint check at /api/health with DB awareness."""
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["readiness"] == "ready"
    assert data["database"] == "connected"


def test_ready_and_live_endpoints(client):
    ready_resp = client.get("/api/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.json()["readiness"] == "ready"

    live_resp = client.get("/live")
    assert live_resp.status_code == 200
    assert live_resp.json()["status"] == "alive"


def test_health_returns_503_when_database_unavailable(client, monkeypatch):
    from backend.app.api import health as health_mod

    monkeypatch.setattr(health_mod, "check_database_readiness", lambda _db=None: (False, "postgresql", "unavailable"))
    resp = client.get("/api/health")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "unhealthy"
    assert body["readiness"] == "not_ready"
    assert body["database"] == "unavailable"
