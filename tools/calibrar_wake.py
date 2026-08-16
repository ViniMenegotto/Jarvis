"""
Calibração da wake word para a SUA voz.

Como "jarvis" não existe no vocabulário do modelo PT do Vosk, o reconhecedor
transcreve a palavra como algo próximo (ex.: "árvores", "jarbas"...). Este
utilitário grava você dizendo "Jarvis" algumas vezes e mostra exatamente o que
o modelo ouve — depois sugere a lista WAKE_WORD_ALIASES para colar no
config/settings.py.

Uso (a partir da raiz do projeto):
    .venv\\Scripts\\python.exe tools\\calibrar_wake.py
"""

import json
import os
import sys
import time
import unicodedata

# Permite rodar a partir de tools/ ou da raiz.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import pyaudio
from vosk import KaldiRecognizer, Model, SetLogLevel

from config import settings

SetLogLevel(-1)
RATE = 16000
CHUNK = 4000
AMOSTRAS = 5
SEG_POR_AMOSTRA = 2.5


def strip_accents(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def main() -> None:
    model_path = os.path.abspath(settings.VOSK_MODEL_PATH)
    if not os.path.isdir(model_path):
        print(f"Modelo Vosk não encontrado em {model_path}. Veja o README.")
        return

    model = Model(model_path)
    pa = pyaudio.PyAudio()
    stream = pa.open(format=pyaudio.paInt16, channels=1, rate=RATE,
                     input=True, frames_per_buffer=CHUNK)

    print("\n=== Calibração da wake word ===")
    print(f'Vou gravar {AMOSTRAS} vezes. A cada "AGORA", diga apenas: JARVIS\n')

    ouvidos: list[str] = []
    try:
        for i in range(1, AMOSTRAS + 1):
            print(f"[{i}/{AMOSTRAS}] Prepare-se...", end="", flush=True)
            time.sleep(0.8)
            print(" AGORA, diga: JARVIS", flush=True)

            rec = KaldiRecognizer(model, RATE)
            stream.start_stream()
            fim = time.time() + SEG_POR_AMOSTRA
            while time.time() < fim:
                data = stream.read(CHUNK, exception_on_overflow=False)
                rec.AcceptWaveform(data)
            stream.stop_stream()

            texto = json.loads(rec.FinalResult()).get("text", "").strip()
            print(f"     -> modelo ouviu: {texto!r}\n")
            if texto:
                ouvidos.extend(texto.split())
    finally:
        stream.close()
        pa.terminate()

    if not ouvidos:
        print("Não captei nada. Verifique o microfone e tente de novo.")
        return

    # Sugere os tokens únicos (sem acento) mais frequentes como aliases.
    from collections import Counter
    contagem = Counter(strip_accents(t) for t in ouvidos)
    sugeridos = [w for w, _ in contagem.most_common()]

    print("=== Resultado ===")
    print("Palavras que o modelo associou à sua voz dizendo 'Jarvis':")
    print("  ", dict(contagem))
    print("\nCole isto em config/settings.py (ajuste se quiser):\n")
    print("WAKE_WORD_ALIASES = " + json.dumps(sugeridos, ensure_ascii=False))
    print()


if __name__ == "__main__":
    main()
