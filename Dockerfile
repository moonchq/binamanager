FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=ca if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 bina && install -d -o bina /app/data
COPY --chown=10001:10001 bot bot
COPY --chown=10001:10001 assets assets
COPY --chown=10001:10001 alembic alembic
COPY --chown=10001:10001 alembic.ini .
COPY --chown=10001:10001 tools tools
USER bina
CMD ["python", "-m", "bot"]
