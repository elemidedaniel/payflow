@echo off
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
echo PayFlow is starting. Open http://localhost:8000
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
