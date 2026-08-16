@echo off
REM Abre o Docker Desktop SOMENTE se ele ainda nao estiver rodando.
REM O WhatsApp do JARVIS depende da Evolution API, que roda em containers Docker.
REM Chamado automaticamente por core/integrations/whatsapp.py antes de enviar.
REM
REM Os containers estao com "restart: unless-stopped", entao sobem sozinhos
REM assim que o motor do Docker inicia.

tasklist /FI "IMAGENAME eq Docker Desktop.exe" 2>NUL | find /I "Docker Desktop.exe" >NUL

if %ERRORLEVEL%==0 (
    echo Docker Desktop ja esta rodando - nada a fazer.
    exit /b 0
) else (
    echo Docker Desktop fechado. Abrindo...
    if exist "%PROGRAMFILES%\Docker\Docker\Docker Desktop.exe" (
        start "" "%PROGRAMFILES%\Docker\Docker\Docker Desktop.exe"
        exit /b 0
    )
    if exist "%LOCALAPPDATA%\Docker\Docker Desktop.exe" (
        start "" "%LOCALAPPDATA%\Docker\Docker Desktop.exe"
        exit /b 0
    )
    echo ERRO: nao encontrei o Docker Desktop.exe nos caminhos padrao.
    exit /b 1
)
