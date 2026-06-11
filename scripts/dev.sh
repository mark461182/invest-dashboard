#!/usr/bin/env bash
# 백엔드(8000) + 프론트(3000) 동시 실행
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

cd "$ROOT/backend"
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 &
BACK_PID=$!
trap 'kill $BACK_PID 2>/dev/null' EXIT

cd "$ROOT/frontend"
npm run dev
