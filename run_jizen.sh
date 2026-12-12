#!/usr/bin/env bash
cd "$(dirname "$0")" && exec .venv/bin/uvicorn --factory jizen.app:create_app --host 0.0.0.0 --port "${PORT:-8600}"
