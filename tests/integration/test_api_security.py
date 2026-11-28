from test_auth import ORIGIN, login, register
from test_document import DOCUMENTS


def test_registration_limit_is_shared_by_normalized_identity(client):
    assert register(client).status_code == 201
    for index in range(4):
        email = "USER@example.test" if index % 2 else " user@example.test "
        assert register(client, email=email).status_code == 409
    blocked = register(client)
    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["retry-after"]) <= 3600
    assert "user@example.test" not in blocked.text


def test_upload_limit_counts_invalid_attempts_without_exposing_identity(client):
    assert register(client).status_code == 201
    assert login(client).status_code == 200
    for _ in range(20):
        response = client.post(DOCUMENTS, data={"title": "Synthetic"},
                               files={"file": ("bad.txt", b"invalid", "text/plain")},
                               headers=ORIGIN)
        assert response.status_code == 415
    blocked = client.post(DOCUMENTS, data={"title": "Synthetic"},
                          files={"file": ("bad.txt", b"invalid", "text/plain")},
                          headers=ORIGIN)
    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["retry-after"]) <= 3600
    assert "user@example.test" not in blocked.text


def test_sensitive_api_responses_have_security_headers(client, monkeypatch):
    assert register(client).status_code == 201
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    monkeypatch.setenv("APP_ENV", "production")
    assert client.get("/health").headers["strict-transport-security"] == "max-age=31536000"
