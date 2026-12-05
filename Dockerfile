# =============================================================================
# Stage 1: Builder - Compile & install Python dependencies into an isolated venv
# =============================================================================
FROM python:3.12-slim AS builder

# Prevent Python from writing .pyc files and enable unbuffered stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

# Create a dedicated virtual environment so dependencies copy cleanly to runtime
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy only requirements first to leverage Docker layer caching
COPY app/requirements.txt ./requirements.txt

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# =============================================================================
# Stage 2: Production Runtime - Minimal, hardened non-root container
# =============================================================================
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="cart-order-service" \
      org.opencontainers.image.description="E-Commerce Cart & Order FastAPI Microservice" \
      org.opencontainers.image.source="https://github.com/VishnuVardhanCodes"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_PORT=8080

# Create non-root system group and user (UID 1001) for container hardening
RUN groupadd --gid 1001 appgroup && \
    useradd --uid 1001 --gid appgroup --shell /usr/sbin/nologin --create-home appuser

WORKDIR /srv

# Copy pre-built virtual environment from builder stage
COPY --from=builder /opt/venv /opt/venv

# Copy application source code with non-root ownership
COPY --chown=1001:1001 app/ ./app/

# Drop root privileges before exposing ports or starting the server
USER 1001:1001

EXPOSE 8080

# Built-in container health check aligned with Kubernetes /healthz probe
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')" || exit 1

# Start FastAPI via Uvicorn ASGI server
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "2"]
