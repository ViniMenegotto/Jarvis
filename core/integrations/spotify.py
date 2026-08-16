"""
Integração com o Spotify (API oficial via OAuth).

Ações para o orquestrador:
  - tocando_agora()      -> que música está tocando
  - tocar(busca)         -> procura e toca (música, artista ou playlist)
  - pausar() / retomar() / proxima() / anterior() / volume(n)

IMPORTANTE (limites da própria API do Spotify, não do nosso código):
  * Controlar a reprodução exige **Spotify Premium**. Em conta gratuita,
    só a leitura (o que está tocando / busca) funciona.
  * Precisa de um **dispositivo ativo**: o Spotify tem que estar aberto em
    algum lugar (PC, celular ou web player) para receber os comandos.

Nada de senha no código: você autoriza uma vez no navegador e o token fica
salvo localmente (ver tools/conectar_spotify.py).
"""

import logging
import os
import random
import subprocess
import time
import unicodedata

from config import settings

# O spotipy imprime "HTTP Error for PUT to ..." no console a cada falha.
# Isso polui o terminal do JARVIS (e não ajuda o usuário), então silenciamos —
# nós já traduzimos os erros em mensagens curtas e faladas.
for _nome in ("spotipy", "spotipy.client", "urllib3"):
    _log = logging.getLogger(_nome)
    _log.setLevel(logging.CRITICAL)
    _log.propagate = False


def _norm(s: str) -> str:
    """Minúsculas sem acento, para comparar nomes de playlist."""
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c)).strip()

try:
    import spotipy
    from spotipy.oauth2 import SpotifyOAuth
    _SPOTIPY_OK = True
except Exception:  # noqa: BLE001
    _SPOTIPY_OK = False

_cliente = None


def _root(path: str) -> str:
    base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return path if os.path.isabs(path) else os.path.join(base, path)


def _auth(interactive: bool = False):
    """Monta o gerenciador de OAuth do Spotify."""
    cid = os.getenv("SPOTIFY_CLIENT_ID", "").strip()
    secret = os.getenv("SPOTIFY_CLIENT_SECRET", "").strip()
    if not cid or not secret:
        return None
    return SpotifyOAuth(
        client_id=cid,
        client_secret=secret,
        redirect_uri=settings.SPOTIFY_REDIRECT_URI,
        scope=settings.SPOTIFY_SCOPES,
        cache_path=_root(settings.SPOTIFY_TOKEN_CACHE),
        open_browser=interactive,
    )


def cliente(interactive: bool = False):
    """Devolve o cliente spotipy autenticado, ou None se ainda não dá."""
    global _cliente
    if not settings.SPOTIFY_ENABLED or not _SPOTIPY_OK:
        return None
    if _cliente is not None and not interactive:
        return _cliente

    auth = _auth(interactive=interactive)
    if auth is None:
        return None

    if not interactive:
        # Uso normal: só aproveita/renova um token já existente. NUNCA pede
        # autorização aqui — senão o assistente travaria esperando input.
        token = auth.cache_handler.get_cached_token()
        if not token:
            return None

        # Se as permissões pedidas mudaram, o token velho não serve.
        concedidos = set((token.get("scope") or "").split())
        pedidos = set(settings.SPOTIFY_SCOPES.split())
        if not pedidos.issubset(concedidos):
            print("[SPOTIFY] As permissões mudaram. Rode de novo: "
                  "tools\\conectar_spotify.py")
            return None

        if auth.is_token_expired(token):
            try:
                auth.refresh_access_token(token["refresh_token"])
            except Exception:  # noqa: BLE001
                return None

    _cliente = spotipy.Spotify(auth_manager=auth)
    return _cliente


def is_connected() -> bool:
    return cliente() is not None


# ------------------------------------------------------------------ helpers
def _dispositivo_ativo(sp) -> str | None:
    """Devolve o id de um dispositivo para tocar (o ativo, ou o primeiro)."""
    try:
        devs = sp.devices().get("devices", [])
    except Exception:  # noqa: BLE001
        return None
    if not devs:
        return None
    for d in devs:
        if d.get("is_active"):
            return d["id"]
    return devs[0]["id"]


