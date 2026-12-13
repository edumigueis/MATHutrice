import logging

import pytest

from mathutrice.production_signals import report_caught_exception, start_signals

SETTINGS = ("POSTHOG_PROJECT_TOKEN", "POSTHOG_HOST", "POSTHOG_ENVIRONMENT")


@pytest.fixture(autouse=True)
def no_posthog_settings(monkeypatch):
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


def test_with_no_setting_posthog_is_off():
    assert start_signals() is None
    report_caught_exception(RuntimeError("nobody is listening"))  # does nothing


@pytest.mark.parametrize("missing", SETTINGS)
def test_with_only_some_settings_it_refuses_and_names_the_missing_one(
    monkeypatch, missing
):
    for name in SETTINGS:
        if name != missing:
            monkeypatch.setenv(name, "x")

    with pytest.raises(ValueError, match=f"{missing} missing"):
        start_signals()


def test_with_all_three_it_logs_through_the_handler_until_shutdown(monkeypatch):
    monkeypatch.setenv("POSTHOG_PROJECT_TOKEN", "phc_test")
    monkeypatch.setenv("POSTHOG_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("POSTHOG_ENVIRONMENT", "staging")
    handlers_before = list(logging.getLogger().handlers)

    signals = start_signals()
    try:
        assert signals is not None
        assert len(logging.getLogger().handlers) == len(handlers_before) + 1
        assert logging.getLogger().level == logging.INFO
    finally:
        signals.shutdown()

    assert logging.getLogger().handlers == handlers_before


def test_a_route_that_raises_still_answers_500_with_posthog_off():
    from fastapi.testclient import TestClient

    from mathutrice.app import app

    @app.get("/_raises")
    async def raises():
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/_raises")

    assert response.status_code == 500
    assert response.text == "Internal Server Error"


def _signals_on(monkeypatch):
    monkeypatch.setenv("POSTHOG_PROJECT_TOKEN", "phc_test")
    monkeypatch.setenv("POSTHOG_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("POSTHOG_ENVIRONMENT", "test")


def test_a_background_job_is_named_not_anonymous(monkeypatch):
    from posthog.contexts import get_context_distinct_id

    from mathutrice.production_signals import background_job

    with background_job("x"):  # off: runs, names nobody
        assert get_context_distinct_id() is None

    _signals_on(monkeypatch)
    signals = start_signals()
    try:
        with background_job("cleanup_old_conversations"):
            assert get_context_distinct_id() == "mathutrice-cleanup_old_conversations"
    finally:
        signals.shutdown()


def test_the_signed_in_email_reaches_the_route_and_its_streamed_body(monkeypatch):
    from fastapi.responses import StreamingResponse
    from fastapi.testclient import TestClient
    from posthog.contexts import get_context_distinct_id

    from mathutrice.app import app

    seen = {}

    @app.get("/_who")
    async def who():
        seen["route"] = get_context_distinct_id()

        def body():
            seen["stream"] = get_context_distinct_id()
            yield "ok"

        return StreamingResponse(body())

    _signals_on(monkeypatch)
    with TestClient(app) as client:
        client.post("/dev/login", data={"email": "eleve@epf.fr"})
        client.get("/_who")

    assert seen == {"route": "eleve@epf.fr", "stream": "eleve@epf.fr"}
