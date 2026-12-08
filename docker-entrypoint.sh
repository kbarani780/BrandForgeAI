#!/bin/sh
set -e

# ==============================================================================
# BrandForge AI — Backend Container Entrypoint
# ==============================================================================

echo "Starting BrandForge AI container (role=${APP_ROLE:-web})..."

# Run database migrations on startup by default for single-node local Docker Compose.
# Set RUN_MIGRATIONS_ON_STARTUP=false on Render where preDeployCommand runs migrations once.
if [ "${RUN_MIGRATIONS_ON_STARTUP:-true}" = "true" ]; then
    echo "Applying database migrations (alembic upgrade head)..."
    alembic upgrade head
    echo "Database migrations applied successfully."
else
    echo "Skipping startup migrations (RUN_MIGRATIONS_ON_STARTUP=${RUN_MIGRATIONS_ON_STARTUP})."
fi

# Allow explicit command overrides (e.g., Render dockerCommand: python -m app.worker)
if [ "$#" -gt 0 ]; then
    exec "$@"
fi

if [ "${APP_ROLE:-web}" = "worker" ]; then
    echo "Starting BrandForge AI Scheduler Worker..."
    exec python -m app.worker
fi

echo "Starting Uvicorn server on 0.0.0.0:${PORT:-8000}..."
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${PORT:-8000}" \
    --proxy-headers \
    --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}"