def abrir_app() -> bool:
    """Abre o app do Spotify no Windows chamando tools/abrir_spotify.bat."""
    bat = _root(os.path.join("tools", "abrir_spotify.bat"))
    if not os.path.isfile(bat):
        return False
    try:
        subprocess.Popen(
            ["cmd", "/c", bat],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:  # noqa: BLE001
        return False


def _computador(sp) -> str | None:
    """Procura um dispositivo do tipo 'Computer' (o app do PC)."""
    try:
        devs = sp.devices().get("devices", [])
    except Exception:  # noqa: BLE001
        return None
    pcs = [d for d in devs if (d.get("type") or "").lower() == "computer"]
    if not pcs:
        return None
    for d in pcs:                      # prefere o que já está ativo
        if d.get("is_active"):
            return d["id"]
    return pcs[0]["id"]


def _esperar(sp, buscador) -> str | None:
    """
    Espera (até SPOTIFY_ESPERA_APP) o dispositivo aparecer e ficar pronto.
    O app recém-aberto demora um pouco mais para aceitar comandos, por isso
    o tempo extra de estabilização.
    """
    limite = time.time() + settings.SPOTIFY_ESPERA_APP
    while time.time() < limite:
        time.sleep(2)
        dev = buscador(sp)
        if dev:
            time.sleep(settings.SPOTIFY_ESTABILIZAR)
            return dev
    return None


def _restricao(exc: Exception) -> bool:
    return "restriction" in str(exc).lower()


def _sumiu(exc: Exception) -> bool:
    """O dispositivo mudou de id (app reabriu) -> 404 device not found."""
    low = str(exc).lower()
    return "not found" in low or "404" in low


def _tocar_faixa(sp, device: str, uri: str) -> None:
    """
    Toca uma faixa específica, contornando as duas falhas comuns:

    - "Restriction violated": o app do Windows recusa start_playback ->
      enfileiramos a faixa e pulamos para ela.
    - "Device not found": o app reabriu e ganhou outro id -> buscamos o
      dispositivo de novo (em vez de insistir no id morto).
    """
    try:
        sp.start_playback(device_id=device, uris=[uri])
        return
    except Exception as exc:  # noqa: BLE001
        if _sumiu(exc):
            novo = _dispositivo_ativo(sp)
            if novo and novo != device:
                device = novo
                try:
                    sp.start_playback(device_id=device, uris=[uri])
                    return
                except Exception as exc2:  # noqa: BLE001
                    exc = exc2
        if not _restricao(exc):
            raise

    # Fallback confiável: enfileira e pula para a faixa.
    sp.add_to_queue(uri, device_id=device)
    time.sleep(1)
    sp.next_track(device_id=device)


def _tocar_lista(sp, device: str, uris: list[str]) -> None:
    """
    Toca uma LISTA de faixas de uma vez.

    Preferimos start_playback com todas as URIs: isso define o contexto da
    reprodução e NÃO suja a "fila do usuário" (que o add_to_queue alimenta e
    que a API não consegue limpar depois). Só caímos para fila+pular se o
    app recusar (acontece quando ele acabou de abrir).
    """
    if not uris:
        return
    try:
        sp.start_playback(device_id=device, uris=uris)
        return
    except Exception as exc:  # noqa: BLE001
        if _sumiu(exc):
            novo = _dispositivo_ativo(sp)
            if novo and novo != device:
                device = novo
                try:
                    sp.start_playback(device_id=device, uris=uris)
                    return
                except Exception as exc2:  # noqa: BLE001
                    exc = exc2
        if not _restricao(exc):
            raise
    # Último recurso (app "frio"): só a primeira, via fila.
    _tocar_faixa(sp, device, uris[0])


def _tocar_artista(sp, device: str, artista: dict) -> None:
    """Toca um artista: tenta o contexto; senão, enfileira as mais tocadas."""
    try:
        _com_retry(lambda: sp.start_playback(
            device_id=device, context_uri=artista["uri"]))
        return
    except Exception as exc:  # noqa: BLE001
        if not _restricao(exc):
            raise
    top = sp.artist_top_tracks(artista["id"], country="BR").get("tracks", [])
    if not top:
        raise RuntimeError("sem faixas para esse artista")
    for faixa in top[:5]:
        sp.add_to_queue(faixa["uri"], device_id=device)
    time.sleep(1)
    sp.next_track(device_id=device)


def _com_retry(acao, tentativas: int = 3, espera: float = 3.0):
    """
    Executa uma ação de reprodução, tentando de novo se o app ainda estiver
    "acordando" (o Spotify recusa comandos por alguns segundos após abrir).
    """
    ultimo = None
    for i in range(tentativas):
        try:
            return acao()
        except Exception as exc:  # noqa: BLE001
            ultimo = exc
            low = str(exc).lower()
            # 404 NÃO é transitório: o id do dispositivo mudou, insistir só
            # repete o mesmo erro (quem trata isso é o _tocar_faixa).
            transitorio = ("restriction" in low or "not active" in low
                           or "no active device" in low)
            if not transitorio or i == tentativas - 1:
                raise
            time.sleep(espera)
    if ultimo:
        raise ultimo


def garantir_dispositivo(sp) -> str | None:
    """
    Devolve um dispositivo para tocar.

    Prefere o COMPUTADOR: se o app do PC não estiver aberto, abre pelo .bat e
    espera aparecer. Só cai para outro dispositivo (ex.: celular) se não der.
    """
    if settings.SPOTIFY_PREFERIR_COMPUTADOR:
        dev = _computador(sp)
        if dev:
            return dev
        if settings.SPOTIFY_AUTO_ABRIR and abrir_app():
            dev = _esperar(sp, _computador)
            if dev:
                return dev

    # Fallback: qualquer dispositivo disponível.
    dev = _dispositivo_ativo(sp)
    if dev:
        return dev
    if settings.SPOTIFY_AUTO_ABRIR and abrir_app():
        return _esperar(sp, _dispositivo_ativo)
    return None


def _sem_conexao() -> str:
    return (f"O Spotify não está conectado, {settings.USER_TITLE}. "
            "Rode a autorização (ver README).")


def _sem_dispositivo() -> str:
    return (f"Nenhum dispositivo do Spotify está ativo, {settings.USER_TITLE}. "
            "Abra o Spotify no computador ou no celular e tente de novo.")


def _sem_controle_volume(nome: str = "") -> str:
    qual = f"O {nome}" if nome else "Esse dispositivo"
    return (f"{qual} não permite controlar o volume remotamente, "
            f"{settings.USER_TITLE} — é uma limitação do próprio app "
            "(o iPhone não aceita). Use o Spotify no computador para isso.")


def _erro(exc: Exception) -> str:
    """
    Traduz erros do Spotify em frases curtas e faláveis.
    Nunca devolve URL, status HTTP ou stack — isso seria lido em voz alta.
    """
    low = str(exc).lower()
    user = settings.USER_TITLE
    if "premium" in low:
        return f"Controlar a reprodução exige Spotify Premium, {user}."
    if "no active device" in low:
        return _sem_dispositivo()
    if "cannot control device volume" in low:
        return _sem_controle_volume()
    if "restriction violated" in low or "restricted device" in low:
        return (f"Abri o Spotify, {user}, mas ele não aceita começar a tocar "
                "sozinho recém-aberto. Dê play uma vez que eu assumo daí.")
    if "not found" in low or "404" in low:
        return f"Perdi o dispositivo do Spotify, {user}. Tente de novo."
    if "rate" in low or "429" in low:
        return f"O Spotify pediu uma pausa, {user}. Tente daqui a pouco."
    return f"Não consegui falar com o Spotify, {user}."


def _dispositivo_atual(sp) -> dict | None:
    """Devolve o dict do dispositivo ativo (com nome e supports_volume)."""
    try:
        for d in sp.devices().get("devices", []):
            if d.get("is_active"):
                return d
    except Exception:  # noqa: BLE001
        pass
    return None


# ------------------------------------------------------------------ leitura
def tocando_agora() -> str:
    sp = cliente()
    user = settings.USER_TITLE
    if sp is None:
        return _sem_conexao()
    try:
        atual = sp.current_playback()
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)

    if not atual or not atual.get("item"):
        return f"Nada tocando no momento, {user}."
    item = atual["item"]
    nome = item.get("name", "?")
    artistas = ", ".join(a["name"] for a in item.get("artists", []))
    pausado = not atual.get("is_playing", False)
    estado = " (pausado)" if pausado else ""
    return f"Tocando agora: {nome}, de {artistas}{estado}, {user}."


