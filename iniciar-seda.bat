@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado. Consulte README.md.
    pause
    exit /b 1
)

if not exist ".env" (
    echo Arquivo .env nao encontrado. Configure o projeto conforme README.md.
    pause
    exit /b 1
)

start "SEDA API" /D "%~dp0" cmd /k ""%~dp0.venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"
start "SEDA Interface" /D "%~dp0" cmd /k ""%~dp0.venv\Scripts\python.exe" -m http.server 5500 --bind 127.0.0.1 --directory frontend"
timeout /t 2 /nobreak >nul
start "" "http://localhost:5500/index.html"
