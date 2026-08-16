@echo off
REM Abre o Spotify no Windows.
REM Cobre os dois tipos de instalacao: classica (AppData) e Microsoft Store.
REM Chamado automaticamente pelo JARVIS quando voce pede uma musica e nao ha
REM nenhum dispositivo ativo (ver core/integrations/spotify.py).

if exist "%APPDATA%\Spotify\Spotify.exe" (
    start "" "%APPDATA%\Spotify\Spotify.exe"
    goto :eof
)

if exist "%LOCALAPPDATA%\Microsoft\WindowsApps\Spotify.exe" (
    start "" "%LOCALAPPDATA%\Microsoft\WindowsApps\Spotify.exe"
    goto :eof
)

REM Ultimo recurso: protocolo "spotify:" registrado no Windows.
start "" "spotify:"
