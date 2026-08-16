"""
Roteia frases para as integrações (Agenda / Gmail).

handle(text) devolve uma resposta se reconhecer um comando de integração,
ou None para deixar seguir (memória / comando local / cérebro).

Por enquanto só ações de LEITURA são acionadas automaticamente. Ações que
mudam dados (enviar email, criar evento) ficam nos módulos e são disparadas
com confirmação explícita — ver o fluxo de confirmação no orquestrador.
"""

import re

from config import settings
from core.integrations import calendar, gmail, spotify

# --- Spotify ---
# "toque/coloca/põe <algo>" (opcionalmente "no spotify")
# Verbos de "tocar" em todas as formas comuns (toca/toque/tocar, coloca/coloque,
# põe/ponha, bota/bote, manda/mande). Não-capturante para não bagunçar os grupos.
_V_TOCAR = (r"(?:toc\w*|toqu\w*|coloc\w*|coloqu\w*|p[õo]e|ponha|bot\w*|mand[ae])")

_SP_TOCAR = re.compile(
    rf"\b{_V_TOCAR}\b\s+"
    r"(?:a\s+|o\s+|uma\s+|um\s+)?(?:m[úu]sica\s+)?"
    r"(?:d[eoa]\s+)?(.+?)(?:\s+n[oa]\s+spotify)?\s*$", re.IGNORECASE)
_SP_TOCANDO = re.compile(
    r"\b(que|qual)\b.*\b(m[úu]sica|toc\w+|som)\b"
    r"|\bque m[úu]sica [ée] (essa|esta)\b"
    r"|\bo que est[áa] tocando\b", re.IGNORECASE)

# --- Comandos de transporte: valem MESMO sem dizer "música" ---
# (são inequívocos num assistente; "pausa" sozinho já basta)
_SP_PAUSAR = re.compile(
    r"\bpaus\w*\b"                                     # pausa, pausar, pause
    r"|\bpar[ae]r?\s+(?:a\s+|o\s+)?(?:m[úu]sica|som|spotify)\b"  # parar a música
    r"|\bstop\b",                                      # stop / stop na música
    re.IGNORECASE)
_SP_RETOMAR = re.compile(
    r"\b(retom\w*|despaus\w*)\b"                        # retoma, despausa
    r"|\b(?:continu\w*|volt[ae]r?)\s+a\s+tocar\b"
    r"|\bcontinu\w*\s+(?:a\s+)?m[úu]sica\b",
    re.IGNORECASE)
_SP_PROXIMA = re.compile(
    r"\bpul[ae]r?\b"                                    # pula, pular, pule
    r"|\bpr[óo]xima\s+(?:m[úu]sica|faixa|som)\b"
    r"|^\s*pr[óo]xima\s*$",
    re.IGNORECASE)
_SP_ANTERIOR = re.compile(
    r"\b(?:m[úu]sica|faixa)\s+anterior\b"
    r"|^\s*anterior\s*$"
    r"|\bvolt[ae]r?\s+(?:uma\s+)?(?:m[úu]sica|faixa)\b",
    re.IGNORECASE)
_SP_VOLUME = re.compile(r"\bvolume\b\D*?(\d{1,3})", re.IGNORECASE)
# "coloca o volume PARA 80" -> absoluto (tem alvo explícito)
_SP_VOL_ABS = re.compile(r"\b(?:volume|som)\b.*?\b(?:para|pra)\s+(\d{1,3})",
                         re.IGNORECASE)
# Volume relativo: "abaixa o volume", "aumenta o som" (passo padrão nos settings)
_SP_VOL_DOWN = re.compile(
    r"\b(abaix\w*|diminu\w*|baix\w*|reduz\w*|menos)\b.{0,20}\b(volume|som)\b"
    r"|\b(volume|som)\b.{0,20}\b(abaix\w*|diminu\w*|baix\w*|reduz\w*|menor)\b",
    re.IGNORECASE)
_SP_VOL_UP = re.compile(
    r"\b(aument\w*|sob[ae]\w*|sub[ae]\w*|mais\s+alt\w*)\b.{0,20}\b(volume|som)\b"
    r"|\b(volume|som)\b.{0,20}\b(aument\w*|sob\w*|mais\s+alt\w*|maior)\b",
    re.IGNORECASE)
_SP_NUM = re.compile(r"\b(\d{1,3})\b")
# "toca uma música" (sem dizer qual) -> playlist padrão dos settings
_SP_GENERICO = re.compile(
    rf"^\s*(?:jarvis[,\s]+)?{_V_TOCAR}\s+"
    r"(?:uma\s+|umas\s+|um\s+|a\s+|o\s+|alguma\s+)?"
    r"(?:m[úu]sicas?|som|playlist|algo|qualquer coisa)\s*$", re.IGNORECASE)
# "toca a playlist Viagem" / "coloca minha playlist de treino"
_SP_PLAYLIST = re.compile(
    rf"\b{_V_TOCAR}\b.*?\bplaylist\b\s+"
    r"(?:chamada\s+|com o nome\s+|minha\s+|d[eoa]\s+)?(.+?)\s*$", re.IGNORECASE)

# Contexto musical: exigido só para o "toque <algo>", que é bem abrangente
# e senão capturaria frases de outras integrações.
_SP_CONTEXTO = re.compile(
    r"\b(spotify|m[úu]sicas?|som|faixa|playlist|toc\w+|toqu\w+|"
    r"coloc\w+|coloqu\w+|p[õo]e|ponha|bot[ae]\w*)\b", re.IGNORECASE)

