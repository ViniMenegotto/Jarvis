"""
Voz -> texto (STT) para a captura do COMANDO.

Objetivo 1 — detecção de fala/silêncio (VAD):
- começa a gravar quando você começa a falar;
- continua enquanto você fala;
- para sozinho após ~SILENCE_PAUSE segundos de silêncio (não antes),
  mesmo que você fale por muito tempo seguido;
- teto de segurança de COMMAND_MAX_SECONDS para nunca travar.

Isso tudo é feito pelo próprio SpeechRecognition:
- recognizer.pause_threshold  -> silêncio que encerra a frase;
- listen(timeout=...)         -> quanto esperar você COMEÇAR a falar;
- listen(phrase_time_limit=..)-> duração máxima da frase (teto de segurança);
- dynamic_energy_threshold    -> adapta o limiar de "fala" ao ruído do ambiente.

A transcrição em si usa o Google (gratuito). A wake word é offline (core/wakeword.py).
"""

from config import settings

try:
    import speech_recognition as sr
    _SR_OK = True
except Exception:  # noqa: BLE001
    _SR_OK = False


class Listener:
    def __init__(self):
        self.available = _SR_OK
        self._recognizer = None
        self._mic = None

        if not self.available:
            return

        from core.mic_network import resolver_fonte
        rede = resolver_fonte() == "rede"
        try:
            self._recognizer = sr.Recognizer()
            # Silêncio (em segundos) que marca o FIM da frase.
            self._recognizer.pause_threshold = settings.SILENCE_PAUSE
            # O trecho de silêncio guardado antes/depois deve caber no pause.
            self._recognizer.non_speaking_duration = min(
                0.5, settings.SILENCE_PAUSE
            )
            # Adapta-se ao ruído contínuo do ambiente (evita gravar pra sempre).
            self._recognizer.dynamic_energy_threshold = True

            if rede:
                # Microfone de rede (UDP). NÃO usamos PyAudio nem o
                # adjust_for_ambient_noise (que travaria se não houvesse emissor
                # no boot): definimos um limiar inicial e deixamos o
                # dynamic_energy_threshold adaptá-lo ao stream real.
                from core.mic_network import audio_source
                self._mic = audio_source()
                self._recognizer.energy_threshold = (
                    settings.MIC_ENERGY_THRESHOLD or 300)
                if settings.MIC_ENERGY_THRESHOLD is not None:
                    self._recognizer.dynamic_energy_threshold = False
                print("[STT] Microfone via rede.")
            else:
                self._mic = sr.Microphone(device_index=settings.MIC_DEVICE_INDEX)

                if settings.MIC_ENERGY_THRESHOLD is not None:
                    # Valor fixo definido por você (via tools/calibrar_voz.py).
                    self._recognizer.energy_threshold = settings.MIC_ENERGY_THRESHOLD
                    self._recognizer.dynamic_energy_threshold = False
                else:
                    with self._mic as source:
                        self._recognizer.adjust_for_ambient_noise(
                            source, duration=settings.MIC_AJUSTE_RUIDO)
                    # Teto: ambiente barulhento deixaria o limiar alto demais e o
                    # JARVIS só ouviria se você gritasse.
                    if self._recognizer.energy_threshold > settings.MIC_ENERGY_MAX:
                        print(f"[STT] Ruído alto (limiar "
                              f"{self._recognizer.energy_threshold:.0f}) — "
                              f"limitando a {settings.MIC_ENERGY_MAX}.")
                        self._recognizer.energy_threshold = settings.MIC_ENERGY_MAX
        except Exception as exc:  # noqa: BLE001
            print(f"[STT] Microfone indisponível, seguindo em modo texto: {exc}")
            self.available = False

    def listen_command(self, timeout: float | None = None) -> str | None:
        """
        Captura UMA fala inteira com VAD e devolve o texto transcrito
        (ou None se nada foi entendido / você não começou a falar a tempo).

        `timeout` = quanto esperar você COMEÇAR a falar (padrão:
        settings.COMMAND_START_TIMEOUT).
        """
        if not self.available:
            return None

        espera = timeout if timeout is not None else settings.COMMAND_START_TIMEOUT
        try:
            with self._mic as source:
                audio = self._recognizer.listen(
                    source,
                    timeout=espera,                                   # começar a falar
                    phrase_time_limit=settings.COMMAND_MAX_SECONDS,  # teto de segurança
                )
        except sr.WaitTimeoutError:
            return None  # Você não começou a falar dentro do tempo.
        except Exception as exc:  # noqa: BLE001
            print(f"[STT] Erro ao capturar áudio: {exc}")
            return None

        # Compensa microfone fraco antes de transcrever (mesma lógica da wake word).
        try:
            from core.wakeword import amplificar
            bruto = amplificar(audio.get_raw_data(), audio.sample_width)
            audio = sr.AudioData(bruto, audio.sample_rate, audio.sample_width)
        except Exception:  # noqa: BLE001
            pass

        return self._transcrever(audio)

    # ---------------------------------------------------------- transcrição
    def _transcrever(self, audio) -> str | None:
        """
        Converte o áudio em texto usando o motor configurado.
        Whisper (OpenAI) é o padrão; cai para o Google se ele falhar.
        """
        motor = (settings.STT_ENGINE or "google").lower()

        if motor == "whisper":
            try:
                texto = self._recognizer.recognize_openai(
                    audio,
                    model=settings.STT_WHISPER_MODEL,
                    language=settings.STT_LANGUAGE.split("-")[0],  # "pt"
                )
                texto = (texto or "").strip()
                return texto or None
            except sr.UnknownValueError:
                return None
            except Exception as exc:  # noqa: BLE001
                print(f"[STT] Whisper falhou ({str(exc)[:80]}) — usando Google.")

        try:
            return self._recognizer.recognize_google(
                audio, language=settings.STT_LANGUAGE
            )
        except sr.UnknownValueError:
            return None  # Não entendeu o que foi dito.
        except sr.RequestError as exc:
            print(f"[STT] Erro no serviço de reconhecimento: {exc}")
            return None


# ---------------------------------------------------------------------------
# TROCAR PARA WHISPER (OpenAI) — melhor precisão em português:
#
#   from openai import OpenAI
#   client = OpenAI()
#   # grave o áudio (audio.get_wav_data()) num arquivo .wav e então:
#   with open("fala.wav", "rb") as f:
#       txt = client.audio.transcriptions.create(
#           model="whisper-1", file=f, language="pt"
#       ).text
# ---------------------------------------------------------------------------
