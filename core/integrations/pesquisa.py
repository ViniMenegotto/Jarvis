"""
Pesquisa "Me mostre ..." para o HUD do JARVIS.

Busca uma FICHA visual (foto + resumo) sobre qualquer assunto na Wikipédia
em português — gratuito, sem chave de API. Devolve os dados; quem desenha a
tela é o HUD (ui/hud.js), no mesmo estilo do painel de mapa.
"""

import unicodedata

import requests

from config import settings

_API = "https://pt.wikipedia.org/w/api.php"
_UA = {"User-Agent": "JarvisAssistant/1.0 (assistente pessoal)"}

_cache: dict[str, dict] = {}


def _norm(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c)).strip()


def buscar(consulta: str) -> dict | None:
    """
    Devolve {"titulo", "resumo", "imagem", "url"} para o assunto pedido, ou None.
    """
    consulta = (consulta or "").strip()
    if not consulta:
        return None

    chave = _norm(consulta)
    if chave in _cache:
        return _cache[chave]

    params = {
        "action": "query", "format": "json",
        "generator": "search",              # acha a melhor página para a busca
        "gsrsearch": consulta, "gsrlimit": 1,
        "prop": "extracts|pageimages|info",
        "exintro": 1, "explaintext": 1,      # só a introdução, em texto puro
        "exsentences": settings.PESQUISA_FRASES,
        "piprop": "original|thumbnail",
        "pithumbsize": 1000,
        "inprop": "url", "redirects": 1,
    }
    try:
        r = requests.get(_API, params=params, headers=_UA, timeout=12)
        r.raise_for_status()
        paginas = r.json().get("query", {}).get("pages", {})
    except Exception as exc:  # noqa: BLE001
        print(f"[PESQUISA] Falha: {str(exc)[:100]}")
        return None

    if not paginas:
        return None

    # generator=search já ordena por relevância; pega a primeira.
    pg = min(paginas.values(), key=lambda p: p.get("index", 99))
    # Prefere a miniatura (já redimensionada, ~1000px) — carrega rápido.
    # A original pode ter vários MB e demora a aparecer no HUD.
    imagem = (pg.get("thumbnail") or pg.get("original") or {}).get("source", "")
    resumo = (pg.get("extract") or "").strip()

    if not resumo and not imagem:
        return None

    resultado = {
        "titulo": pg.get("title", consulta),
        "resumo": resumo,
        "imagem": imagem,
        "url": pg.get("fullurl", ""),
    }
    _cache[chave] = resultado
    return resultado


def descrever(dados: dict) -> str:
    """Frase curta e falável — o próprio JARVIS lê um pedaço do resumo."""
    titulo = dados.get("titulo", "")
    resumo = dados.get("resumo", "")
    # Fala só a 1ª frase, para não ficar um textão na voz.
    primeira = resumo.split(". ")[0].strip()
    if primeira and not primeira.endswith("."):
        primeira += "."
    if primeira:
        return f"Aqui está, {settings.USER_TITLE}. {primeira}"
    return f"Exibindo {titulo}, {settings.USER_TITLE}."
