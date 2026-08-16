' Lancador SILENCIOSO do JARVIS no login do Windows.
' O Windows roda este .vbs sem nenhuma janela visivel. Ele espera alguns
' segundos (para rede/Docker subirem) e entao abre o JARVIS via pythonw
' (que mostra so o HUD, sem console).
'
' Instalado na pasta de Inicializacao por tools/instalar_autostart.ps1.

Dim proj, shell
proj = "C:\Users\Fabricio Menegotto\Documents\Jarvis-Claude"

Set shell = CreateObject("WScript.Shell")

' atraso pos-login em milissegundos (5s). So para a area de trabalho assentar;
' o HUD nao depende de Docker/rede para abrir. Aumente se seu boot for lento.
WScript.Sleep 5000

shell.CurrentDirectory = proj
' janela oculta (0) e nao espera terminar (False)
shell.Run """" & proj & "\.venv\Scripts\pythonw.exe"" """ & proj & "\main.py""", 0, False
