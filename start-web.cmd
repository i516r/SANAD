@echo off
rem Starts the website on http://127.0.0.1:5173 and forwards /api to the local API server.
rem Runs Vite straight from node_modules, so pnpm is not required.
cd /d "%~dp0artifacts\project-advisor"
set PORT=5173
set BASE_PATH=/
set LOCAL_API_PROXY=http://127.0.0.1:8080
call "node_modules\.bin\vite.cmd" --config vite.config.ts --host 127.0.0.1
pause
