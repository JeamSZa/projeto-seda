@echo off
setlocal
cd /d "%~dp0"
title S.E.D.A. - instalar e iniciar

rem Primeira execucao em um clique: cria o ambiente virtual, instala as
rem dependencias, gera o .env (com segredo JWT automatico), cria o Super
rem Admin se ainda nao existir e inicia o sistema. Nas proximas vezes,
rem pode usar direto o iniciar-seda.bat.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERRO] Python nao encontrado no PATH.
    echo Instale o Python 3.12 ou superior em https://www.python.org/downloads/
    echo marcando a opcao "Add python.exe to PATH" e tente de novo.
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Criando o ambiente virtual em .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERRO] Nao foi possivel criar o ambiente virtual.
        pause
        exit /b 1
    )
)

echo Instalando/atualizando as dependencias ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 (
    echo [ERRO] Falha ao instalar as dependencias. Verifique sua conexao.
    pause
    exit /b 1
)

set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -m backend.first_run
if errorlevel 1 (
    echo [ERRO] A configuracao inicial nao foi concluida.
    pause
    exit /b 1
)

call iniciar-seda.bat
exit /b %ERRORLEVEL%
