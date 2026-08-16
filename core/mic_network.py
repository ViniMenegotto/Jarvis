"""
Microfone via rede — recebe áudio de um microfone remoto por UDP e o entrega
tanto para a wake word (core/wakeword.py) quanto para o STT (core/stt.py),
no lugar do microfone local (PyAudio).

O emissor remoto envia PCM 16-bit, mono, 16 kHz em pacotes UDP. Aqui um thread
recebe continuamente para um buffer; os consumidores leem blocos como leriam
de um stream de microfone comum:

  - a wake word chama `NetworkMic.read(n_amostras)` em laço;
  - o STT usa `audio_source()`, um `speech_recognition.AudioSource` que
    encapsula o mesmo buffer — assim `recognizer.listen(source)` funciona sem
    mudança na lógica de VAD.

Só existe UMA instância (singleton via `get_mic()`): há um único stream de
rede e a wake word e o STT o usam em momentos distintos (a wake word solta o
microfone quando detecta, o STT grava o comando em seguida).
"""

import socket
import threading
import time

from config import settings

_SAMPLE_RATE = 16000
_SAMPLE_WIDTH = 2  # int16 = 2 bytes por amostra
_LEITURA_TIMEOUT = 1.0  # s: se não chegar áudio, devolve silêncio


class NetworkMic:
    """Recebe o áudio de rede por UDP e serve blocos aos consumidores."""

    def __init__(self, port: int | None = None):
        self.port = port or settings.MIC_REDE_PORT
        self._buf = bytearray()
        self._cond = threading.Condition()
        # Teto do buffer (~1s): descarta o mais antigo para não acumular
        # latência quando ninguém está lendo (ex.: durante a transcrição).
        self._max_bytes = _SAMPLE_RATE * _SAMPLE_WIDTH
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self.recebendo = False  # True após o 1º pacote recebido

    def start(self) -> None:
        """Abre o socket UDP e inicia o thread receptor (idempotente)."""
        if self._running:
            return
        try:
            # SEM SO_REUSEADDR de propósito: se outra instância do JARVIS já
            # estiver na porta, queremos FALHAR aqui (aviso claro) e não dividir
            # a porta silenciosamente — no Windows os pacotes iriam para só uma
            # das duas, causando "microfone mudo" difícil de diagnosticar.
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("0.0.0.0", self.port))
            sock.settimeout(0.5)
        except Exception as exc:  # noqa: BLE001
            print(f"[MIC-REDE] Falha ao abrir a porta {self.port} "
                  f"(outra instância do JARVIS aberta?): {exc}")
            return
        self._sock = sock
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        print(f"[MIC-REDE] Ouvindo o microfone de rede na porta {self.port}.")

    def _loop(self) -> None:
        while self._running:
            try:
                data, _ = self._sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                # No Windows, um "porta inacessível" (ICMP) pode gerar
                # WSAECONNRESET aqui. Se ainda estamos rodando, é transitório:
                # seguimos escutando. Se foi o stop() que fechou o socket, sai.
                if not self._running:
                    break
                continue
            if not data:
                continue
            with self._cond:
                if not self.recebendo:
                    self.recebendo = True
                    print("[MIC-REDE] Recebendo áudio de rede.")
                self._buf.extend(data)
                excedente = len(self._buf) - self._max_bytes
                if excedente > 0:
                    del self._buf[:excedente]
                self._cond.notify_all()

    def flush(self) -> None:
        """Descarta o áudio acumulado (chamado antes de uma nova escuta)."""
        with self._cond:
            self._buf.clear()

    def read(self, n_frames: int) -> bytes:
        """
        Lê exatamente `n_frames` amostras (bloqueante, com timeout).

        Se não chegar áudio, completa com silêncio depois de _LEITURA_TIMEOUT
        — assim a wake word não trava e o STT expira normalmente.
        """
        need = n_frames * _SAMPLE_WIDTH
        out = bytearray()
        with self._cond:
            limite = time.monotonic() + _LEITURA_TIMEOUT
            while len(out) < need and self._running:
                if self._buf:
                    take = min(need - len(out), len(self._buf))
                    out.extend(self._buf[:take])
                    del self._buf[:take]
                    limite = time.monotonic() + _LEITURA_TIMEOUT  # reinicia
                else:
                    restante = limite - time.monotonic()
                    if restante <= 0:
                        break
                    self._cond.wait(timeout=restante)
        if len(out) < need:
            out.extend(b"\x00" * (need - len(out)))  # silêncio
        return bytes(out)

    def stop(self) -> None:
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:  # noqa: BLE001
                pass


_mic: NetworkMic | None = None
_fonte_resolvida: str | None = None


def get_mic() -> NetworkMic:
    """Devolve o microfone de rede (singleton), já iniciado."""
    global _mic
    if _mic is None:
        _mic = NetworkMic()
    _mic.start()
    return _mic


def resolver_fonte() -> str:
    """
    Resolve settings.MIC_FONTE para "rede" ou "local".

    "rede"/"local" passam direto. "auto" liga o receptor de rede e espera até
    settings.MIC_AUTO_ESPERA segundos por um pacote: se chegar, usa "rede";
    senão, cai para "local" (microfone do PC). O resultado é decidido UMA vez e
    memorizado, para a wake word e o STT usarem a mesma fonte.
    """
    global _fonte_resolvida
    if _fonte_resolvida is not None:
        return _fonte_resolvida

    modo = (settings.MIC_FONTE or "local").lower()
    if modo == "rede":
        _fonte_resolvida = "rede"
        return _fonte_resolvida
    if modo != "auto":
        _fonte_resolvida = "local"
        return _fonte_resolvida

    # modo automático: procura um emissor na rede por alguns segundos
    espera = getattr(settings, "MIC_AUTO_ESPERA", 3.0)
    print(f"[MIC] Auto: procurando o microfone de rede por {espera:.0f}s...")
    mic = get_mic()
    limite = time.monotonic() + espera
    while time.monotonic() < limite:
        if mic.recebendo:
            _fonte_resolvida = "rede"
            print("[MIC] Auto: emissor encontrado — usando o microfone de rede.")
            return _fonte_resolvida
        time.sleep(0.1)

    # não veio nada: libera a porta e usa o microfone do PC
    mic.stop()
    _fonte_resolvida = "local"
    print("[MIC] Auto: nada na rede — usando o microfone do PC.")
    return _fonte_resolvida


def audio_source():
    """
    Devolve um `speech_recognition.AudioSource` que lê do microfone de rede,
    para o STT usar `with source: recognizer.listen(source)` sem alterações.
    """
    import speech_recognition as sr

    mic = get_mic()

    class _Stream:
        def read(self, size: int) -> bytes:
            return mic.read(size)

    class NetworkAudioSource(sr.AudioSource):
        def __init__(self):
            self.SAMPLE_RATE = _SAMPLE_RATE
            self.SAMPLE_WIDTH = _SAMPLE_WIDTH
            self.CHUNK = 1024
            self.stream = None

        def __enter__(self):
            mic.start()
            mic.flush()
            self.stream = _Stream()
            return self

        def __exit__(self, *args):
            self.stream = None

    return NetworkAudioSource()
