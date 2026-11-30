import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from app.db import session
from app.main import app


def test_health():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_readiness_executes_query(monkeypatch):
    engine = create_engine("sqlite://")
    try:
        monkeypatch.setattr(session, "get_engine", lambda: engine)
        response = TestClient(app).get("/health/db")
    finally:
        engine.dispose()
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"


def test_mysql_engine_has_bounded_pool_and_io(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import patch

    session.get_engine.cache_clear()
    settings = SimpleNamespace(database_url=SimpleNamespace(
        get_secret_value=lambda: "mysql+pymysql://user:fake@localhost:3306/test"
    ))
    with patch("app.db.session.create_engine") as create, patch(
        "app.db.session.get_settings", return_value=settings
    ):
        session.get_engine()
    options = create.call_args.kwargs
    assert options["pool_pre_ping"] is True
    assert options["pool_recycle"] == 1800
    assert options["pool_timeout"] == 5
    assert options["connect_args"] == {
        "connect_timeout": 5, "read_timeout": 15, "write_timeout": 15,
    }
    session.get_engine.cache_clear()


@pytest.mark.parametrize("failure", [
    ValueError("synthetic invalid configuration"),
    OperationalError(None, None, ConnectionError("synthetic connection failure")),
])
def test_failed_database_readiness_is_safe_and_preserves_liveness(monkeypatch, caplog, failure):
    def unavailable_engine():
        raise failure

    monkeypatch.setattr(session, "get_engine", unavailable_engine)
    client = TestClient(app)
    response = client.get("/health/db")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert response.headers["cache-control"] == "no-store"
    assert "synthetic" not in caplog.text
    assert client.get("/health").json() == {"status": "ok"}
