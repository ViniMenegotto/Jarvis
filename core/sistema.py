"""
Ações do sistema operacional (desligar o computador, etc.).

O desligamento em si é feito pelo tools/desligar.bat (shutdown do Windows),
com um atraso de alguns segundos para o JARVIS terminar de falar antes.
Sempre chamado APÓS a confirmação "sim" (ver o fluxo em core/assistant.py).
"""

import os
import subprocess

from config import settings


def _bat(nome: str) -> str:
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "tools", nome)


def _rodar_bat(nome: str, *args: str) -> bool:
    """Executa um .bat de tools/ em segundo plano. True se conseguiu iniciar."""
    bat = _bat(nome)
    if not os.path.isfile(bat):
        return False
    try:
        subprocess.Popen(
            ["cmd", "/c", bat, *args],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:  # noqa: BLE001
        return False


def desligar() -> str:
    """Agenda o desligamento do computador. Retorna a fala de despedida."""
    user = settings.USER_TITLE
    if not _rodar_bat("desligar.bat", str(settings.SHUTDOWN_DELAY)):
        return f"Não consegui desligar, {user}."
    return f"Desligando em instantes, {user}. Até logo."


def reiniciar() -> str:
    """Agenda o reinício do computador."""
    user = settings.USER_TITLE
    if not _rodar_bat("reiniciar.bat", str(settings.SHUTDOWN_DELAY)):
        return f"Não consegui reiniciar, {user}."
    return f"Reiniciando em instantes, {user}."


def suspender() -> str:
    """Suspende (coloca para dormir) o computador — sem atraso."""
    user = settings.USER_TITLE
    if not _rodar_bat("suspender.bat"):
        return f"Não consegui suspender, {user}."
    return f"Suspendendo, {user}. Até já."


def cancelar_desligamento() -> str:
    """Aborta um desligamento agendado (shutdown /a)."""
    user = settings.USER_TITLE
    try:
        subprocess.run(["shutdown", "/a"], creationflags=getattr(
            subprocess, "CREATE_NO_WINDOW", 0), check=False)
    except Exception:  # noqa: BLE001
        pass
    return f"Desligamento cancelado, {user}."
