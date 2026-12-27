#!/usr/bin/env bash
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && . .venv/bin/activate && true; }
. .venv/bin/activate
python -m nasko.setup_deps || exit 1
[ -f .env ] || { cp .env.example .env; echo "Edit .env and add GEMINI_API_KEY, then run again."; exit 0; }
python main.py
