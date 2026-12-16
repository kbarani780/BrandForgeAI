# ==============================================================================
# BrandForge AI — Backend Dockerfile (FastAPI + Python 3.12)
# ==============================================================================
FROM python:3.12-slim

# Prevent Python from buffering stdout/stderr and writing .pyc files
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000

# Install system dependencies (curl for container healthcheck, libpq for PostgreSQL)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create dedicated non-root user and group
RUN groupadd -g 1001 brandforge && \
    useradd -u 1001 -g brandforge -m -s /bin/sh brandforge

WORKDIR /app

# Install Python dependencies first for better layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY --chown=brandforge:brandforge . .

# Copy entrypoint script and make it executable
RUN mkdir -p /app/uploads/media && chown -R brandforge:brandforge /app/uploads && chmod +x /app/docker-entrypoint.sh

# Switch to non-root user
USER brandforge

EXPOSE 8000

# Container healthcheck using backend /health endpoint
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

ENTRYPOINT ["/app/docker-entrypoint.sh"]
