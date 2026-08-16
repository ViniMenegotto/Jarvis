"""
Integração com a Google Agenda.

Expõe ações simples que o orquestrador chama:
  - eventos_de_hoje() / eventos_de_amanha() / proximos_eventos()
  - criar_evento(...)  (ação que MUDA dados -> o assistente confirma antes)

Tudo em português e resiliente: se o Google não estiver conectado, devolve
mensagens claras em vez de quebrar.
"""

from datetime import datetime, time, timedelta

from config import settings
from core.integrations import google_auth

_DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
_MESES = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
          "agosto", "setembro", "outubro", "novembro", "dezembro"]


def _service():
    return google_auth.build_service("calendar", "v3")


def _rfc3339(dt: datetime) -> str:
    # Sem timezone explícito -> usa o horário local do sistema com 'Z' evitado.
    return dt.astimezone().isoformat()


def _intervalo(dia: datetime) -> tuple[str, str]:
    ini = datetime.combine(dia.date(), time.min)
    fim = datetime.combine(dia.date(), time.max)
    return _rfc3339(ini), _rfc3339(fim)


def _listar(time_min: str, time_max: str, limite: int = 10) -> list[dict] | None:
    svc = _service()
    if svc is None:
        return None
    resp = svc.events().list(
        calendarId=settings.CALENDAR_ID,
        timeMin=time_min, timeMax=time_max,
        singleEvents=True, orderBy="startTime", maxResults=limite,
    ).execute()
    return resp.get("items", [])


def _fmt_evento(ev: dict) -> str:
    inicio = ev.get("start", {})
    titulo = ev.get("summary", "(sem título)")
    if "dateTime" in inicio:
        dt = datetime.fromisoformat(inicio["dateTime"])
        return f"{dt:%H:%M} — {titulo}"
    return f"dia inteiro — {titulo}"  # evento all-day


def _resumo(eventos: list[dict] | None, quando: str) -> str:
    titulo = settings.USER_TITLE
    if eventos is None:
        return ("A Agenda ainda não está conectada, "
                f"{titulo}. Rode a autorização do Google (ver README).")
    if not eventos:
        return f"Nada na agenda {quando}, {titulo}."
    linhas = "; ".join(_fmt_evento(e) for e in eventos)
    return f"Na agenda {quando}, {titulo}: {linhas}."


# --------------------------------------------------------------------- leitura
def eventos_de_hoje() -> str:
    tmin, tmax = _intervalo(datetime.now())
    return _resumo(_listar(tmin, tmax), "de hoje")


def eventos_de_amanha() -> str:
    tmin, tmax = _intervalo(datetime.now() + timedelta(days=1))
    return _resumo(_listar(tmin, tmax), "de amanhã")


def proximos_eventos(dias: int = 7) -> str:
    tmin = _rfc3339(datetime.now())
    tmax = _rfc3339(datetime.now() + timedelta(days=dias))
    return _resumo(_listar(tmin, tmax), f"nos próximos {dias} dias")


# ------------------------------------------------------------------ escrita
def descrever(titulo: str, inicio: datetime, dia_inteiro: bool = False) -> str:
    """Frase legível do evento, para a pergunta de confirmação."""
    quando = f"{_DIAS[inicio.weekday()]}, {inicio.day} de {_MESES[inicio.month]} de {inicio.year}"
    if dia_inteiro:
        return f"\"{titulo}\" no dia {quando} (dia inteiro)"
    return f"\"{titulo}\" em {quando} às {inicio:%H:%M}"


def criar_evento(titulo: str, inicio: datetime, duracao_min: int = 60,
                 dia_inteiro: bool = False, descricao: str = "") -> str:
    """Cria um evento. Retorna mensagem de sucesso/erro (confirmar ANTES de chamar)."""
    svc = _service()
    user = settings.USER_TITLE
    if svc is None:
        return f"A Agenda não está conectada, {user}."

    if dia_inteiro:
        fim = inicio + timedelta(days=1)
        quando = {"start": {"date": f"{inicio:%Y-%m-%d}"},
                  "end": {"date": f"{fim:%Y-%m-%d}"}}
    else:
        fim = inicio + timedelta(minutes=duracao_min)
        quando = {"start": {"dateTime": _rfc3339(inicio)},
                  "end": {"dateTime": _rfc3339(fim)}}

    corpo = {"summary": titulo, "description": descricao, **quando}
    try:
        svc.events().insert(calendarId=settings.CALENDAR_ID, body=corpo).execute()
    except Exception as exc:  # noqa: BLE001
        return f"Não consegui criar o evento, {user}: {exc}"
    return f"Pronto, {user}. Criei o evento {descrever(titulo, inicio, dia_inteiro)}."
