"""
Conectar o JARVIS à sua conta Google (uma vez só).

Pré-requisito: ter o arquivo `credentials.json` na raiz do projeto (baixado do
Google Cloud — ver README, seção "Integração Google").

Uso (a partir da raiz do projeto):
    .venv\\Scripts\\python.exe tools\\conectar_google.py

Vai abrir o navegador para VOCÊ autorizar. Ao final, um `token.json` é criado
e o assistente passa a acessar Gmail e Agenda. Sua senha nunca é vista pelo código.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from core.integrations import calendar, gmail, google_auth


def main() -> None:
    if not google_auth.libs_available():
        print("Bibliotecas do Google não instaladas. Rode:")
        print("  .venv\\Scripts\\python.exe -m pip install -r requirements.txt")
        return

    if not google_auth.credentials_present():
        print("Falta o 'credentials.json' na raiz do projeto.")
        print("Baixe do Google Cloud e coloque aqui. Passo a passo no README.")
        return

    print("Abrindo o navegador para você autorizar o acesso...")
    creds = google_auth.get_credentials(interactive=True)
    if creds is None:
        print("Não foi possível autorizar. Confira o credentials.json e tente de novo.")
        return

    print("\n✅ Autorizado! token.json criado. Testando as conexões...\n")
    print("Agenda:", calendar.eventos_de_hoje())
    print("Gmail :", gmail.nao_lidos())
    print("\nPronto — o JARVIS já pode acessar sua Agenda e Gmail.")


if __name__ == "__main__":
    main()
