# CPU-friendly image for the Groundwork web app. Models download on first use into the
# /models volume; the database lives in the /data volume. Neither is baked into the image.
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

WORKDIR /app
# dependencies first, so code changes reuse the cached layer
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .

RUN useradd --create-home --uid 10001 groundwork \
    && mkdir -p /data /models \
    && chown groundwork:groundwork /data /models
USER groundwork

ENV PATH="/app/.venv/bin:$PATH" \
    GROUNDWORK_DB=/data/research.sqlite3 \
    HF_HOME=/models \
    PYTHONUNBUFFERED=1 \
    DO_NOT_TRACK=1
VOLUME ["/data", "/models"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]

# --no-access-log: uvicorn's access log includes query strings; the app logs each request without them
CMD ["uvicorn", "groundwork.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
