"""
Texto -> voz (TTS) do JARVIS.

CADEIA de motores (settings.TTS_ENGINE + TTS_FALLBACKS), do melhor ao mais
simples. O JARVIS usa o primeiro que funcionar; se um falhar (sem chave, cota
estourada, sem internet), cai para o próximo — nunca fica mudo.

  - "elevenlabs": a mais realista. Precisa de ELEVENLABS_API_KEY; cota mensal.
  - "edge":       Microsoft Edge TTS. Voz masculina PT natural, GRÁTIS e sem
                  cadastro. Reserva ideal quando a cota do ElevenLabs acaba.
  - "pyttsx3":    offline total, porém robótico.

Um motor que falha com erro PERMANENTE (cota/autenticação) é "rebaixado" pelo
resto da sessão, para não tentar de novo e adicionar latência a cada resposta.

O áudio (mp3) é tocado pelo MCI do próprio Windows (via ctypes) — sem depender
de biblioteca de player.
"""

import asyncio
import os
import tempfile
import threading

from config import settings

try:
    import pyttsx3
    _PYTTSX3_OK = True
except Exception:  # noqa: BLE001
    _PYTTSX3_OK = False

try:
    from elevenlabs.client import ElevenLabs
    _ELEVEN_OK = True
except Exception:  # noqa: BLE001
    _ELEVEN_OK = False

try:
    import edge_tts
    _EDGE_OK = True
except Exception:  # noqa: BLE001
    _EDGE_OK = False


# --------------------------------------------------------------- player (MCI)
_mci_lock = threading.Lock()


_MCI_ALIAS = "jarvis_tts"


def _tocar_arquivo(caminho: str) -> None:
    """Toca um mp3/wav usando o MCI do Windows e espera terminar."""
    from ctypes import windll

    with _mci_lock:
        try:
            windll.winmm.mciSendStringW(
                f'open "{caminho}" type mpegvideo alias {_MCI_ALIAS}',
                None, 0, None)
            # 'play ... wait' bloqueia até a faixa acabar OU até outra thread
            # mandar 'stop {alias}' (ver parar_reproducao) — é o que permite
            # interromper a fala do JARVIS no meio (barge-in).
            windll.winmm.mciSendStringW(f"play {_MCI_ALIAS} wait", None, 0, None)
        finally:
            windll.winmm.mciSendStringW(f"close {_MCI_ALIAS}", None, 0, None)


def parar_reproducao() -> None:
    """
    Interrompe imediatamente a fala que estiver tocando pelo MCI.

    Chamável de OUTRA thread (não pega o _mci_lock de propósito): manda um
    'stop' pelo alias, o que faz o 'play ... wait' retornar e a fala parar.
    """
    from ctypes import windll
    try:
        windll.winmm.mciSendStringW(f"stop {_MCI_ALIAS}", None, 0, None)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ motores
class _ElevenLabs:
    """Voz realista via ElevenLabs."""

    def __init__(self):
        self.ok = False
        self._client = None
        self._voice_id = None

        if not _ELEVEN_OK:
            print("[TTS] pacote 'elevenlabs' não instalado.")
            return
        chave = os.getenv("ELEVENLABS_API_KEY", "").strip()
        if not chave:
            print("[TTS] ELEVENLABS_API_KEY ausente no .env — usando voz offline.")
            return

        try:
            self._client = ElevenLabs(api_key=chave)
            self._voice_id = self._resolver_voz()
            self.ok = True
        except Exception as exc:  # noqa: BLE001
            print(f"[TTS] Falha ao iniciar ElevenLabs: {exc}")

    def _resolver_voz(self) -> str:
        """Acha o id da voz pelo nome configurado; usa o id de reserva se falhar."""
        alvo = (settings.ELEVENLABS_VOICE or "").strip().lower()
        try:
            for v in self._client.voices.get_all().voices:
                if (v.name or "").strip().lower() == alvo:
                    return v.voice_id
        except Exception:  # noqa: BLE001
            pass
        return settings.ELEVENLABS_VOICE_ID

    def speak(self, texto: str) -> None:
        audio = self._client.text_to_speech.convert(
            voice_id=self._voice_id,
            text=texto,
            model_id=settings.ELEVENLABS_MODEL,
            output_format=settings.ELEVENLABS_OUTPUT,
            voice_settings={
                "stability": settings.ELEVENLABS_STABILITY,
                "similarity_boost": settings.ELEVENLABS_SIMILARITY,
            },
        )
        # A resposta é um iterador de bytes.
        dados = b"".join(audio) if not isinstance(audio, bytes) else audio

        caminho = os.path.join(tempfile.gettempdir(), "jarvis_fala.mp3")
        with open(caminho, "wb") as f:
            f.write(dados)
        try:
            _tocar_arquivo(caminho)
        finally:
            try:
                os.remove(caminho)
            except OSError:
                pass


