#!/usr/bin/env bash
# Practice business with sample data. Your real books (data/payflow.db) are never touched.
#   ./start-demo.sh          start the practice business (an older practice database is brought up to date, not wiped)
#   ./start-demo.sh --fresh  throw the practice data away and rebuild it from scratch
cd "$(dirname "$0")"
python3 -m pip install -q -r requirements.txt
export PAYFLOW_DEMO=1 PAYFLOW_DB_URL="sqlite:///$(pwd)/data/demo.db"
if [ "$1" = "--fresh" ]; then
  rm -f data/demo.db data/demo.db-wal data/demo.db-shm
  echo "Practice data cleared. Rebuilding it..."
fi
mkdir -p data
python3 -m app.demo >/dev/null 2>&1
echo "Practice business ready. Open http://localhost:8001   (sample files to practise with are in the demo-files folder; see TESTING.md)"
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8001
