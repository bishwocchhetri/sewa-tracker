# syntax=docker/dockerfile:1.7
# Sewa Tracker API + ARQ worker image (Python 3.12, FastAPI, WeasyPrint, PostgreSQL client).
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu \
    TZ=Asia/Kathmandu

# Native libraries for WeasyPrint (Pango/Cairo/GDK-Pixbuf), Pillow and health checks.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 libcairo2 \
        libgdk-pixbuf-2.0-0 libffi8 shared-mime-info \
        fonts-noto-core fonts-dejavu-core \
        curl ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend /app/backend
COPY frontend /app/frontend
COPY scripts /app/scripts
COPY docker/entrypoint.sh /usr/local/bin/sewa-entrypoint
RUN chmod +x /usr/local/bin/sewa-entrypoint /app/scripts/*.sh /app/scripts/*.py

RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin sewa \
    && mkdir -p /app/storage/uploads /app/storage/certificates /app/storage/branding /app/storage/backups \
    && chown -R sewa:sewa /app

USER sewa
WORKDIR /app/backend
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/v1/health || exit 1

ENTRYPOINT ["sewa-entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
