@echo off
REM Reinicia o computador apos alguns segundos.
REM Chamado pelo JARVIS ao confirmar "reiniciar pc" (ver core/sistema.py).
REM Uso: reiniciar.bat [segundos]   (padrao: 8)

set "DELAY=%~1"
if "%DELAY%"=="" set "DELAY=8"

shutdown /r /t %DELAY% /c "JARVIS: reiniciando o computador."
