from fastapi.testclient import TestClient

from itsumono.app import create_app


def test_health_ok():
    r = TestClient(create_app()).get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True
