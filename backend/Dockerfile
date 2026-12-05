# Stage 1: Build virtual environment with compiled dependencies (no compiler in runtime image)
FROM python:3.12-slim AS builder

WORKDIR /build

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

# Stage 2: Minimal hardened non-root runtime image
FROM python:3.12-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH" \
    PGSSLROOTCERT=/etc/ssl/certs/rds-global-bundle.pem \
    HOME=/tmp \
    TMPDIR=/tmp

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y && apt-get install -y --no-install-recommends \
    curl \
    libpq5 \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem -o /etc/ssl/certs/rds-global-bundle.pem \
    && chmod 0644 /etc/ssl/certs/rds-global-bundle.pem \
    && groupadd --gid 10001 agentshield \
    && useradd --uid 10001 --gid agentshield --create-home --shell /usr/sbin/nologin agentshield \
    && mkdir -p /app/data \
    && chown -R 10001:10001 /app

COPY --from=builder /opt/venv /opt/venv
RUN /opt/venv/bin/python -c "import ssl; ctx = ssl.create_default_context(cafile='/etc/ssl/certs/rds-global-bundle.pem'); assert len(ctx.get_ca_certs()) >= 50"

# Copy backend runtime, governance engines, and operational CLI scripts
COPY --chown=10001:10001 backend ./backend
COPY --chown=10001:10001 agent_runtime ./agent_runtime
COPY --chown=10001:10001 evaluation ./evaluation
COPY --chown=10001:10001 release_gate ./release_gate
COPY --chown=10001:10001 scripts ./scripts

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/ready || exit 1

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers", "--timeout-graceful-shutdown", "25"]
