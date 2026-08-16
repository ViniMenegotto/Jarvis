"""
Integração com o Gmail.

Ações simples para o orquestrador:
  - nao_lidos()          -> lista SÓ os remetentes (enxuto, para voz)
  - conteudo_de(quem)    -> lê o conteúdo do último email daquele remetente
  - buscar(consulta)     -> busca por termo/remetente (remetente + assunto)
  - enviar(...)          -> ação que SAI para o mundo (confirmar ANTES de chamar)

Leitura usa o escopo readonly; envio usa o escopo send. Nada de senha no código.
"""

import base64
import html as _html
import re
from email.message import EmailMessage

from config import settings
from core.integrations import google_auth


def _service():
    return google_auth.build_service("gmail", "v1")


def _header(msg: dict, nome: str) -> str:
    for h in msg.get("payload", {}).get("headers", []):
        if h.get("name", "").lower() == nome.lower():
            return h.get("value", "")
    return ""


def _remetente_curto(valor: str) -> str:
    # "Fulano <fulano@x.com>" -> "Fulano"
    if "<" in valor:
        return valor.split("<")[0].strip().strip('"') or valor
    return valor


def _listar(query: str, limite: int) -> list[dict] | None:
    svc = _service()
    if svc is None:
        return None
    resp = svc.users().messages().list(
        userId="me", q=query, maxResults=limite
    ).execute()
    ids = [m["id"] for m in resp.get("messages", [])]
    mensagens = []
    for mid in ids:
        msg = svc.users().messages().get(
            userId="me", id=mid, format="metadata",
            metadataHeaders=["From", "Subject"],
        ).execute()
        mensagens.append({
            "de": _remetente_curto(_header(msg, "From")),
            "assunto": _header(msg, "Subject") or "(sem assunto)",
        })
    return mensagens


# --------------------------------------------------------------------- leitura
def nao_lidos(limite: int | None = None) -> str:
    """Lista apenas QUEM enviou (sem assunto nem conteúdo)."""
    limite = limite or settings.GMAIL_MAX_RESULTS
    mensagens = _listar("is:unread", limite)
    user = settings.USER_TITLE
    if mensagens is None:
        return (f"O Gmail ainda não está conectado, {user}. "
                "Rode a autorização do Google (ver README).")
    if not mensagens:
        return f"Nenhum email não lido, {user}."
    nomes = [m["de"] for m in mensagens]
    n = len(nomes)
    return f"Você tem {n} email(s) não lido(s), {user}: de {', '.join(nomes)}."


def buscar(consulta: str, limite: int | None = None) -> str:
    """Busca e lista remetente + assunto (útil para procurar algo específico)."""
    limite = limite or settings.GMAIL_MAX_RESULTS
    mensagens = _listar(consulta, limite)
    user = settings.USER_TITLE
    if mensagens is None:
        return f"O Gmail não está conectado, {user}."
    if not mensagens:
        return f"Nenhum email sobre \"{consulta}\", {user}."
    linhas = "; ".join(f"de {m['de']}: {m['assunto']}" for m in mensagens)
    return f"Encontrei {len(mensagens)} email(s), {user}: {linhas}."


def conteudo_de(remetente: str) -> str:
    """Lê o conteúdo do email mais recente de um remetente (ex.: 'Steam')."""
    svc = _service()
    user = settings.USER_TITLE
    if svc is None:
        return f"O Gmail não está conectado, {user}."

    termo = remetente.strip()
    resp = svc.users().messages().list(
        userId="me", q=f"from:{termo}", maxResults=1
    ).execute()
    ids = [m["id"] for m in resp.get("messages", [])]
    if not ids:
        return f"Não encontrei nenhum email de {termo}, {user}."

    msg = svc.users().messages().get(
        userId="me", id=ids[0], format="full"
    ).execute()
    de = _remetente_curto(_header(msg, "From"))
    assunto = _header(msg, "Subject") or "(sem assunto)"
    corpo = _extrair_corpo(msg.get("payload", {}))
    corpo = _limpar(corpo)

    if not corpo:
        return f"O email de {de} tem assunto \"{assunto}\", {user}, mas sem texto legível."
    return f"O email de {de}, assunto \"{assunto}\": {corpo}"


# ------------------------------------------------------------ extração de corpo
def _decode(data: str) -> str:
    try:
        return base64.urlsafe_b64decode(data.encode()).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""


def _achar_parte(payload: dict, mime: str) -> str:
    """Procura recursivamente a primeira parte do tipo pedido (ex.: text/plain)."""
    if payload.get("mimeType") == mime:
        data = payload.get("body", {}).get("data")
        if data:
            return _decode(data)
    for parte in payload.get("parts", []) or []:
        achado = _achar_parte(parte, mime)
        if achado:
            return achado
    return ""


def _extrair_corpo(payload: dict) -> str:
    texto = _achar_parte(payload, "text/plain")
    if not texto:
        htmltxt = _achar_parte(payload, "text/html")
        if htmltxt:
            texto = _tira_html(htmltxt)
    return texto


def _tira_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)  # remove script/style
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)                        # remove tags
    return _html.unescape(s)


def _limpar(texto: str) -> str:
    """Normaliza o corpo para leitura por voz e limita o tamanho."""
    # Remove links longos (ruído para voz) e comprime espaços/linhas.
    texto = re.sub(r"https?://\S+", "", texto)
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = re.sub(r"\n\s*\n+", "\n", texto)
    texto = texto.strip()
    limite = settings.GMAIL_BODY_CHARS
    if len(texto) > limite:
        texto = texto[:limite].rstrip() + "…"
    return texto


# ---------------------------------------------------- resolver contato -> email
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _meu_email(svc) -> str:
    try:
        return svc.users().getProfile(userId="me").execute().get(
            "emailAddress", "").lower()
    except Exception:  # noqa: BLE001
        return ""


def resolver_email(nome: str) -> str | None:
    """
    Descobre o endereço de email de um contato pelo nome, olhando as conversas
    recentes (de/para). Devolve o endereço ou None se não achar.
    """
    svc = _service()
    if svc is None:
        return None
    nome = nome.strip()
    meu = _meu_email(svc)

    resp = svc.users().messages().list(
        userId="me", q=f"from:{nome} OR to:{nome}", maxResults=3
    ).execute()
    for m in resp.get("messages", []):
        msg = svc.users().messages().get(
            userId="me", id=m["id"], format="metadata",
            metadataHeaders=["From", "To"],
        ).execute()
        blob = f"{_header(msg, 'From')} , {_header(msg, 'To')}"
        candidatos = [e for e in _EMAIL_RE.findall(blob) if e.lower() != meu]
        if not candidatos:
            continue
        # Prefere um endereço que contenha o nome; senão, o primeiro.
        n = nome.lower().replace(" ", "")
        for e in candidatos:
            if n and n in e.lower():
                return e
        return candidatos[0]
    return None


# ------------------------------------------------------------------ escrita
def enviar(para: str, assunto: str, corpo: str) -> str:
    """Envia um email. Retorna sucesso/erro (confirmar ANTES de chamar)."""
    svc = _service()
    user = settings.USER_TITLE
    if svc is None:
        return f"O Gmail não está conectado, {user}."

    msg = EmailMessage()
    msg["To"] = para
    msg["Subject"] = assunto
    msg.set_content(corpo)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    try:
        svc.users().messages().send(userId="me", body={"raw": raw}).execute()
    except Exception as exc:  # noqa: BLE001
        return f"Não consegui enviar o email, {user}: {exc}"
    return f"Email enviado para {para}, {user}."
