"""POST /session/evaluation goes through question_generation, and says what is missing."""

import json

import pytest
from fastapi.testclient import TestClient

QCM = json.dumps(
    {
        "question": "2+2 ?",
        "options": ["1", "2", "3", "4"],
        "answer": "4",
        "explanation": "x",
    }
)


def _signed_in_client():
    from mathutrice.app import app

    client = TestClient(app, raise_server_exceptions=False)
    client.__enter__()
    client.post("/dev/login", data={"email": "eleve@epf.fr"})
    return client


@pytest.fixture
def notion_key():
    from mathutrice.referentiel import REFERENTIEL

    return next(iter(REFERENTIEL))


def test_when_every_call_fails_the_student_gets_an_error_message_not_an_empty_test(
    monkeypatch, notion_key
):
    def rate_limited(prompt):
        raise RuntimeError("429 Too Many Requests")

    monkeypatch.setattr("mathutrice.fonctions_python.main.call_llm", rate_limited)
    client = _signed_in_client()
    r = client.post(
        "/session/evaluation", json={"notion_key": notion_key, "n_questions": 5}
    )
    assert r.status_code == 503
    assert r.json()["ok"] is False
    assert "réessayez" in r.json()["error"]


def test_when_some_calls_fail_the_test_is_shorter_and_says_how_many_are_missing(
    monkeypatch, notion_key
):
    # Valid QCM JSON for every call; QRO and step-by-step reject it, so they give None.
    monkeypatch.setattr(
        "mathutrice.fonctions_python.main.call_llm", lambda prompt: QCM
    )
    client = _signed_in_client()
    r = client.post(
        "/session/evaluation", json={"notion_key": notion_key, "n_questions": 10}
    )
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True
    assert body["n_questions"] > 0
    assert body["n_missing"] > 0
    assert {q["type"] for q in body["questions"]} == {"qcm"}