class _Pyttsx3:
    """Voz offline do Windows (SAPI5). Reserva."""

    def __init__(self):
        self.ok = False
        self._engine = None
        if not _PYTTSX3_OK:
            return
        try:
            self._engine = pyttsx3.init()
            self._engine.setProperty("rate", settings.TTS_RATE)
            self._engine.setProperty("volume", settings.TTS_VOLUME)
            self._escolher_voz()
            self.ok = True
        except Exception as exc:  # noqa: BLE001
            print(f"[TTS] Falha ao iniciar pyttsx3: {exc}")

    def _escolher_voz(self) -> None:
        try:
            hints = [h.lower() for h in settings.TTS_PREFERRED_VOICE_HINTS]
            for v in self._engine.getProperty("voices"):
                blob = f"{v.name} {getattr(v, 'id', '')}".lower()
                if any(h in blob for h in hints):
                    self._engine.setProperty("voice", v.id)
                    return
        except Exception:  # noqa: BLE001
            pass

    def speak(self, texto: str) -> None:
        self._engine.say(texto)
        self._engine.runAndWait()


class _EdgeTTS:
    """Voz neural da Microsoft (Edge). Grátis, sem chave, precisa de internet."""

    def __init__(self):
        self.ok = _EDGE_OK
        if not _EDGE_OK:
            print("[TTS] pacote 'edge-tts' não instalado.")

    def speak(self, texto: str) -> None:
        caminho = os.path.join(tempfile.gettempdir(), "jarvis_fala_edge.mp3")

        async def _gerar():
            com = edge_tts.Communicate(
                texto, settings.EDGE_VOICE,
                rate=settings.EDGE_RATE, pitch=settings.EDGE_PITCH)
            await com.save(caminho)

        asyncio.run(_gerar())
        try:
            _tocar_arquivo(caminho)
        finally:
            try:
                os.remove(caminho)
            except OSError:
                pass


def _erro_permanente(exc: Exception) -> bool:
    """
    True se o erro indica que o motor não vai funcionar nesta sessão
    (cota estourada, chave inválida, etc.) — aí ele é rebaixado.
    """
    t = str(exc).lower()
    marcas = ("quota", "401", "unauthorized", "invalid_api_key",
              "unusual activity", "free tier", "limit", "credits")
    return any(m in t for m in marcas)


# ------------------------------------------------------------------ fachada
_FABRICAS = {
    "elevenlabs": _ElevenLabs,
    "edge": _EdgeTTS,
    "pyttsx3": _Pyttsx3,
}


class Speaker:
    def __init__(self):
        self.enabled = settings.SPEAK_RESPONSES
        self._cadeia: list[tuple[str, object]] = []
        self._inicio = 0            # índice do motor primário atual
        self.motor = "nenhum"
        self._interrompido = False  # True quando o barge-in pede para parar

        if not self.enabled:
            return

        # Monta a ordem: o escolhido primeiro, depois as reservas (sem repetir).
        ordem, vistos = [], set()
        for nome in [settings.TTS_ENGINE, *settings.TTS_FALLBACKS]:
            nome = (nome or "").lower()
            if nome in _FABRICAS and nome not in vistos:
                ordem.append(nome)
                vistos.add(nome)

        for nome in ordem:
            motor = _FABRICAS[nome]()
            if getattr(motor, "ok", False):
                self._cadeia.append((nome, motor))

        if not self._cadeia:
            print("[TTS] Nenhum motor de voz disponível — seguindo só em texto.")
            self.enabled = False
            return
        self.motor = self._cadeia[0][0]
        reservas = ", ".join(n for n, _ in self._cadeia[1:]) or "nenhuma"
        print(f"[TTS] Voz: {self.motor} (reservas: {reservas})")

    def speak(self, texto: str) -> None:
        """
        Fala o texto (bloqueante). Tenta os motores em ordem; se o primário
        falhar por cota/chave, é rebaixado e o próximo vira o primário.
        """
        if not self.enabled or not texto:
            return

        self._interrompido = False
        for i in range(self._inicio, len(self._cadeia)):
            nome, motor = self._cadeia[i]
            try:
                motor.speak(texto)
                return
            except Exception as exc:  # noqa: BLE001
                if self._interrompido:
                    return  # parada pedida (barge-in): não cai para outro motor
                print(f"[TTS] Motor '{nome}' falhou: {str(exc)[:110]}")
                # Erro permanente no primário -> rebaixa e não tenta mais.
                if i == self._inicio and _erro_permanente(exc):
                    self._inicio = i + 1
                    if self._inicio < len(self._cadeia):
                        self.motor = self._cadeia[self._inicio][0]
                        print(f"[TTS] Trocando a voz para '{self.motor}'.")
                # segue para o próximo motor da cadeia

    def stop(self) -> None:
        """
        Interrompe a fala atual (usado no barge-in). Para o player do Windows
        (ElevenLabs/Edge) e também o pyttsx3, se for o motor ativo.
        """
        self._interrompido = True
        parar_reproducao()  # para qualquer áudio tocando pelo MCI
        try:
            nome, motor = self._cadeia[self._inicio]
            if nome == "pyttsx3":
                eng = getattr(motor, "_engine", None)
                if eng is not None:
                    eng.stop()
        except Exception:  # noqa: BLE001
            pass
