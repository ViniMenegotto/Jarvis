"""
JARVIS — ponto de entrada.

Sobe o HUD (PySide6) e o assistente numa thread separada.
Uso:
    python main.py
"""

import os
import sys

from dotenv import load_dotenv

# Ao iniciar pelo autostart (pythonw, sem console), sys.stdout/stderr são None
# e qualquer print() do JARVIS quebraria. Nesse caso, mandamos os logs para um
# arquivo (também útil para depurar o início automático). Com console, só
# forçamos UTF-8 (o cmd do Windows é cp1252 e quebra com emoji/acento).
if sys.stdout is None or sys.stderr is None:
    _logdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(_logdir, exist_ok=True)
    _log = open(os.path.join(_logdir, "jarvis.log"), "a",
                encoding="utf-8", errors="replace", buffering=1)
    if sys.stdout is None:
        sys.stdout = _log
    if sys.stderr is None:
        sys.stderr = _log
else:
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

# Carrega OPENAI_API_KEY / OPENAI_MODEL do .env antes de tudo.
load_dotenv()

from PySide6.QtWidgets import QApplication  # noqa: E402  (após load_dotenv)

from ui.window import JarvisWindow  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    window = JarvisWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - registra QUALQUER falha de boot
        import traceback
        traceback.print_exc()
        try:
            _dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
            os.makedirs(_dir, exist_ok=True)
            with open(os.path.join(_dir, "jarvis.log"), "a", encoding="utf-8") as f:
                f.write("\n[ERRO FATAL NO BOOT]\n")
                traceback.print_exc(file=f)
        except Exception:  # noqa: BLE001
            pass
        raise
