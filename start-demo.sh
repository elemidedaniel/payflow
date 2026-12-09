#!/usr/bin/env bash
cd "$(dirname "$0")"
python3 -m pip install -q -r requirements.txt
export PAYFLOW_DEMO=1 PAYFLOW_DB_URL="sqlite:///$(pwd)/data/demo.db"
python3 -m app.demo >/dev/null 2>&1
echo "Practice business ready. Open http://localhost:8001"
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8001
