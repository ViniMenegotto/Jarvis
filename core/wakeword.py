"""
Wake word — escuta contínua OFFLINE.

Três motores, mesma interface (available / wait() / stop() / close()):

  - openWakeWord (PADRÃO): classificador dedicado num modelo ONNX de ~1MB.
    Só responde "soou como 'hey jarvis'? sim/não" — não transcreve nada.
    Grátis, sem cadastro. Palavra: "Ei Jarvis".
  - Porcupine: excelente e aceita só "Jarvis", mas exige AccessKey.
  - Vosk: transcreve tudo e compara com aliases fonéticos.

POR QUE O PADRÃO MUDOU (medido em 23/07/2026 nesta máquina):
o Vosk precisava de 1,41x o tempo real para processar o áudio (CPU de 2
núcleos, de 2013). Ele não acompanhava, o buffer estourava e pedaços da
palavra eram perdidos — por isso a detecção falhava no uso real, mesmo com
o microfone bom. O openWakeWord é ordens de magnitude mais leve.

A factory create_wake_word() escolhe pelo settings.WAKE_ENGINE e cai para
outro motor sozinho se o escolhido não puder iniciar.

Enquanto espera a wake word, este módulo é dono do microfone. Ao detectar,
ele libera o microfone para o Listener (core/stt.py) capturar o comando.
"""

import audioop
import difflib
import json
import os
import unicodedata

from config import settings


def amplificar(pcm: bytes, largura: int = 2) -> bytes:
    """
    Normaliza o volume do áudio captado.

    Microfone fraco entrega picos baixíssimos (ex.: 60 em vez de 1500) e o
    reconhecimento vira adivinhação. Aqui medimos o pico e multiplicamos até
    MIC_PICO_ALVO, limitado por MIC_GANHO_MAX para não estourar/chiar.
    """
    if not settings.MIC_GANHO_ATIVO or not pcm:
        return pcm
    try:
        pico = audioop.max(pcm, largura)
        # Piso de silêncio: sem isso, um trecho mudo seria amplificado ao
        # máximo e viraria ruído alto — atrapalhando o reconhecimento.
        if pico < settings.MIC_PISO_SILENCIO:
            return pcm
        fator = min(settings.MIC_PICO_ALVO / pico, settings.MIC_GANHO_MAX)
        if fator <= 1.05:
            return pcm
        return audioop.mul(pcm, largura, fator)
    except Exception:  # noqa: BLE001
        return pcm


def _strip_accents(s: str) -> str:
    """Remove acentos e baixa a caixa, para comparar 'árvores' == 'arvores'."""
    nfkd = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))

try:
    import pyaudio
    from vosk import KaldiRecognizer, Model, SetLogLevel
    _VOSK_OK = True
except Exception:  # noqa: BLE001
    _VOSK_OK = False

try:
    import pvporcupine
    from pvrecorder import PvRecorder
    _PORCUPINE_OK = True
except Exception:  # noqa: BLE001
    _PORCUPINE_OK = False

# Importado no NÍVEL do módulo de propósito. Este import é pesado (~20s no
# boot, disco frio, por causa do scikit-learn) — MAS precisa acontecer na
# THREAD PRINCIPAL: importar essas extensões C dentro da QThread do worker
# TRAVA (conflito com o Qt/QtWebEngine). Por isso, o main.py importa
# core.assistant (que puxa este módulo) na thread principal, DEPOIS que o HUD
# já apareceu — assim não trava a abertura nem congela na thread do worker.
try:
    import numpy as np
    import onnxruntime as _ort
    _ort.set_default_logger_severity(3)   # silencia "Removing initializer"
    from openwakeword.model import Model as _OwwModel
    _OWW_OK = True
except Exception:  # noqa: BLE001
    _OWW_OK = False


def create_wake_word():
    """
    Devolve o detector conforme settings.WAKE_ENGINE.
    Se o escolhido não iniciar, tenta os outros (openwakeword -> vosk).
    """
    engine = (settings.WAKE_ENGINE or "openwakeword").lower()

    tentativas = {
        "openwakeword": OpenWakeWord,
        "porcupine": PorcupineWakeWord,
        "vosk": WakeWord,
    }
    # ordem: o escolhido primeiro, depois os demais como reserva
    ordem = [engine] + [k for k in ("openwakeword", "vosk") if k != engine]

    for nome in ordem:
        classe = tentativas.get(nome)
        if classe is None:
            continue
        det = classe()
        if det.available:
            if nome != engine:
                print(f"[WAKE] Usando {nome} (o motor '{engine}' não iniciou).")
            return det
        det.close()

    print("[WAKE] Nenhum motor de wake word disponível.")
    return WakeWord()   # devolve indisponível, mas com a interface completa

