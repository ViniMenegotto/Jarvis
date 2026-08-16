@echo off
REM Desliga o computador apos alguns segundos.
REM Chamado pelo JARVIS ao confirmar "desligar pc" (ver core/sistema.py).
REM Uso: desligar.bat [segundos]   (padrao: 8)

set "DELAY=%~1"
if "%DELAY%"=="" set "DELAY=8"

shutdown /s /t %DELAY% /c "JARVIS: desligando o computador."
