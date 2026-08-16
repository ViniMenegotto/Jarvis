"""
Descobre QUAL microfone capta melhor a sua voz.

Grava alguns segundos em cada dispositivo de entrada enquanto você fala e
mostra o nível captado. No fim, recomenda o melhor e informa o valor de
MIC_DEVICE_INDEX para colar no config/settings.py.

Útil para identificar um headset (que costuma captar MUITO mais forte que o
microfone interno do notebook).

Uso (a partir da raiz do projeto):
    .venv\\Scripts\\python.exe tools\\testar_microfones.py
"""

import audioop
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import pyaudio

RATE, CHUNK, SEGUNDOS = 16000, 1024, 3.0


def barra(v: int, teto: int = 4000) -> str:
    n = min(30, int(30 * v / teto))
    return "█" * n + "·" * (30 - n)


def avaliar(nivel: int) -> str:
    if nivel < 150:
        return "❌ fraco demais"
    if nivel < 500:
        return "⚠️  baixo"
    if nivel < 3000:
        return "✅ BOM"
    return "⚠️  muito alto (pode distorcer)"


def main() -> None:
    pa = pyaudio.PyAudio()

    entradas = []
    for i in range(pa.get_device_count()):
        d = pa.get_device_info_by_index(i)
        if d.get("maxInputChannels", 0) > 0:
            entradas.append(d)

    if not entradas:
        print("Nenhum microfone encontrado.")
        pa.terminate()
        return

    print("\n" + "=" * 66)
    print(" TESTE DE MICROFONES — vou gravar em cada um enquanto você fala")
    print("=" * 66)
    print(" Fale a MESMA frase em todos, no mesmo tom e distância.")
    print(' Sugestão: "testando um dois três, aqui é o Vinicius"\n')

    resultados = []
    for d in entradas:
        idx, nome = d["index"], d["name"]
        print(f"\n[{idx}] {nome}")
        input("     Tecle ENTER e comece a falar...")
        try:
            stream = pa.open(format=pyaudio.paInt16, channels=1, rate=RATE,
                             input=True, input_device_index=idx,
                             frames_per_buffer=CHUNK)
        except Exception as exc:  # noqa: BLE001
            print(f"     (não deu para abrir: {str(exc)[:60]})")
            continue

        niveis = []
        fim = time.time() + SEGUNDOS
        print("     FALE!", end="", flush=True)
        while time.time() < fim:
            try:
                dados = stream.read(CHUNK, exception_on_overflow=False)
            except Exception:  # noqa: BLE001
                break
            niveis.append(audioop.rms(dados, 2))
        stream.stop_stream()
        stream.close()

        if not niveis:
            print("  (sem áudio)")
            continue
        medio = int(sum(niveis) / len(niveis))
        pico = max(niveis)
        print(f"\r     média:{medio:5d} pico:{pico:5d} {barra(pico)} {avaliar(pico)}")
        resultados.append((pico, medio, idx, nome))

    pa.terminate()

    if not resultados:
        print("\nNenhum dispositivo captou áudio.")
        return

    # Ordena pela MÉDIA, não pelo pico: um pico alto pode ser só um estalo,
    # enquanto a média mostra se a voz foi captada de forma consistente.
    resultados.sort(key=lambda r: r[1], reverse=True)
    pico, medio, idx, nome = resultados[0]

    print("\n" + "=" * 66)
    print(" RANKING (maior MÉDIA = capta a voz de forma consistente)")
    print("=" * 66)
    for p, m, i, n in resultados:
        alerta = "  ⚠ pico alto x média baixa = estouro/ruído" if p > m * 8 else ""
        print(f"  média {m:5d} | pico {p:5d} | [{i}] {n[:36]}{alerta}")

    print(f"\n>>> MELHOR: [{idx}] {nome}")
    print("\nCole no config/settings.py:")
    print(f"\nMIC_DEVICE_INDEX = {idx}")
    if pico > 2000:
        print("\n✔ Sinal forte — dá para reduzir o ganho por software:")
        print("MIC_GANHO_MAX = 6.0")
    print()


if __name__ == "__main__":
    main()
