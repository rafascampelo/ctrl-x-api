from datetime import UTC, datetime

from sqlalchemy import select
from test_auth import ORIGIN
from test_care import account, request, sign_in, transition
from test_clinical_record import linked_accounts
from test_pain import create as create_pain
from test_prescription import ROUTINE
from test_prescription import create as create_prescription

from app.db.session import get_db
from app.main import app
from app.models.professional_link import CareAuditEvent

ACTIVITY = "/api/v1/professional/activity"


def test_daily_activity_combines_linked_pain_and_exercise_records(client):
    professional, patient, link = linked_accounts(client)
    routine = create_prescription(client, patient)
    second_patient = account(client, "PATIENT", "second-activity-patient")
    second_link = request(client, professional).json()["id"]
    sign_in(client, "clinician")
    assert transition(client, second_link, "accept").status_code == 200

    sign_in(client, "patient")
    completion_response = client.post(
        f"/api/v1/me/prescriptions/{routine['id']}/completions",
        headers=ORIGIN,
        json={
            "exercise_id": routine["exercises"][0]["id"],
            "occurrence_date": datetime.now(UTC).date().isoformat(),
        },
    )
    assert completion_response.status_code == 201
    completion = completion_response.json()
    pain = create_pain(
        client,
        occurred_at=completion["completed_at"],
        description="Synthetic diary text",
    )
    sign_in(client, "second-activity-patient")
    second_pain = create_pain(
        client,
        occurred_at=completion["completed_at"],
        description="Second synthetic diary text",
    )
    day = completion["completed_at"][:10]

    sign_in(client, "clinician")
    response = client.get(
        ACTIVITY,
        params={"date": day, "timezone": "UTC"},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    events = response.json()["items"]
    assert len(events) == 3
    assert {event["category"] for event in events} == {"pain", "exercise"}
    exercise_event = next(event for event in events if event["category"] == "exercise")
    pain_events = [event for event in events if event["category"] == "pain"]
    assert exercise_event["id"] == completion["id"]
    assert exercise_event["patient_id"] == patient["id"]
    assert exercise_event["patient_name"] == patient["full_name"]
    assert exercise_event["title"] == ROUTINE["exercises"][0]["name"]
    assert exercise_event["summary"] == ROUTINE["title"]
    assert {event["id"] for event in pain_events} == {pain["id"], second_pain["id"]}
    assert all(event["intensity"] == pain["intensity"] for event in pain_events)
    assert all(event["region"] == pain["region"] for event in pain_events)
    assert "Synthetic diary text" not in response.text

    filtered = client.get(
        ACTIVITY,
        params={"date": day, "timezone": "UTC", "patient_id": patient["id"]},
    )
    assert filtered.status_code == 200
    assert {event["id"] for event in filtered.json()["items"]} == {
        completion["id"],
        pain["id"],
    }
    with next(app.dependency_overrides[get_db]()) as db:
        audit_events = list(db.scalars(select(CareAuditEvent).where(
            CareAuditEvent.action == "professional_activity_viewed",
        )))
    assert audit_events
    assert {event.patient_id for event in audit_events} == {
        patient["id"],
        second_patient["id"],
    }

    assert transition(client, link, "revoke").status_code == 204
    assert client.get(
        ACTIVITY,
        params={"date": day, "timezone": "UTC", "patient_id": patient["id"]},
    ).status_code == 404
    remaining = client.get(
        ACTIVITY,
        params={"date": day, "timezone": "UTC"},
    ).json()["items"]
    assert [event["id"] for event in remaining] == [second_pain["id"]]


def test_professional_activity_requires_professional_role_and_valid_day(client):
    assert client.get(ACTIVITY, params={"date": "2026-01-01"}).status_code == 401
    account(client, "PATIENT", "activity-patient")
    assert client.get(
        ACTIVITY,
        params={"date": "2026-01-01"},
    ).status_code == 403

    account(client, "PROFESSIONAL", "activity-professional")
    assert client.get(
        ACTIVITY,
        params={"date": "2026-02-30"},
    ).status_code == 422
    assert client.get(
        ACTIVITY,
        params={"date": "2026-01-01", "timezone": "Not/AZone"},
    ).status_code == 422


def test_professional_activity_cannot_read_an_unlinked_patient(client):
    linked_accounts(client)
    outsider = account(client, "PATIENT", "activity-outsider")
    sign_in(client, "clinician")

    response = client.get(
        ACTIVITY,
        params={
            "date": "2026-01-01",
            "timezone": "UTC",
            "patient_id": outsider["id"],
        },
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Patient not found"}
