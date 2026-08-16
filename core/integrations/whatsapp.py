"""
Integração com o WhatsApp via Evolution API (servidor Docker local).

Ações para o orquestrador:
  - is_connected()          -> a instância está linkada?
  - resolver_contato(nome)  -> acha o número de um contato pelo nome
  - enviar(numero, texto)   -> ação que SAI para o mundo (confirmar ANTES!)

Autentica com a AUTHENTICATION_API_KEY do .env (a mesma do servidor Evolution).
Nada de senha do WhatsApp no código — o vínculo é o QR que você escaneou.
"""

import difflib
import os
import re
import subprocess
import time
import unicodedata

import requests

from config import settings


def _root(path: str) -> str:
    """Resolve um caminho relativo à raiz do projeto."""
    base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return path if os.path.isabs(path) else os.path.join(base, path)


def _base() -> str:
    return settings.EVOLUTION_API_URL.rstrip("/")


def _inst() -> str:
    return settings.EVOLUTION_INSTANCE


def _headers() -> dict:
    return {"apikey": os.getenv("AUTHENTICATION_API_KEY", ""),
            "Content-Type": "application/json"}


def _norm(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def normalizar_numero(raw: str) -> str:
    """Deixa só dígitos e garante o código do país (55) para números BR."""
    d = re.sub(r"\D", "", raw or "")
    if not d:
        return ""
    # Cuidado com o DDD 55 (Santa Maria/RS): um número DDD+telefone tem 10-11
    # dígitos e pode começar com 55 sem ter o DDI. Só tratamos o "55" inicial
    # como DDI quando o número já é longo o bastante (>= 12 = DDI+DDD+telefone).
    if d.startswith("55") and len(d) >= 12:
        return d
    if len(d) in (10, 11):   # número BR sem o 55 (DDD + telefone)
        return "55" + d
    return d


# ------------------------------------------------- servidor (Docker/Evolution)
def _api_no_ar(timeout: float = 3.0) -> bool:
    """A Evolution API está respondendo em localhost:8080?"""
    try:
        r = requests.get(f"{_base()}/", timeout=timeout)
        return r.status_code < 500
    except Exception:  # noqa: BLE001
        return False


def garantir_servidor() -> bool:
    """
    Garante que a Evolution API esteja no ar antes de usar o WhatsApp.

    Se não estiver, chama tools/abrir_docker.bat (que só abre o Docker Desktop
    se ele estiver fechado) e espera os containers subirem — eles têm
    "restart: unless-stopped", então voltam sozinhos com o motor do Docker.
    """
    if _api_no_ar():
        return True
    if not settings.WHATSAPP_AUTO_ABRIR_DOCKER:
        return False

    bat = _root(os.path.join("tools", "abrir_docker.bat"))
    if not os.path.isfile(bat):
        return False
    try:
        subprocess.Popen(
            ["cmd", "/c", bat],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:  # noqa: BLE001
        return False

    print("[WHATSAPP] Docker fechado — abrindo e aguardando os containers...")
    limite = time.time() + settings.WHATSAPP_ESPERA_DOCKER
    while time.time() < limite:
        time.sleep(5)
        if _api_no_ar():
            return True
    return False


def _servidor_fora() -> str:
    return (f"O servidor do WhatsApp não subiu a tempo, {settings.USER_TITLE}. "
            "Verifique se o Docker Desktop abriu e tente de novo.")


# ------------------------------------------------------------------ conexão
def is_connected() -> bool:
    if not settings.WHATSAPP_ENABLED:
        return False
    try:
        r = requests.get(f"{_base()}/instance/connectionState/{_inst()}",
                         headers=_headers(), timeout=8)
        return r.json().get("instance", {}).get("state") == "open"
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------- resolver nome
def grupo_ambiguo(nome: str) -> list[tuple[str, str]] | None:
    """
    Se o nome falado casar com um contato AMBÍGUO (ex.: "vô", que pode ser dois
    avôs), devolve as opções [(rótulo, número), ...] para o JARVIS perguntar
    qual você quis. Senão, None.

    Compara COM acento de propósito: sem isso "vô" e "vó" seriam iguais e o
    JARVIS mandaria para a vó quando você pediu o vô.
    """
    alvo = (nome or "").lower()
    if not alvo:
        return None
    for grupo in getattr(settings, "WHATSAPP_CONTATOS_AMBIGUOS", []):
        for gatilho in grupo.get("gatilhos", []):
            if re.search(rf"\b{re.escape(gatilho.lower())}\b", alvo):
                return [tuple(op) for op in grupo.get("opcoes", [])]
    return None


def resolver_contato(nome: str) -> str | None:
    """
    Devolve o número (com DDI) de um contato. Primeiro tenta os apelidos salvos
    (settings.WHATSAPP_CONTACTS), depois busca nos contatos do WhatsApp.
    """
    alvo = _norm(nome).strip()
    if not alvo:
        return None

    # 1) Apelidos salvos têm prioridade (combina por palavra inteira).
    palavras = set(alvo.split())
    for apelido, numero in settings.WHATSAPP_CONTACTS.items():
        ap = _norm(apelido)
        if ap == alvo or ap in palavras:
            return normalizar_numero(numero)

    # 1b) Apelido PARECIDO — tolera a fala colar/variar ("avó"~"vó",
    #     "vovô"~"vovó"). Compara cada palavra ouvida com cada apelido e aceita
    #     se a semelhança for alta. Como a lista de apelidos é pequena e sua
    #     (settings.WHATSAPP_CONTACTS), o risco de casar errado é baixo.
    melhor_num, melhor_r = None, 0.0
    for apelido, numero in settings.WHATSAPP_CONTACTS.items():
        ap = _norm(apelido)
        for palavra in palavras | {alvo}:
            r = difflib.SequenceMatcher(None, palavra, ap).ratio()
            if r > melhor_r:
                melhor_num, melhor_r = numero, r
    if melhor_r >= settings.WHATSAPP_CONTATO_FUZZY:
        return normalizar_numero(melhor_num)

    # 2) Busca nos contatos reais do WhatsApp (precisa do servidor no ar).
    if not garantir_servidor():
        return None
    try:
        r = requests.post(f"{_base()}/chat/findContacts/{_inst()}",
                          headers=_headers(), json={"where": {}}, timeout=15)
        contatos = r.json()
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(contatos, list):
        return None

    melhor = None
    for c in contatos:
        nomec = _norm(c.get("pushName") or c.get("name") or "")
        jid = c.get("remoteJid") or ""
        if "@g.us" in jid:          # ignora grupos
            continue
        num = re.sub(r"\D", "", jid.split("@")[0])
        if not num or not nomec:
            continue
        if alvo == nomec:           # match exato tem prioridade
            return num
        if melhor is None and alvo in nomec:
            melhor = num
    return melhor


# ------------------------------------------------------------------ enviar
def enviar(numero: str, mensagem: str) -> str:
    """Envia uma mensagem de texto. Confirmar ANTES de chamar."""
    user = settings.USER_TITLE
    if not settings.WHATSAPP_ENABLED:
        return f"O WhatsApp não está ativo, {user}."
    num = normalizar_numero(numero)
    if not num:
        return f"Número de WhatsApp inválido, {user}."

    # Sobe o Docker/Evolution sozinho se estiver fechado.
    if not garantir_servidor():
        return _servidor_fora()

    try:
        r = requests.post(
            f"{_base()}/message/sendText/{_inst()}",
            headers=_headers(),
            json={"number": num, "text": mensagem},
            timeout=20,
        )
        if r.status_code >= 400:
            return f"Não consegui enviar no WhatsApp, {user}: {r.text[:150]}"
    except Exception as exc:  # noqa: BLE001
        return f"Falha ao enviar no WhatsApp, {user}: {exc}"
    return f"Mensagem enviada no WhatsApp, {user}."
