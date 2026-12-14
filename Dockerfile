# The image MATHutrice runs from. It is built once per commit and run unchanged
# in staging and in production: it holds the code and its locked dependencies,
# and no setting. Each environment gives its own at run time (see .env.example):
#
#     docker build -t mathutrice .
#     docker run --env-file .env -p 8000:8000 mathutrice
FROM python:3.14.7-slim

# uv installs the versions in uv.lock, as on a contributor's machine.
COPY --from=ghcr.io/astral-sh/uv:0.12.21 /uv /bin/uv

# The base image is the Python of .python-version: uv must not fetch another.
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, so a commit that changes only code reuses this layer.
# The dev group (pytest, tach) stays out of the image.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

COPY mathutrice ./mathutrice
RUN uv sync --locked --no-dev

# The app writes to its working directory (the SQLite file, DATABASE_URL) and
# to mathutrice/rag_documents (uploaded PDFs); it does not run as root.
RUN useradd --system --no-create-home app \
    && mkdir -p mathutrice/rag_documents \
    && chown -R app /app
USER app
ENV PATH="/app/.venv/bin:$PATH"

# The only process the old launcher started is uvicorn: the hourly clean-up of
# old conversations is a thread inside it (APScheduler, in app.py's lifespan).
# One worker, because SQLite is a single file. `exec` lets uvicorn receive the
# stop signal.
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn mathutrice.app:app --host 0.0.0.0 --port 8000"]
