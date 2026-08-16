"""
Mapas para o HUD do JARVIS.

Converte um lugar falado ("Londres", "Porto Alegre", "Torre Eiffel") em
coordenadas usando o Nominatim do OpenStreetMap — gratuito e sem chave.

Quem DESENHA o mapa é o HUD (ui/hud.js, com Leaflet + tiles escuros da
CARTO). Este módulo só resolve o lugar e devolve os dados; o orquestrador
repassa para a interface pelo callback `on_map`.

Etiqueta de uso do Nominatim: é obrigatório mandar um User-Agent próprio e
não abusar da frequência (1 req/s). Como é uso pessoal e sob demanda, ok.
"""

import unicodedata

import requests

from config import settings

_URL = "https://nominatim.openstreetmap.org/search"
_UA = "JarvisAssistant/1.0 (assistente pessoal)"

# Cache simples: o mesmo lugar pedido de novo não refaz a consulta.
_cache: dict[str, dict] = {}


def _norm(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c)).strip()


def _bbox(item: dict) -> list | None:
    """
    Converte o boundingbox do Nominatim para o formato do Leaflet:
    [[lat_min, lon_min], [lat_max, lon_max]].

    Usamos isso em vez de adivinhar o zoom pelo tipo: o campo `type` vem
    quase sempre como "administrative", então não serve. Com o bbox o
    Leaflet enquadra o lugar sozinho (fitBounds) — um país abre afastado e
    um monumento abre colado, sem tabela de zoom nenhuma.
    """
    bb = item.get("boundingbox")
    if not bb or len(bb) != 4:
        return None
    try:
        lat_min, lat_max, lon_min, lon_max = (float(x) for x in bb)
        return [[lat_min, lon_min], [lat_max, lon_max]]
    except (TypeError, ValueError):
        return None


def _zoom_estimado(caixa: list | None) -> int:
    """Zoom aproximado (usado só se o bbox faltar, e para mostrar no HUD)."""
    if not caixa:
        return 12
    import math
    (lat_min, lon_min), (lat_max, lon_max) = caixa
    span_lon = max(abs(lon_max - lon_min), 1e-6)
    span_lat = max(abs(lat_max - lat_min), 1e-6)
    z = min(math.log2(360 / span_lon), math.log2(170 / span_lat))
    return max(2, min(18, int(z)))


def buscar_lugar(consulta: str) -> dict | None:
    """
    Devolve {"nome", "lat", "lon", "zoom"} para o lugar pedido, ou None.
    """
    consulta = (consulta or "").strip()
    if not consulta:
        return None

    chave = _norm(consulta)
    if chave in _cache:
        return _cache[chave]

    try:
        r = requests.get(
            _URL,
            params={
                "q": consulta,
                "format": "json",
                "limit": 1,
                "addressdetails": 0,
                "accept-language": "pt-BR",
            },
            headers={"User-Agent": _UA},
            timeout=12,
        )
        r.raise_for_status()
        dados = r.json()
    except Exception as exc:  # noqa: BLE001
        print(f"[MAPA] Falha na busca: {str(exc)[:100]}")
        return None

    if not dados:
        return None

    item = dados[0]
    nome_completo = item.get("display_name", consulta)
    # Nome curto para falar: só as duas primeiras partes.
    partes = [p.strip() for p in nome_completo.split(",")]
    nome_curto = ", ".join(partes[:2]) if partes else consulta

    caixa = _bbox(item)
    resultado = {
        "nome": nome_curto,
        "nome_completo": nome_completo,
        "lat": float(item["lat"]),
        "lon": float(item["lon"]),
        "bbox": caixa,                       # o HUD usa fitBounds nisso
        "zoom": _zoom_estimado(caixa),       # reserva / exibição no HUD
    }
    _cache[chave] = resultado
    return resultado


def descrever(dados: dict) -> str:
    """Frase curta e falável confirmando o que foi exibido."""
    return f"Exibindo {dados['nome']}, {settings.USER_TITLE}."