# ---------------------------------------------------------------- reprodução
def tocar(busca: str) -> str:
    """Procura e toca uma música/artista/playlist."""
    sp = cliente()
    user = settings.USER_TITLE
    if sp is None:
        return _sem_conexao()

    busca = (busca or "").strip()
    if not busca:
        return f"O que devo tocar, {user}?"

    # Abre o Spotify sozinho se não houver dispositivo (ver tools/abrir_spotify.bat).
    device = garantir_dispositivo(sp)
    if device is None:
        return _sem_dispositivo()

    try:
        res = sp.search(q=busca, limit=1, type="track")
        faixas = res.get("tracks", {}).get("items", [])
        if faixas:
            faixa = faixas[0]
            _tocar_faixa(sp, device, faixa["uri"])
            artistas = ", ".join(a["name"] for a in faixa.get("artists", []))
            return f"Tocando {faixa['name']}, de {artistas}, {user}."

        # Sem faixa exata: tenta artista (toca as mais populares).
        res = sp.search(q=busca, limit=1, type="artist")
        artistas = res.get("artists", {}).get("items", [])
        if artistas:
            art = artistas[0]
            _tocar_artista(sp, device, art)
            return f"Tocando {art['name']}, {user}."

        return f"Não achei nada como \"{busca}\" no Spotify, {user}."
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)


