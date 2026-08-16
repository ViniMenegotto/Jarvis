@echo off
REM Lancador manual do JARVIS (double-click). Abre so o HUD, sem console preto.
REM Para o inicio automatico no login, ver tools/iniciar_jarvis.vbs.

set "PROJ=C:\Users\Fabricio Menegotto\Documents\Jarvis-Claude"
cd /d "%PROJ%"
start "" "%PROJ%\.venv\Scripts\pythonw.exe" "%PROJ%\main.py"
