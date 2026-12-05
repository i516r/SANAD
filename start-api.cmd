@echo off
rem Starts the FastAPI server on http://127.0.0.1:8080 (reads .env automatically).
cd /d "%~dp0"
".venv\Scripts\python.exe" -m uvicorn python.main:app --app-dir artifacts/api-server --host 127.0.0.1 --port 8080
pause
