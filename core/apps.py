"""
Controle do computador: abrir/fechar aplicativos, abrir pastas e Configurações,
volume e travar a tela — tudo por voz e sem chamar a API do GPT.

`handle(text)` devolve uma frase de resposta quando reconhece um comando de
controle, ou None para deixar seguir na cadeia (site / memória / cérebro).

Projetado para Windows. Abrir apps usa o `start` do Windows (resolve os
"App Paths" do registro e o PATH); fechar usa `taskkill`; volume e travar a
tela usam a API do user32 via ctypes (sem dependências novas).
"""

import ctypes
import os
import re
import subprocess
import unicodedata

from config import settings

_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _sem_acento(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


# Apelido falado (SEM acento) -> o que passar para `start ""`. A ordem importa
# na detecção: apelidos mais longos ("google chrome") são testados antes dos
# curtos ("chrome"), então liste variações; a busca pega a mais longa que casar.
APPS: dict[str, str] = {
    # Apps da Loja (MSIX): abrem por AUMID via shell:AppsFolder (ver _start).
    "claude": "shell:AppsFolder\\Claude_pzs8sxrjxfjjc!Claude",
    "arduino ide": "shell:AppsFolder\\ArduinoLLC.ArduinoIDE_mdqgnx93n4wtt!ArduinoIDE",
    "arduino": "shell:AppsFolder\\ArduinoLLC.ArduinoIDE_mdqgnx93n4wtt!ArduinoIDE",
    # SolidWorks: caminho completo do executável principal.
    "solidworks": r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe",
    "solid works": r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe",
    "google chrome": "chrome",
    "chrome": "chrome",
    "navegador": "chrome",
    "microsoft edge": "msedge",
    "edge": "msedge",
    "firefox": "firefox",
    "calculadora": "calc",
    "bloco de notas": "notepad",
    "notepad": "notepad",
    "explorador de arquivos": "explorer",
    "explorador": "explorer",
    "gerenciador de arquivos": "explorer",
    "meus arquivos": "explorer",
    "pastas": "explorer",
    "paint": "mspaint",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
    "power point": "powerpnt",
    "outlook": "outlook",
    "spotify": "spotify",
    "discord": "discord",
    "steam": "steam",
    "telegram": "telegram",
    "prompt de comando": "cmd",
    "terminal": "cmd",
    "cmd": "cmd",
    "powershell": "powershell",
    "gerenciador de tarefas": "taskmgr",
    "visual studio code": "code",
    "vs code": "code",
    "vscode": "code",
    "codigo": "code",
    "configuracoes": "ms-settings:",
    "ajustes": "ms-settings:",
    "painel de controle": "control",
    "ferramenta de captura": "snippingtool",
    "captura de tela": "snippingtool",
}

# Apelido falado (SEM acento) -> nome do processo para o `taskkill`. Só apps
# desktop comuns; UWP (calculadora, etc.) muitas vezes não fecham por aqui.
FECHAR: dict[str, str] = {
    "google chrome": "chrome.exe",
    "chrome": "chrome.exe",
    "navegador": "chrome.exe",
    "calculadora": "CalculatorApp.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
    "bloco de notas": "notepad.exe",
    "notepad": "notepad.exe",
    "paint": "mspaint.exe",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
    "power point": "powerpnt.exe",
    "outlook": "outlook.exe",
    "spotify": "spotify.exe",
    "discord": "discord.exe",
    "steam": "steam.exe",
    "telegram": "telegram.exe",
    "visual studio code": "code.exe",
    "vs code": "code.exe",
    "gerenciador de tarefas": "taskmgr.exe",
}

# Pastas conhecidas: apelido falado (SEM acento) -> subpasta do perfil do usuário.
PASTAS: dict[str, str] = {
    "downloads": "Downloads",
    "download": "Downloads",
    "documentos": "Documents",
    "imagens": "Pictures",
    "fotos": "Pictures",
    "musicas": "Music",
    "videos": "Videos",
    "area de trabalho": "Desktop",
    "desktop": "Desktop",
}

# Teclas virtuais de mídia/volume (Windows Virtual-Key Codes).
_VK_VOLUME_MUTE = 0xAD
_VK_VOLUME_DOWN = 0xAE
_VK_VOLUME_UP = 0xAF

# Verbos.
_ABRIR = r"(?:abr\w+|inici\w+|execut\w+|rod[ae]\w*|lanc\w+|start\w*)"
_FECHAR = r"(?:fech\w+|encerr\w+|mat[ae]\w*|finaliz\w+)"


def _start(token: str) -> bool:
    """
    Abre algo no Windows. Lida com três formas de token:
      - "shell:AppsFolder\\<AUMID>": app da Loja (MSIX) -> via explorer.exe.
      - caminho completo de .exe/pasta: via os.startfile (trata espaços).
      - nome curto / URI (chrome, msedge, ms-settings:): via `start ""`.
    Devolve True se conseguiu disparar.
    """
    try:
        if token.lower().startswith("shell:"):
            # App da Loja: explorer.exe delega ao shell e sai (é GUI, sem cmd).
            subprocess.Popen(["explorer.exe", token])
            return True
        try:
            # os.startfile usa o ShellExecute (resolve App Paths e caminhos),
            # NÃO abre janela de cmd e retorna na hora (não bloqueia).
            os.startfile(token)  # noqa: S606 - token vem do nosso dicionário
            return True
        except OSError:
            # Nome/URI que o ShellExecute não resolveu (ex.: ms-settings:) ->
            # reserva pelo `start`, com a janela do cmd OCULTA (SW_HIDE).
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0  # SW_HIDE
            subprocess.Popen(["cmd", "/c", "start", "", token],
                             creationflags=_NOWIN, startupinfo=si)
            return True
    except Exception:  # noqa: BLE001
        return False


def _tecla(vk: int, vezes: int = 1) -> None:
    """Pressiona (down+up) uma tecla virtual `vezes` vezes."""
    user32 = ctypes.windll.user32
    for _ in range(vezes):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP


def _achar_alias(t: str, tabela: dict[str, str]) -> str | None:
    """Devolve o valor do apelido mais LONGO presente em `t` (ou None)."""
    achado = None
    for alias in sorted(tabela, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", t):
            achado = tabela[alias]
            break
    return achado


def handle(text: str) -> str | None:
    """Tenta tratar um comando de controle do PC. Devolve a resposta ou None."""
    if not settings.CONTROLE_PC:
        return None

    user = settings.USER_TITLE
    t = _sem_acento(text)

    # --- Volume ---
    if re.search(r"\bvolume\b", t) or re.search(r"\b(muta|mudo|silenci\w*)\b", t):
        if re.search(r"\b(muta|mudo|silenci\w*|sem som|tir[ae] o som)\b", t):
            _tecla(_VK_VOLUME_MUTE)
            return f"Som no mudo, {user}."
        if re.search(r"\b(aument\w+|sob[ae]\w*|sub\w+|mais alto|mais)\b", t):
            _tecla(_VK_VOLUME_UP, 5)
            return f"Volume aumentado, {user}."
        if re.search(r"\b(diminu\w+|abaix\w+|baix\w+|menos|mais baixo)\b", t):
            _tecla(_VK_VOLUME_DOWN, 5)
            return f"Volume reduzido, {user}."

    # --- Travar a tela ---
    if re.search(r"\b(bloque\w+|trav\w+)\b", t) and \
       re.search(r"\b(tela|computador|pc|sistema)\b", t):
        try:
            ctypes.windll.user32.LockWorkStation()
            return f"Tela bloqueada, {user}."
        except Exception:  # noqa: BLE001
            return f"Não consegui bloquear a tela, {user}."

    # --- Abrir pasta ---
    if re.search(rf"{_ABRIR}\b.*\bpasta\b", t) or \
       (re.search(rf"{_ABRIR}\b", t) and _achar_alias(t, PASTAS)):
        sub = _achar_alias(t, PASTAS)
        if sub:
            caminho = os.path.join(os.path.expanduser("~"), sub)
            if _start(caminho):
                return f"Abrindo a pasta {sub}, {user}."
            return f"Não achei a pasta {sub}, {user}."

    # --- Fechar aplicativo ---
    if re.search(rf"{_FECHAR}\b", t):
        exe = _achar_alias(t, FECHAR)
        if exe:
            try:
                r = subprocess.run(["taskkill", "/IM", exe, "/F"],
                                   creationflags=_NOWIN, capture_output=True)
                if r.returncode == 0:
                    return f"Fechado, {user}."
                return f"O {exe.replace('.exe', '')} não estava aberto, {user}."
            except Exception:  # noqa: BLE001
                return f"Não consegui fechar, {user}."

    # --- Abrir aplicativo ---
    if re.search(rf"{_ABRIR}\b", t):
        token = _achar_alias(t, APPS)
        generico = re.search(r"\b(programa|aplicativo|app|aplicacao)\b", t)
        if token:
            if _start(token):
                return f"Abrindo, {user}."
            return f"Não consegui abrir, {user}."
        if generico:
            # "abre o programa X": pega a palavra após programa/aplicativo/app.
            m = re.search(r"\b(?:programa|aplicativo|app|aplicacao)\s+(?:o\s+|a\s+)?"
                          r"([a-z0-9 ._-]+)$", t)
            alvo = (m.group(1).strip() if m else "").strip()
            if alvo and _start(alvo):
                return f"Abrindo {alvo}, {user}."

    return None  # não é comando de controle -> segue na cadeia
