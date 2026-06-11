#!/usr/bin/env bash
# 대시보드 정지
pkill -f "uvicorn app.main:app" 2>/dev/null && echo "backend 정지" || echo "backend 없음"
pkill -f "next-server" 2>/dev/null && echo "frontend 정지" || echo "frontend 없음"
