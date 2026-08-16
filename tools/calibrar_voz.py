"""
Calibra o microfone E a wake word para a SUA voz e o SEU ambiente.

Mede o ruído do ambiente, a energia da sua fala normal, descobre o que o
motor offline "ouve" quando você diz JARVIS, e testa a transcrição de um
comando inteiro. No fim, imprime os valores prontos para colar no
config/settings.py.

Uso (a partir da raiz do projeto):
    .venv\\Scripts\\python.exe tools\\calibrar_voz.py
"""

import audioop
import json
import os
import sys
import time
import unicodedata
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import speech_recognition as sr

from config import settings

RATE, CHUNK = 16000, 1024


def _norm(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def medir(source, segundos: float) -> tuple[int, int, bytes]:
    """Lê áudio por N segundos e devolve (energia média, energia máxima, pcm)."""
    quadros, energias = [], []
    fim = time.time() + segundos
    while time.time() < fim:
        dados = source.stream.read(CHUNK, exception_on_overflow=False)
        quadros.append(dados)
        energias.append(audioop.rms(dados, 2))
    if not energias:
        return 0, 0, b""
    return int(sum(energias) / len(energias)), max(energias), b"".join(quadros)


def barra(valor: int, teto: int = 3000) -> str:
    n = min(40, int(40 * valor / teto))
    return "█" * n + "·" * (40 - n)


def main() -> None:
    r = sr.Recognizer()
    mic = sr.Microphone(device_index=settings.MIC_DEVICE_INDEX, sample_rate=RATE)

    print("\n" + "=" * 62)
    print(" CALIBRAÇÃO DE VOZ DO JARVIS")
    print("=" * 62)

    with mic as source:
        # ---------------------------------------------------------- silêncio
        print("\n[1/4] Meça o SILÊNCIO — fique quieto por 3 segundos...")
        time.sleep(1)
        print("      medindo...", flush=True)
        sil_med, sil_max, _ = medir(source, 3)
        print(f"      ruído médio : {sil_med:5d}  {barra(sil_med)}")
        print(f"      ruído pico  : {sil_max:5d}")

        # -------------------------------------------------------------- fala
        print("\n[2/4] Agora FALE NORMALMENTE por 4 segundos.")
        print('      (ex.: "testando um dois três, aqui é o Vinicius")')
        input("      Tecle ENTER quando estiver pronto...")
        print("      FALE AGORA!", flush=True)
        fala_med, fala_max, _ = medir(source, 4)
        print(f"      fala média  : {fala_med:5d}  {barra(fala_med)}")
        print(f"      fala pico   : {fala_max:5d}")

    # limiar recomendado: bem acima do ruído, bem abaixo da fala
    if fala_med <= sil_med:
        limiar = max(150, sil_med + 100)
        aviso = ("  ⚠ Sua fala ficou no mesmo nível do ruído. Aumente o volume "
                 "do microfone no Windows ou aproxime-se dele.")
    else:
        limiar = int(sil_med + (fala_med - sil_med) * 0.35)
        limiar = max(120, min(limiar, 2000))
        aviso = ""

    # --------------------------------------------------------------- wake word
    print("\n[3/4] WAKE WORD — vou gravar você dizendo JARVIS 5 vezes.")
    ouvidos: list[str] = []
    try:
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        modelo = Model(os.path.abspath(settings.VOSK_MODEL_PATH))
        with mic as source:
            for i in range(1, 6):
                input(f"      [{i}/5] Tecle ENTER e diga: JARVIS ...")
                rec = KaldiRecognizer(modelo, RATE)
                _, _, pcm = medir(source, 2.0)
                rec.AcceptWaveform(pcm)
                txt = json.loads(rec.FinalResult()).get("text", "").strip()
                print(f"            modelo ouviu: {txt!r}")
                ouvidos.extend(txt.split())
    except Exception as exc:  # noqa: BLE001
        print(f"      (pulado: {exc})")

    # ------------------------------------------------------------- comando real
    print("\n[4/4] TESTE FINAL — fale um comando inteiro.")
    print('      (ex.: "toque uma música" ou "o que eu tenho hoje")')
    input("      Tecle ENTER e fale logo em seguida...")
    r.energy_threshold = limiar
    r.dynamic_energy_threshold = False
    r.pause_threshold = settings.SILENCE_PAUSE
    transcricao = None
    try:
        with mic as source:
            audio = r.listen(source, timeout=8, phrase_time_limit=12)
        transcricao = r.recognize_google(audio, language=settings.STT_LANGUAGE)
    except sr.WaitTimeoutError:
        transcricao = "(não detectei you falando — limiar ainda alto?)"
    except sr.UnknownValueError:
        transcricao = "(captei áudio, mas não entendi as palavras)"
    except Exception as exc:  # noqa: BLE001
        transcricao = f"(erro: {exc})"
    print(f"      Entendi: {transcricao!r}")

    # ------------------------------------------------------------- resultado
    print("\n" + "=" * 62)
    print(" COLE ISTO NO config/settings.py")
    print("=" * 62)
    print(f"\nMIC_ENERGY_THRESHOLD = {limiar}")
    print(f"MIC_ENERGY_MAX = {max(limiar, settings.MIC_ENERGY_MAX)}")
    if aviso:
        print(aviso)

    if ouvidos:
        cont = Counter(_norm(t) for t in ouvidos)
        sugeridos = [w for w, _ in cont.most_common() if len(w) > 2]
        atuais = [_norm(a) for a in settings.WAKE_WORD_ALIASES]
        novos = [s for s in sugeridos if s not in atuais]
        print(f"\n# o modelo associou estas palavras à sua voz dizendo 'Jarvis':")
        print(f"#   {dict(cont)}")
        if novos:
            lista = settings.WAKE_WORD_ALIASES + novos
            print("WAKE_WORD_ALIASES = " + json.dumps(lista, ensure_ascii=False))
        else:
            print("# (os aliases atuais já cobrem sua voz — nada a mudar)")
    print()


if __name__ == "__main__":
    main()