# --- Agenda ---
_AG_HOJE = re.compile(
    r"\b(agenda|compromissos?|eventos?|reuni[õo]es|o que (?:eu )?tenho)\b.*\bhoje\b"
    r"|\bhoje\b.*\b(agenda|compromissos?|eventos?)\b"
    r"|\b(minha )?agenda de hoje\b", re.IGNORECASE)
_AG_AMANHA = re.compile(
    r"\b(agenda|compromissos?|eventos?|o que (?:eu )?tenho)\b.*\bamanh[ãa]\b"
    r"|\bamanh[ãa]\b.*\b(agenda|compromissos?|eventos?)\b", re.IGNORECASE)
_AG_SEMANA = re.compile(
    r"\b(agenda|compromissos?|eventos?|o que (?:eu )?tenho)\b.*\b(semana|pr[óo]xim[ao]s)\b"
    r"|\bpr[óo]xim[ao]s (eventos?|compromissos?)\b"
    r"|\b(essa|esta|na) semana\b", re.IGNORECASE)

# --- Gmail ---
_EMAIL = r"(e-?mails?|mensagens?|caixa de entrada|gmail)"
_GM_NAO_LIDOS = re.compile(
    rf"\b(tenho|algum|novos?|checar|ver|meus?|quais?|[úu]ltimos?)\b.*\b{_EMAIL}\b"
    rf"|\b{_EMAIL}\b.*\b(n[ãa]o lidos?|novos?|recentes?)\b"
    rf"|\bcaixa de entrada\b", re.IGNORECASE)
# "o que a Steam mandou / o que o João me enviou / o que a X escreveu"
_GM_CONTEUDO = re.compile(
    r"\bo que (?:(?:a|o|os|as|um|uma)\s+)?(.+?)\s+(?:me\s+)?"
    r"(?:mandou|mandaram|enviou|enviaram|escreveu|escreveram|disse|disseram|"
    r"falou|falaram)\b", re.IGNORECASE)
_GM_BUSCAR = re.compile(
    rf"\b(procur[ae]|busqu?e|pesquis[ae]|acha[r]?)\b.*\b{_EMAIL}\b.*"
    rf"\b(de|sobre|do|da)\s+(.+)$"
    rf"|\b{_EMAIL}\b\s+(de|sobre|do|da)\s+(.+)$", re.IGNORECASE)


def handle(text: str) -> str | None:
    t = text.strip()

    # ---------------- Spotify ----------------
    if settings.SPOTIFY_ENABLED:
        # Controles diretos — não exigem a palavra "música" na frase.
        if _SP_TOCANDO.search(t):
            return spotify.tocando_agora()
        if _SP_PAUSAR.search(t):
            return spotify.pausar()
        if _SP_RETOMAR.search(t):
            return spotify.retomar()
        if _SP_ANTERIOR.search(t):      # antes de PROXIMA ("volta uma música")
            return spotify.anterior()
        if _SP_PROXIMA.search(t):
            return spotify.proxima()
        # Volume: absoluto com "para X" > relativo (abaixa/aumenta) > absoluto.
        m = _SP_VOL_ABS.search(t)
        if m:
            return spotify.volume(int(m.group(1)))
        if _SP_VOL_DOWN.search(t):
            n = _SP_NUM.search(t)
            passo = int(n.group(1)) if n else settings.SPOTIFY_VOLUME_STEP
            return spotify.ajustar_volume(-passo)
        if _SP_VOL_UP.search(t):
            n = _SP_NUM.search(t)
            passo = int(n.group(1)) if n else settings.SPOTIFY_VOLUME_STEP
            return spotify.ajustar_volume(+passo)
        m = _SP_VOLUME.search(t)
        if m:
            return spotify.volume(int(m.group(1)))

        # "toca uma música" (sem dizer qual) -> playlist padrão.
        if _SP_GENERICO.search(t):
            return spotify.tocar_playlist()
        # "toca a playlist X"
        m = _SP_PLAYLIST.search(t)
        if m:
            nome = (m.group(1) or "").strip(" ?.!")
            if nome:
                return spotify.tocar_playlist(nome)

        # "toque <algo>" é abrangente: só dentro de contexto musical.
        if _SP_CONTEXTO.search(t):
            m = _SP_TOCAR.search(t)
            if m:
                alvo = (m.group(1) or "").strip(" ?.!")
                if alvo:
                    # "coloca uma bandinha" -> estilo, não busca literal.
                    vibe = spotify.achar_vibe(alvo)
                    if vibe:
                        return spotify.tocar_vibe(vibe)
                    return spotify.tocar(alvo)

    if not settings.GOOGLE_ENABLED:
        return None

    # Ordem importa: amanhã/semana antes de "hoje" genérico.
    if _AG_AMANHA.search(t):
        return calendar.eventos_de_amanha()
    if _AG_SEMANA.search(t):
        return calendar.proximos_eventos()
    if _AG_HOJE.search(t):
        return calendar.eventos_de_hoje()

    # "o que a Steam mandou" -> conteúdo do email daquele remetente.
    m = _GM_CONTEUDO.search(t)
    if m:
        quem = (m.group(1) or "").strip(" ?.!")
        if quem:
            return gmail.conteudo_de(quem)

    m = _GM_BUSCAR.search(t)
    if m:
        consulta = (m.group(m.lastindex) or "").strip(" ?.!")
        if consulta:
            return gmail.buscar(consulta)
    if _GM_NAO_LIDOS.search(t):
        return gmail.nao_lidos()

    return None
