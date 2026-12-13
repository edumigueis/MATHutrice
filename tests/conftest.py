"""Run the tests with no .env and no PostHog, as CI does.

dotenv.load_dotenv is made a no-op before the first import of the Project, and
the settings the app refuses to start without get dummy values.
"""

import os
import tempfile

import dotenv

dotenv.load_dotenv = lambda *args, **kwargs: False

os.environ.update(
    LLM_BASE_URL="http://localhost:9/v1",
    LLM_API_KEY="dummy",
    LLM_MODEL="dummy",
    SESSION_SECRET="dummy-session-secret",
    AUTH_MODE="dev",
    DATABASE_URL="sqlite:///"
    + os.path.join(tempfile.mkdtemp(), "test.db").replace("\\", "/"),
)
for _name in ("POSTHOG_PROJECT_TOKEN", "POSTHOG_HOST", "POSTHOG_ENVIRONMENT"):
    os.environ.pop(_name, None)
