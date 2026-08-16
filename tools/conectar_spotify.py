"""
Conectar o JARVIS à sua conta do Spotify (uma vez só).

Pré-requisitos:
  1. Crie um app grátis em https://developer.spotify.com/dashboard
  2. Cadastre o Redirect URI EXATAMENTE como:  http://127.0.0.1:8888/callback
     (o Spotify NÃO aceita "localhost" — precisa ser o IP 127.0.0.1)
  3. Coloque SPOTIFY_CLIENT_ID e SPOTIFY_CLIENT_SECRET no .env

Uso (a partir da raiz do projeto):
    .venv\\Scripts\\python.exe tools\\conectar_spotify.py

Abre o navegador para VOCÊ autorizar. O token fica salvo em .spotify_cache.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from dotenv import load_dotenv

load_dotenv(os.path.join(ROOT, ".env"))

from config import settings  # noqa: E402
from core.integrations import spotify  # noqa: E402


def main() -> None:
    if not os.getenv("SPOTIFY_CLIENT_ID") or not os.getenv("SPOTIFY_CLIENT_SECRET"):
        print("Faltam SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET no .env.")
        print("Crie o app em https://developer.spotify.com/dashboard")
        return

    print(f"Redirect URI esperado no painel: {settings.SPOTIFY_REDIRECT_URI}")
    print("Abrindo o navegador para você autorizar...\n")

    sp = spotify.cliente(interactive=True)
    if sp is None:
        print("Não foi possível autorizar. Confira as credenciais no .env.")
        return

    try:
        me = sp.me()
        print(f"✅ Autorizado como: {me.get('display_name')} ({me.get('id')})")
        print(f"   Plano: {me.get('product')}")
        if me.get("product") != "premium":
            print("   ⚠️  Conta não-Premium: a API do Spotify só permite LER "
                  "(o que está tocando). Comandos de play/pause exigem Premium.")
    except Exception as exc:  # noqa: BLE001
        print(f"Autorizou, mas falhou ao ler o perfil: {exc}")
        return

    print("\nDispositivos disponíveis:")
    try:
        devs = sp.devices().get("devices", [])
        if not devs:
            print("   (nenhum) — abra o Spotify no PC ou celular para controlar.")
        for d in devs:
            ativo = " [ATIVO]" if d.get("is_active") else ""
            print(f"   - {d.get('name')} ({d.get('type')}){ativo}")
    except Exception as exc:  # noqa: BLE001
        print(f"   erro ao listar dispositivos: {exc}")

    print("\n" + spotify.tocando_agora())


if __name__ == "__main__":
    main()
