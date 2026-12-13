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