def _achar_playlist(sp, nome: str) -> dict | None:
    """Procura uma playlist da sua conta pelo nome (ignora acentos/caixa)."""
    alvo = _norm(nome)
    if not alvo:
        return None
    try:
        pagina = sp.current_user_playlists(limit=50)
        while pagina:
            for pl in pagina.get("items", []):
                nome_pl = _norm(pl.get("name", ""))
                if nome_pl == alvo:            # match exato tem prioridade
                    return pl
            for pl in pagina.get("items", []):
                if alvo in _norm(pl.get("name", "")):
                    return pl
            pagina = sp.next(pagina) if pagina.get("next") else None
    except Exception:  # noqa: BLE001
        return None
    return None


def tocar_playlist(nome: str | None = None) -> str:
    """
    Toca uma música aleatória de uma playlist sua (padrão: SPOTIFY_PLAYLIST_PADRAO)
    e enfileira mais algumas para a sessão continuar.
    """
    sp = cliente()
    user = settings.USER_TITLE
    if sp is None:
        return _sem_conexao()

    nome = (nome or settings.SPOTIFY_PLAYLIST_PADRAO).strip()
    device = garantir_dispositivo(sp)
    if device is None:
        return _sem_dispositivo()

    pl = _achar_playlist(sp, nome)
    if pl is None:
        return (f"Não encontrei a playlist \"{nome}\" na sua conta, {user}.")

    try:
        # A API devolve a faixa ora em "track", ora em "item" (varia). Sem
        # filtro de 'fields' para não perder nenhum dos dois formatos.
        itens = sp.playlist_items(pl["id"], limit=100)
        faixas = []
        for i in itens.get("items", []):
            faixa = i.get("track") or i.get("item")
            if faixa and faixa.get("uri") and faixa.get("type") == "track":
                faixas.append(faixa)
        if not faixas:
            return f"A playlist {pl['name']} está vazia, {user}."

        random.shuffle(faixas)
        # Manda várias de uma vez: a sessão continua sem sujar a fila do usuário.
        selecionadas = faixas[:settings.SPOTIFY_VIBE_FAIXAS]
        escolhida = selecionadas[0]
        _tocar_lista(sp, device, [f["uri"] for f in selecionadas])

        artistas = ", ".join(a["name"] for a in escolhida.get("artists", []))
        return (f"Tocando {escolhida['name']}, de {artistas}, "
                f"da playlist {pl['name']}, {user}.")
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)


def achar_vibe(termo: str) -> str | None:
    """Se o termo pedido bate com um estilo de SPOTIFY_VIBES, devolve a chave."""
    alvo = _norm(termo)
    if not alvo:
        return None
    palavras = set(alvo.replace("-", " ").split())
    for chave in settings.SPOTIFY_VIBES:
        k = _norm(chave)
        # bate por palavra inteira ("uma bandinha") ou no singular/plural
        if k in palavras or k + "s" in palavras or alvo == k:
            return chave
    return None


