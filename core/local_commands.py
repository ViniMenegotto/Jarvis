"""
Comandos locais simples — respondidos sem chamar a API (economia de tokens).

Retorna uma string de resposta quando reconhece o comando, ou None para deixar
a pergunta seguir para o cérebro (OpenAI).
"""

import re
import webbrowser
from datetime import datetime

from config import settings

# Meses em português para a data falada.
_MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]
_DIAS = [
    "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
    "sexta-feira", "sábado", "domingo",
]

# Sites conhecidos por apelido -> URL.
_SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "whatsapp": "https://web.whatsapp.com",
    "chatgpt": "https://chat.openai.com",
}


def handle(text: str) -> str | None:
    """Tenta responder localmente. Devolve a resposta ou None."""
    t = text.lower().strip()
    titulo = settings.USER_TITLE

    # --- Horas ---
    if re.search(r"\b(que horas|horas são|me diga as horas|hora certa)\b", t):
        now = datetime.now()
        if settings.CLOCK_24H:
            return f"São {now:%H} horas e {now:%M} minutos, {titulo}."
        return f"São {now.strftime('%I:%M %p')}, {titulo}."

    # --- Data ---
    if re.search(r"\b(que dia|dia é hoje|data de hoje|qual a data)\b", t):
        now = datetime.now()
        dia_semana = _DIAS[now.weekday()]
        return (
            f"Hoje é {dia_semana}, {now.day} de {_MESES[now.month - 1]} "
            f"de {now.year}, {titulo}."
        )

    # --- Abrir site ---
    m = re.search(r"\b(abra|abrir|abre)\b.*", t)
    if m:
        # Procura um apelido conhecido primeiro.
        for nome, url in _SITES.items():
            if nome in t:
                webbrowser.open(url)
                return f"Abrindo {nome}, {titulo}."
        # Tenta um domínio explícito (ex.: "abra example.com").
        dom = re.search(r"([a-z0-9-]+\.[a-z]{2,}(?:\.[a-z]{2,})?)", t)
        if dom:
            url = dom.group(1)
            if not url.startswith("http"):
                url = "https://" + url
            webbrowser.open(url)
            return f"Abrindo {dom.group(1)}, {titulo}."

    # --- Saudação simples ---
    if re.fullmatch(r"(oi|olá|ola|e aí|bom dia|boa tarde|boa noite)[!.]?", t):
        return f"Às suas ordens, {titulo}."

    return None  # Não é comando local -> vai para o cérebro.
