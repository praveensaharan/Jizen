#!/usr/bin/env bash
cd "$(dirname "$0")" && exec .venv/bin/uvicorn --factory itsumono.app:create_app --host 0.0.0.0 --port 8500