_SAMPLE_RATE = 16000
_CHUNK = 4000  # ~0.25s por leitura -> baixa latência de detecção


class WakeWord:
    def __init__(self):
        self.available = _VOSK_OK
        self._model = None
        self._pa = None
        self._stop = False

        if not self.available:
            print("[WAKE] Vosk/PyAudio indisponível — wake word desligada.")
            return

        model_path = os.path.abspath(settings.VOSK_MODEL_PATH)
        if not os.path.isdir(model_path):
            print(f"[WAKE] Modelo Vosk não encontrado em {model_path} — "
                  "wake word desligada. Veja o README.")
            self.available = False
            return

        try:
            SetLogLevel(-1)  # silencia o log verboso do Vosk
            self._model = Model(model_path)
            self._pa = pyaudio.PyAudio()
        except Exception as exc:  # noqa: BLE001
            print(f"[WAKE] Falha ao iniciar Vosk: {exc}")
            self.available = False

    def _new_recognizer(self) -> "KaldiRecognizer":
        # Vocabulário LIVRE (sem gramática). O modelo PT não tem "jarvis" no
        # léxico, então gramática restrita só devolveria [unk]. Em vez disso,
        # transcrevemos livremente e comparamos com os aliases fonéticos
        # (ex.: "jarbas", "árvores") — calibrados à sua voz. Ver settings.
        return KaldiRecognizer(self._model, _SAMPLE_RATE)

    def _hit(self, text: str) -> bool:
        if not text:
            return False
        norm = _strip_accents(text)
        aliases = [_strip_accents(a) for a in settings.WAKE_WORD_ALIASES]

        # 1) Casamento exato (substring) — rápido.
        if any(a in norm for a in aliases):
            return True

        # 2) Casamento fonético tolerante: alguma palavra ouvida é "parecida"
        #    o bastante com algum alias? (robusto à variação da sua voz)
        thr = settings.WAKE_WORD_FUZZY
        for token in norm.split():
            for a in aliases:
                if difflib.SequenceMatcher(None, token, a).ratio() >= thr:
                    return True
        return False

    def wait(self, limiar: float | None = None) -> bool:
        """
        Bloqueia ouvindo até detectar a wake word. Devolve True quando detecta,
        ou False se foi pedido para parar (stop()). Abre e fecha o microfone.

        `limiar` é aceito por compatibilidade de interface (barge-in); o Vosk
        usa casamento fonético, então o valor não se aplica aqui.
        """
        if not self.available:
            return False

        self._stop = False
        rec = self._new_recognizer()
        stream = self._pa.open(
            format=pyaudio.paInt16, channels=1, rate=_SAMPLE_RATE,
            input=True, frames_per_buffer=_CHUNK,
        )
        stream.start_stream()

        try:
            while not self._stop:
                data = stream.read(_CHUNK, exception_on_overflow=False)
                data = amplificar(data)      # compensa microfone fraco
                if rec.AcceptWaveform(data):
                    text = json.loads(rec.Result()).get("text", "")
                    if self._hit(text):
                        return True
                else:
                    partial = json.loads(rec.PartialResult()).get("partial", "")
                    if self._hit(partial):
                        return True
            return False
        finally:
            stream.stop_stream()
            stream.close()

    def stop(self) -> None:
        """Sinaliza para sair do wait() (usado ao fechar o app)."""
        self._stop = True

    def close(self) -> None:
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:  # noqa: BLE001
                pass


