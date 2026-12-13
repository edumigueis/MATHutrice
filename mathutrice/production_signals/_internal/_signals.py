import logging
import os
from contextlib import contextmanager, nullcontext

import posthog
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from posthog import Posthog

_SETTINGS = ("POSTHOG_PROJECT_TOKEN", "POSTHOG_HOST", "POSTHOG_ENVIRONMENT")

# The running service's signals, set by start_signals() in the app's lifespan.
_current: "Signals | None" = None


class Signals:
    """The PostHog client and log exporter of one running service."""

    def __init__(self, token: str, host: str, environment: str) -> None:
        self.client = Posthog(
            token,
            host=host,
            enable_exception_autocapture=True,
            super_properties={"environment": environment},
        )
        provider = LoggerProvider(
            resource=Resource.create(
                {"service.name": "mathutrice", "deployment.environment": environment}
            )
        )
        provider.add_log_record_processor(
            BatchLogRecordProcessor(
                OTLPLogExporter(
                    endpoint=host.rstrip("/") + "/i/v1/logs",
                    headers={"Authorization": f"Bearer {token}"},
                )
            )
        )
        set_logger_provider(provider)
        self._provider = provider
        self._handler = LoggingHandler(level=logging.NOTSET, logger_provider=provider)
        self._attach_handler()

    def _attach_handler(self) -> None:
        root = logging.getLogger()
        root.addHandler(self._handler)
        root.setLevel(logging.INFO)
        # A logger that does not propagate never reaches the root's handler.
        for logger in list(logging.root.manager.loggerDict.values()):
            if isinstance(logger, logging.Logger) and not logger.propagate:
                logger.addHandler(self._handler)

    @contextmanager
    def request_context(self, email: str | None):
        """Run one request inside its own context; its errors name `email`."""
        with posthog.new_context(client=self.client):
            if email:
                posthog.identify_context(email)
            yield

    @contextmanager
    def job_context(self, name: str):
        with posthog.new_context(client=self.client):
            posthog.identify_context(f"mathutrice-{name}")
            posthog.tag("job", name)
            yield

    def capture_exception(self, exception: BaseException) -> None:
        """Report an exception the code caught and answered for itself."""
        self.client.capture_exception(exception)

    def shutdown(self) -> None:
        global _current
        _current = None
        logging.getLogger().removeHandler(self._handler)
        for logger in list(logging.root.manager.loggerDict.values()):
            if isinstance(logger, logging.Logger):
                logger.removeHandler(self._handler)
        self._provider.shutdown()
        self.client.shutdown()


def start_signals() -> Signals | None:
    """Start reporting if configured: all three settings, or none."""
    values = {name: (os.getenv(name) or "").strip() for name in _SETTINGS}
    if not any(values.values()):
        return None
    for name in _SETTINGS:
        if not values[name]:
            raise ValueError(f"{name} missing")
    global _current
    _current = Signals(*(values[name] for name in _SETTINGS))
    return _current


def report_caught_exception(exception: BaseException) -> None:
    """Report an exception the code caught and answered for itself.

    Does nothing when PostHog is off. Call it before answering; the answer
    itself stays as it was.
    """
    if _current is not None:
        _current.capture_exception(exception)


def background_job(name: str):
    """Run a job that no request started (a scheduler thread) in its own context.

    Its errors carry the identity `mathutrice-<name>` and the tag `job`, instead
    of a random anonymous id. Does nothing while PostHog is off.
    """
    if _current is None:
        return nullcontext()
    return _current.job_context(name)
