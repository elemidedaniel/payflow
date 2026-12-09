@echo off
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
set PAYFLOW_DEMO=1
set PAYFLOW_DB_URL=sqlite:///%CD:\=/%/data/demo.db
python -m app.demo >nul 2>&1
echo Practice business ready. Open http://localhost:8001
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001
