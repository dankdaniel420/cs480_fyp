#!/bin/sh
set -e
# Verdicts fall back to memory when DATABASE_URL is unset, so only migrate
# when there is a database to migrate.
if [ -n "$DATABASE_URL" ]; then
  alembic upgrade head
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
