#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  echo "Создаём виртуальное окружение .venv..."
  python3 -m venv .venv
  .venv/bin/pip install -r backend/requirements.txt
fi

if [ ! -d "frontend/dist" ]; then
  echo "Собираем веб-интерфейс..."
  (cd frontend && npm install && npm run build)
fi

.venv/bin/python scripts/prepare_samples.py

echo "Запуск ОптикПУ-13 на http://127.0.0.1:8000 ..."
PYTHONPATH=backend .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
