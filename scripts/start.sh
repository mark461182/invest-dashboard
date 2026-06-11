#!/usr/bin/env bash
# 부팅 자동시작용 — 이미 떠 있으면 건너뜀 (idempotent)
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOGS="$ROOT/logs"
mkdir -p "$LOGS"

if ! curl -s -o /dev/null --max-time 2 http://127.0.0.1:8000/api/health; then
  cd "$ROOT/backend"
  nohup .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 >> "$LOGS/backend.log" 2>&1 &
  echo "backend 시작 (:8000)"
else
  echo "backend 이미 실행 중"
fi

if ! curl -s -o /dev/null --max-time 2 http://127.0.0.1:3000; then
  cd "$ROOT/frontend"
  nohup npm run start >> "$LOGS/frontend.log" 2>&1 &
  echo "frontend 시작 (:3000)"
else
  echo "frontend 이미 실행 중"
fi

echo "대시보드: http://localhost:3000"
