"""Sinais sonoros curtos (feedback de ativação). Usa winsound (nativo Windows)."""

from config import settings

try:
    import winsound
    _WINSOUND = True
except Exception:  # noqa: BLE001
    _WINSOUND = False


def activation_beep() -> None:
    """Bipe curto e agudo, tocado quando a wake word é detectada."""
    if not settings.ACTIVATION_BEEP or not _WINSOUND:
        return
    try:
        # Dois tons rápidos ascendentes, tipo "pronto para ouvir".
        winsound.Beep(880, 90)
        winsound.Beep(1175, 110)
    except Exception:  # noqa: BLE001
        pass