def tocar_vibe(chave: str) -> str:
    """
    Toca um ESTILO (ex.: "bandinha"): junta faixas de várias buscas
    configuradas, embaralha, toca uma e enfileira as demais.
    """
    sp = cliente()
    user = settings.USER_TITLE
    if sp is None:
        return _sem_conexao()

    consultas = settings.SPOTIFY_VIBES.get(chave) or []
    if not consultas:
        return f"Não tenho esse estilo configurado, {user}."

    device = garantir_dispositivo(sp)
    if device is None:
        return _sem_dispositivo()

    faixas, vistos = [], set()
    for consulta in consultas:
        try:
            res = sp.search(q=consulta, limit=10, type="track")
        except Exception:  # noqa: BLE001
            continue
        for faixa in res.get("tracks", {}).get("items", []):
            uri = faixa.get("uri")
            if uri and uri not in vistos:
                vistos.add(uri)
                faixas.append(faixa)

    if not faixas:
        return f"Não achei músicas de {chave}, {user}."

    random.shuffle(faixas)
    selecionadas = faixas[:settings.SPOTIFY_VIBE_FAIXAS]
    try:
        primeira = selecionadas[0]
        _tocar_lista(sp, device, [f["uri"] for f in selecionadas])
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)

    artistas = ", ".join(a["name"] for a in primeira.get("artists", []))
    return f"Tocando {chave}: {primeira['name']}, de {artistas}, {user}."


def pausar() -> str:
    sp = cliente()
    if sp is None:
        return _sem_conexao()
    try:
        sp.pause_playback()
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)
    return f"Pausado, {settings.USER_TITLE}."


# -------------------------- ducking (pausar enquanto o JARVIS fala) ----------
def pausar_para_fala() -> bool:
    """
    Pausa a música SÓ se ela estiver tocando agora, sem falar nada.
    Devolve True se realmente pausou (para saber se deve retomar depois).
    Usado para abaixar a música enquanto o JARVIS responde.
    """
    sp = cliente()
    if sp is None:
        return False
    try:
        pb = sp.current_playback()
        if not (pb and pb.get("is_playing")):
            return False
        sp.pause_playback()
        return True
    except Exception:  # noqa: BLE001
        return False


def retomar_para_fala() -> None:
    """Retoma a reprodução depois que o JARVIS terminou de falar (silencioso)."""
    sp = cliente()
    if sp is None:
        return
    try:
        device = _dispositivo_ativo(sp)
        sp.start_playback(device_id=device)
    except Exception:  # noqa: BLE001
        pass


def retomar() -> str:
    sp = cliente()
    if sp is None:
        return _sem_conexao()
    try:
        device = garantir_dispositivo(sp)
        if device is None:
            return _sem_dispositivo()
        sp.start_playback(device_id=device)
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)
    return f"Retomando, {settings.USER_TITLE}."


def proxima() -> str:
    sp = cliente()
    if sp is None:
        return _sem_conexao()
    try:
        sp.next_track()
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)
    return f"Próxima faixa, {settings.USER_TITLE}."


def anterior() -> str:
    sp = cliente()
    if sp is None:
        return _sem_conexao()
    try:
        sp.previous_track()
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)
    return f"Voltando, {settings.USER_TITLE}."


def volume(nivel: int) -> str:
    """Define o volume num valor absoluto (0 a 100)."""
    sp = cliente()
    user = settings.USER_TITLE
    if sp is None:
        return _sem_conexao()
    dev = _dispositivo_atual(sp)
    if dev is not None and dev.get("supports_volume") is False:
        return _sem_controle_volume(dev.get("name", ""))
    nivel = max(0, min(100, int(nivel)))
    try:
        sp.volume(nivel)
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)
    return f"Volume em {nivel} por cento, {user}."


def ajustar_volume(delta: int) -> str:
    """
    Muda o volume RELATIVO ao atual (ex.: -30 para abaixar, +30 para aumentar).
    Lê o volume atual do dispositivo e aplica a diferença, limitando a 0-100.
    """
    sp = cliente()
    user = settings.USER_TITLE
    if sp is None:
        return _sem_conexao()

    try:
        pb = sp.current_playback()
        dev = (pb or {}).get("device") or {}
        if dev.get("supports_volume") is False:
            return _sem_controle_volume(dev.get("name", ""))
        atual = dev.get("volume_percent")
        if atual is None:
            return _sem_dispositivo()
        novo = max(0, min(100, int(atual) + int(delta)))
        sp.volume(novo)
    except Exception as exc:  # noqa: BLE001
        return _erro(exc)

    if novo == atual:
        limite = "no máximo" if novo >= 100 else "no mínimo"
        return f"O volume já está {limite}, {user}."
    verbo = "Aumentei" if delta > 0 else "Abaixei"
    return f"{verbo} o volume para {novo} por cento, {user}."
