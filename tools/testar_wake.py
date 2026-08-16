"""
Monitor AO VIVO da wake word (openWakeWord).

Mostra em tempo real o nível do áudio e a PONTUAÇÃO de confiança do modelo
para "Ei Jarvis". Diferente do Vosk, aqui não há transcrição nem aliases:
o modelo devolve direto um número de 0 a 1.

Fale "EI JARVIS" algumas vezes e observe a pontuação subir. Ctrl+C encerra.

Uso (a partir da raiz do projeto):
    .venv\\Scripts\\python.exe tools\\testar_wake.py
"""

import audioop
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import numpy as np
import pyaudio
from openwakeword.model import Model

from config import settings
from core.wakeword import amplificar

RATE, BLOCO = 16000, 1280


def barra(v: float, largura: int = 30) -> str:
    n = min(largura, int(largura * v))
    return "█" * n + "·" * (largura - n)


def main() -> None:
    print("\n" + "=" * 68)
    print(" MONITOR DA WAKE WORD — diga 'EI JARVIS' (Ctrl+C sai)")
    print("=" * 68)
    print(f" modelo : {settings.OWW_MODELO}")
    print(f" limiar : {settings.OWW_LIMIAR}  (pontuação acima disso = detecta)")
    print("-" * 68)

    modelo = Model(wakeword_models=[settings.OWW_MODELO],
                   inference_framework="onnx")
    pa = pyaudio.PyAudio()
    stream = pa.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True,
                     frames_per_buffer=BLOCO,
                     input_device_index=settings.MIC_DEVICE_INDEX)
    stream.start_stream()

    deteccoes = 0
    melhor = 0.0
    ultimo_print = 0.0
    try:
        while True:
            bruto = stream.read(BLOCO, exception_on_overflow=False)
            nivel = audioop.rms(bruto, 2)
            bruto = amplificar(bruto)
            notas = modelo.predict(np.frombuffer(bruto, dtype=np.int16))
            nota = max(notas.values(), default=0.0)
            melhor = max(melhor, nota)

            if nota >= settings.OWW_LIMIAR:
                deteccoes += 1
                print(f"\n  ✅ DETECTOU!  confiança {nota:.2f}  {barra(nota)}")
                modelo.reset()          # evita disparar várias vezes seguidas
                time.sleep(0.5)
            elif time.time() - ultimo_print > 0.4:
                print(f"  nível {nivel:5d} | confiança {nota:.2f} {barra(nota)}",
                      end="\r", flush=True)
                ultimo_print = time.time()
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop_stream()
        stream.close()
        pa.terminate()
        print("\n\n" + "=" * 68)
        print(f" detecções: {deteccoes} | melhor confiança vista: {melhor:.2f}")
        if deteccoes:
            print(" ✔ Funcionando! Pode usar o main.py.")
        elif melhor > 0.2:
            print(" ⚠ Chegou perto mas não passou do limiar.")
            print(f"   Reduza OWW_LIMIAR em config/settings.py para "
                  f"{max(0.15, melhor - 0.1):.2f} e teste de novo.")
        else:
            print(" ✗ Não reconheceu. Confirme que você disse 'EI JARVIS'")
            print("   (a palavra deste modelo inclui o 'ei' antes).")
        print()


if __name__ == "__main__":
    main()
