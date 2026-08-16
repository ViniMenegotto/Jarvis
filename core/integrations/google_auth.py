"""
Autenticação Google (OAuth) — compartilhada por Gmail e Agenda.

Fluxo (seguro, sem senha no código):
  1) Você cria um projeto no Google Cloud e baixa o `credentials.json` (uma vez).
  2) Na 1ª execução, abrimos o navegador para VOCÊ autorizar. O token de acesso
     é salvo em `token.json` e reutilizado depois (renovado sozinho).

O código nunca vê nem guarda a sua senha — só o token que o Google devolve
após a sua autorização explícita.
"""

import os

from config import settings

# Importados de forma tardia/protegida para o app rodar mesmo sem as libs.
try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    _GOOGLE_LIBS_OK = True
except Exception:  # noqa: BLE001
    _GOOGLE_LIBS_OK = False


def _root(path: str) -> str:
    """Resolve um caminho relativo à raiz do projeto."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return path if os.path.isabs(path) else os.path.join(root, path)


def libs_available() -> bool:
    return _GOOGLE_LIBS_OK


def credentials_present() -> bool:
    return os.path.isfile(_root(settings.GOOGLE_CREDENTIALS_FILE))


def get_credentials(interactive: bool = False):
    """
    Devolve credenciais válidas do Google, ou None se ainda não dá para autenticar.

    interactive=True permite abrir o navegador para autorizar (use no script
    tools/conectar_google.py). Em uso normal (interactive=False), só reutiliza/
    renova o token já existente — nunca trava o assistente pedindo login.
    """
    if not _GOOGLE_LIBS_OK:
        return None

    cred_file = _root(settings.GOOGLE_CREDENTIALS_FILE)
    token_file = _root(settings.GOOGLE_TOKEN_FILE)
    scopes = settings.GOOGLE_SCOPES

    creds = None
    if os.path.isfile(token_file):
        try:
            creds = Credentials.from_authorized_user_file(token_file, scopes)
        except Exception:  # noqa: BLE001
            creds = None

    if creds and creds.valid:
        return creds

    # Token expirado mas renovável -> renova sem incomodar você.
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(creds, token_file)
            return creds
        except Exception:  # noqa: BLE001
            creds = None

    # Precisa autorizar do zero.
    if not interactive:
        return None  # uso normal: não abrimos navegador sozinhos
    if not os.path.isfile(cred_file):
        raise FileNotFoundError(
            f"'{settings.GOOGLE_CREDENTIALS_FILE}' não encontrado. Baixe do "
            "Google Cloud e coloque na raiz do projeto (ver README)."
        )

    flow = InstalledAppFlow.from_client_secrets_file(cred_file, scopes)
    creds = flow.run_local_server(port=0)  # abre o navegador para VOCÊ autorizar
    _save_token(creds, token_file)
    return creds


def _save_token(creds, token_file: str) -> None:
    with open(token_file, "w", encoding="utf-8") as f:
        f.write(creds.to_json())


def build_service(api: str, version: str, interactive: bool = False):
    """Constrói um cliente de serviço (ex.: build_service('calendar','v3'))."""
    creds = get_credentials(interactive=interactive)
    if creds is None:
        return None
    return build(api, version, credentials=creds, cache_discovery=False)


def is_connected() -> bool:
    """True se já dá para usar o Google (token válido disponível)."""
    return _GOOGLE_LIBS_OK and get_credentials(interactive=False) is not None
