#!/bin/sh
set -e

# ==============================================================================
# BrandForge AI — Backend Container Entrypoint
# ==============================================================================

echo "Starting BrandForge AI Backend container..."

# Run database migrations to bring schema up to latest revision
echo "Applying database migrations (alembic upgrade head)..."
alembic upgrade head
echo "Database migrations applied successfully."

# Start Uvicorn server
echo "Starting Uvicorn server on 0.0.0.0:${PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
