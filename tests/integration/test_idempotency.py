import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from test_auth import ORIGIN
from test_care import account, sign_in, transition
from test_clinical_record import FIELDS, RECORDS, linked_accounts
from test_document import DOCUMENTS, pdf
from test_pain import PAYLOAD
from test_prescription import ROUTINE, patient_path

from app.core.idempotency import begin, finish
from app.db.session import get_db
from app.main import app
from app.models.idempotency import IdempotencyRecord


@pytest.fixture
def private_storage(tmp_path, monkeypatch):
    directory = tmp_path / "private_uploads"
    monkeypatch.setenv("UPLOAD_DIR", str(directory))
    monkeypatch.setenv("OCR_LANG", "por+eng")
    monkeypatch.setenv("TESSERACT_CMD", str(tmp_path / "missing-tesseract"))
    return directory


def headers(key):
    return {**ORIGIN, "Idempotency-Key": key}


def test_pain_retry_conflict_user_isolation_and_legitimate_duplicate(client):
    account(client, "PATIENT", "first")
    key = str(uuid4())
    path = "/api/v1/me/pain-entries"
    first = client.post(path, json=PAYLOAD, headers=headers(key))
    assert first.status_code == 201
    assert client.post(path, json=PAYLOAD, headers=headers(key)).json() == first.json()
    assert client.post(path, json={**PAYLOAD, "intensity": 6},
                       headers=headers(key)).status_code == 409
    second = client.post(path, json=PAYLOAD, headers=headers(str(uuid4())))
    assert second.status_code == 201 and second.json()["id"] != first.json()["id"]
    account(client, "PATIENT", "second")
    other = client.post(path, json=PAYLOAD, headers=headers(key))
    assert other.status_code == 201 and other.json()["id"] != first.json()["id"]


def test_pain_retry_with_server_timestamp(client):
    account(client, "PATIENT", "timestamp")
    key = str(uuid4())
    payload = {"region": "Synthetic knee", "intensity": 2}
    path = "/api/v1/me/pain-entries"
    first = client.post(path, json=payload, headers=headers(key))
    assert first.status_code == 201
    assert client.post(path, json=payload, headers=headers(key)).json() == first.json()


def test_idempotency_header_is_in_openapi_and_cors(client):
    operation = client.get("/openapi.json").json()["paths"]["/api/v1/me/pain-entries"]["post"]
    header = next(item for item in operation["parameters"]
                  if item["name"].lower() == "idempotency-key")
    string_schema = next(
        option for option in header["schema"]["anyOf"] if option.get("type") == "string"
    )
    assert string_schema["minLength"] == 8
    assert string_schema["maxLength"] == 128
    preflight = client.options("/api/v1/me/pain-entries", headers={
        **ORIGIN, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,idempotency-key",
    })
    assert preflight.status_code == 200
    assert "idempotency-key" in preflight.headers["access-control-allow-headers"].lower()


@pytest.mark.parametrize("key", ["short", "x" * 129, "invalid key"])
def test_invalid_idempotency_keys_are_rejected(client, key):
    account(client, "PATIENT", "invalid-key")
    response = client.post(
        "/api/v1/me/pain-entries", json=PAYLOAD, headers=headers(key),
    )
    assert response.status_code == 422


def test_clinical_prescription_completion_and_document_retries(client, private_storage):
    _, patient, _ = linked_accounts(client)
    clinical_payload = {**FIELDS, "patient_id": patient["id"]}
    key = str(uuid4())
    first = client.post(RECORDS, json=clinical_payload, headers=headers(key))
    assert first.status_code == 201
    assert client.post(RECORDS, json=clinical_payload, headers=headers(key)).json() == first.json()
    path = patient_path(patient)
    key = str(uuid4())
    routine = client.post(path, json=ROUTINE, headers=headers(key))
    assert routine.status_code == 201
    assert client.post(path, json=ROUTINE, headers=headers(key)).json() == routine.json()
    sign_in(client, "patient")
    path = f"/api/v1/me/prescriptions/{routine.json()['id']}/completions"
    key = str(uuid4())
    completion_payload = {
        "exercise_id": routine.json()["exercises"][0]["id"],
        "occurrence_date": "2026-01-01",
    }
    completion = client.post(path, json=completion_payload, headers=headers(key))
    assert completion.status_code == 201
    assert client.post(path, json=completion_payload, headers=headers(key)).json() == completion.json()
    content = pdf(b"Synthetic")
    key = str(uuid4())
    def upload():
        return client.post(DOCUMENTS, data={"title": "Synthetic"},
                           files={"file": ("test.pdf", content, "application/pdf")},
                           headers=headers(key))
    document = upload()
    assert document.status_code == 201
    assert upload().json() == document.json()
    assert len(list(private_storage.iterdir())) == 1


def test_document_access_replay_rechecks_active_link(client, private_storage):
    clinician, _patient, link = linked_accounts(client)
    sign_in(client, "patient")
    uploaded = client.post(
        DOCUMENTS,
        data={"title": "Synthetic document"},
        files={"file": ("test.pdf", pdf(b"Synthetic access"), "application/pdf")},
        headers=ORIGIN,
    )
    assert uploaded.status_code == 201

    access_path = f"{DOCUMENTS}/{uploaded.json()['id']}/access/{clinician['id']}"
    request_headers = headers(str(uuid4()))
    assert client.post(access_path, headers=request_headers).status_code == 204
    assert client.post(access_path, headers=request_headers).status_code == 204
    assert transition(client, link, "revoke").status_code == 204
    assert client.post(access_path, headers=request_headers).status_code == 404

    with next(app.dependency_overrides[get_db]()) as db:
        assert len(db.scalars(select(IdempotencyRecord)).all()) == 1


def test_mysql_concurrent_reservations_create_once(client):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires isolated MySQL for row-lock validation")
    user = account(client, "PATIENT", "concurrent")
    engine = create_engine(url, hide_parameters=True)
    key = str(uuid4())

    def attempt(_):
        with Session(engine) as db:
            record, replay = begin(db, user["user_id"], "test.concurrent", key, {"value": 1})
            if replay is not None:
                return replay
            result = {"id": str(uuid4())}
            finish(record, result)
            db.commit()
            return result

    try:
        with ThreadPoolExecutor(max_workers=8) as workers:
            results = list(workers.map(attempt, range(12)))
        assert len({result["id"] for result in results}) == 1
        with Session(engine) as db:
            assert len(db.scalars(select(IdempotencyRecord)).all()) == 1
    finally:
        engine.dispose()


def test_replay_does_not_restore_revoked_clinical_access(client):
    _, patient, link = linked_accounts(client)
    payload = {**FIELDS, "patient_id": patient["id"]}
    key = str(uuid4())
    assert client.post(RECORDS, json=payload, headers=headers(key)).status_code == 201
    assert transition(client, link, "revoke").status_code == 204
    assert client.post(RECORDS, json=payload, headers=headers(key)).status_code == 404