class PorcupineWakeWord:
    """Wake word via Picovoice Porcupine (palavra 'jarvis' nativa, offline)."""

    def __init__(self):
        self.available = _PORCUPINE_OK
        self._porcupine = None
        self._recorder = None
        self._stop = False

        if not self.available:
            print("[WAKE] pvporcupine/pvrecorder não instalados.")
            return

        access_key = os.getenv("PICOVOICE_ACCESS_KEY", "").strip()
        if not access_key:
            print("[WAKE] PICOVOICE_ACCESS_KEY ausente no .env — Porcupine "
                  "desligado. Pegue a chave grátis em console.picovoice.ai "
                  "(ver README).")
            self.available = False
            return

        try:
            self._porcupine = pvporcupine.create(
                access_key=access_key,
                keywords=[settings.PORCUPINE_KEYWORD],
                sensitivities=[settings.PORCUPINE_SENSITIVITY],
            )
            # device_index=-1 -> microfone padrão do sistema.
            self._recorder = PvRecorder(
                frame_length=self._porcupine.frame_length, device_index=-1
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[WAKE] Falha ao iniciar Porcupine: {exc}")
            self.available = False

    def wait(self, limiar: float | None = None) -> bool:
        """Bloqueia até detectar 'jarvis'. True ao detectar, False se parado.

        `limiar` é aceito por compatibilidade (barge-in); o Porcupine tem a
        própria sensibilidade (PORCUPINE_SENSITIVITY), então não se aplica.
        """
        if not self.available:
            return False

        self._stop = False
        self._recorder.start()
        try:
            while not self._stop:
                pcm = self._recorder.read()
                if self._porcupine.process(pcm) >= 0:
                    return True
            return False
        finally:
            self._recorder.stop()  # libera o microfone para o comando

    def stop(self) -> None:
        self._stop = True

    def close(self) -> None:
        try:
            if self._recorder is not None:
                self._recorder.delete()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._porcupine is not None:
                self._porcupine.delete()
        except Exception:  # noqa: BLE001
            pass


class OpenWakeWord:
    """
    Wake word via openWakeWord (modelo ONNX dedicado, ~1MB).

    Diferente do Vosk, não transcreve nada: para cada bloco de 80ms devolve
    uma pontuação de 0 a 1 de "quão parecido com 'hey jarvis' isso soou".
    Por isso é leve o bastante para rodar junto com o HUD.
    """

    _BLOCO = 1280        # amostras por predição (80ms a 16kHz), exigido pela lib

    def __init__(self):
        from core.mic_network import resolver_fonte
        self._rede = resolver_fonte() == "rede"
        # No modo rede não precisamos do PyAudio (o áudio vem por UDP).
        self.available = _OWW_OK if self._rede else (_OWW_OK and _VOSK_OK)
        self._modelo = None
        self._pa = None
        self._netmic = None
        self._stop = False

        if not _OWW_OK:
            print("[WAKE] openwakeword/onnxruntime não disponíveis.")
            self.available = False
            return

        try:
            # _OwwModel já foi importado no topo (thread principal). Aqui só
            # construímos o modelo — leve e seguro na thread.
            self._modelo = _OwwModel(
                wakeword_models=[settings.OWW_MODELO],
                inference_framework="onnx",
            )
            if self._rede:
                from core.mic_network import get_mic
                self._netmic = get_mic()
                print("[WAKE] openWakeWord pronto (mic via rede) — "
                      "diga 'Ei Jarvis'.")
            else:
                self._pa = pyaudio.PyAudio()
                print("[WAKE] openWakeWord pronto — pode dizer 'Ei Jarvis'.")
        except Exception as exc:  # noqa: BLE001
            print(f"[WAKE] Falha ao iniciar openWakeWord: {str(exc)[:120]}")
            self.available = False

    def wait(self, limiar: float | None = None) -> bool:
        """
        Bloqueia até ouvir a wake word. True ao detectar, False se parado.

        `limiar` sobrescreve settings.OWW_LIMIAR — usado no barge-in com um
        valor mais alto, para a própria voz do JARVIS (captada pelo microfone
        enquanto ele fala) não disparar sozinha.
        """
        if not self.available:
            return False

        lim = limiar if limiar is not None else settings.OWW_LIMIAR
        self._stop = False

        # Modo REDE: lê os blocos do microfone de rede (UDP), sem PyAudio.
        if self._rede:
            self._netmic.flush()
            try:
                while not self._stop:
                    bruto = self._netmic.read(self._BLOCO)
                    bruto = amplificar(bruto)
                    amostras = np.frombuffer(bruto, dtype=np.int16)
                    notas = self._modelo.predict(amostras)
                    if max(notas.values(), default=0.0) >= lim:
                        return True
                return False
            finally:
                try:
                    self._modelo.reset()
                except Exception:  # noqa: BLE001
                    pass

        # Modo LOCAL: microfone do PC via PyAudio.
        stream = self._pa.open(
            format=pyaudio.paInt16, channels=1, rate=_SAMPLE_RATE,
            input=True, frames_per_buffer=self._BLOCO,
            input_device_index=settings.MIC_DEVICE_INDEX,
        )
        stream.start_stream()
        try:
            while not self._stop:
                bruto = stream.read(self._BLOCO, exception_on_overflow=False)
                bruto = amplificar(bruto)          # compensa microfone fraco
                amostras = np.frombuffer(bruto, dtype=np.int16)
                notas = self._modelo.predict(amostras)
                if max(notas.values(), default=0.0) >= lim:
                    return True
            return False
        finally:
            stream.stop_stream()
            stream.close()
            # Zera o histórico interno para a próxima escuta começar limpa.
            try:
                self._modelo.reset()
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        self._stop = True

    def close(self) -> None:
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:  # noqa: BLE001
                pass
