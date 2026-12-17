@echo off
setlocal
cd /d "%~dp0"
title S.E.D.A.

if not exist ".venv\Scripts\python.exe" (
    echo [ERRO] Ambiente virtual nao encontrado.
    echo Crie o ambiente e instale as dependencias conforme o README.md.
    echo.
    pause
    exit /b 1
)

if not exist ".env" (
    echo [ERRO] Arquivo .env nao encontrado.
    echo Copie .env.example para .env, configure o segredo JWT e a chave do Gemini.
    echo Consulte a secao de instalacao do README.md.
    echo.
    pause
    exit /b 1
)

set "PYTHONUTF8=1"

echo Iniciando o S.E.D.A. em http://127.0.0.1:8000
echo A interface e a API usam o mesmo processo e a mesma porta.
echo Para encerrar, pressione Ctrl+C nesta janela.
echo.

rem Abre o navegador depois de uma breve espera, sem criar outro servidor.
start "" /min cmd /c "timeout /t 3 /nobreak >nul && start http://127.0.0.1:8000"

".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
set "SEDA_EXIT_CODE=%ERRORLEVEL%"

if not "%SEDA_EXIT_CODE%"=="0" (
    echo.
    echo [ERRO] O S.E.D.A. foi encerrado com codigo %SEDA_EXIT_CODE%.
    echo Verifique se a porta 8000 esta livre e se o .env esta configurado.
    pause
)

exit /b %SEDA_EXIT_CODE%
