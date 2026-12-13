"""What a running MATHutrice reports to its PostHog project: errors and logs.

With none of POSTHOG_PROJECT_TOKEN, POSTHOG_HOST and POSTHOG_ENVIRONMENT set,
PostHog is off and `start_signals()` returns None. With only some set, it
raises ValueError naming the first missing one.
`report_caught_exception(exc)` reports an exception the code caught and
answered for itself; it does nothing while PostHog is off.
"""

from ._internal._signals import (
    Signals,
    background_job,
    report_caught_exception,
    start_signals,
)

__all__ = [
    "Signals",
    "background_job",
    "report_caught_exception",
    "start_signals",
]
