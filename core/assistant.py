"""
Orquestrador do JARVIS.

Junta cérebro + voz + wake word + comandos locais numa única fachada,
agnóstica de UI. A camada gráfica (ui/) chama estes métodos numa thread
separada e recebe o estado atual ('idle' | 'listening' | 'thinking' |
'speaking') via callback, para animar o HUD.

Fluxo de voz com wake word (ver ui/window.py):
    esperar "Jarvis"  ->  bipe + estado LISTENING  ->  gravar comando (VAD)
    ->  processar/responder  ->  volta a esperar "Jarvis"
"""

import re
import threading
import unicodedata
from collections.abc import Callable

from config import settings
from core import apps, local_commands, sound
from core.brain import Brain
from core.integrations import router as integrations
from core.obsidian_memory import ObsidianMemory
from core.stt import Listener
from core.tts import Speaker
from core.wakeword import create_wake_word

# Gatilhos de "salvar memória" (o que vier depois vira a memória).
_SAVE_RE = re.compile(
    r"^\s*(?:jarvis[,\s]+)?"
    r"(?:anote(?:\s+que)?|anota(?:\s+a[ií])?|lembre-?se(?:\s+de|\s+que)?|"
    r"lembra(?:\s+que)?|guarde(?:\s+que|\s+isso)?|guardar|salve(?:\s+isso)?|"
    r"registre)\b[:\s]*(.+)$",
    re.IGNORECASE | re.DOTALL,
)
# Gatilhos de "buscar/relembrar" (o que vier depois é a consulta).
_RECALL_RE = re.compile(
    r"^\s*(?:jarvis[,\s]+)?"
    r"(?:o que (?:eu )?(?:anotei|sei|temos|tenho|guardei|salvei)|"
    r"o que voc[eê] sabe|me lembr[ae]|relembr[ae]|procure|pesquise|busque|"
    r"consulte)\b\s*(?:sobre|a respeito de|de|do|da)?\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

# Criar evento na agenda: precisa de um VERBO de ação + um ALVO de calendário.
_EV_VERBO = re.compile(
    r"\b(adicion\w*|marc\w*|agend\w*|cri[ae]\w*|coloc\w*|cadastr\w*|"
    r"registr\w*|inclu\w*|bot[ae]\w*|p[õo]e)\b", re.IGNORECASE)
_EV_ALVO = re.compile(
    r"\b(calend[áa]rio|agenda|evento|compromisso|lembrete)\b", re.IGNORECASE)

# Enviar email: VERBO de envio + ALVO de email.
_EM_VERBO = re.compile(r"\b(envi\w*|mand[ae]\w*|escrev\w*|redij\w*|mande)\b",
                       re.IGNORECASE)
_EM_ALVO = re.compile(r"\b(e-?mail|gmail)\b", re.IGNORECASE)

# Enviar WhatsApp: VERBO de envio + ALVO de whatsapp/zap.
_WA_VERBO = re.compile(r"\b(envi\w*|mand[ae]\w*|escrev\w*|mande|manda)\b",
                       re.IGNORECASE)
_WA_ALVO = re.compile(r"\b(whats?app?|whats|zap|zape|zapzap)\b", re.IGNORECASE)

# Mapa: "mostre o mapa de Londres", "onde fica Tóquio", "me mostra Paris no mapa"
_V_MOSTRAR = r"(?:mostr\w+|exib\w+|abr\w+|v[eê]r?|coloc\w+|p[õo]e|ponha)"
_MAPA_ABRIR = re.compile(
    # "mostre o mapa de Londres" (verbo -> mapa -> lugar)
    rf"\b(?:me\s+)?{_V_MOSTRAR}\b[^a-z0-9]*(?:o\s+|um\s+|a\s+)?mapa\s*"
    r"(?:d[eoa]s?\s+|em\s+|n[oa]\s+)?(?P<lugar>.+)$"
    # "me mostra Tóquio no mapa" (verbo -> lugar -> "no mapa")
    rf"|\b(?:me\s+)?{_V_MOSTRAR}\b\s+(?:o\s+|a\s+)?(?P<lugar4>.+?)\s+n[oa]\s+mapa\b"
    # "mapa de Paris"
    r"|\bmapa\s+d[eoa]s?\s+(?P<lugar2>.+)$"
    # "onde fica Tóquio"
    r"|\bonde\s+(?:fica|est[áa]|é|e)\s+(?:o\s+|a\s+)?(?P<lugar3>.+)$",
    re.IGNORECASE)
# Fechar: qualquer verbo de "sumir" perto da palavra "mapa" (nas duas ordens).
_MAPA_FECHAR = re.compile(
    r"\b(?:fech\w+|tir\w+|remov\w+|escond\w+|sum\w+|sai\w*)\b"
    r"(?:\s+\w+){0,2}\s+mapa\b"
    r"|\bmapa\b(?:\s+\w+){0,2}\s+\b(?:fech\w+|escond\w+|sum\w+)\b",
    re.IGNORECASE)

# Ações de energia do sistema. Comparadas contra o texto SEM ACENTO (ver
# _handle_system_intent), então os padrões abaixo são todos sem acento.
# O ALVO (pc/computador/...) evita falsos positivos como "desligar a musica".
_SIS_ALVO = r"\b(pc|computador|maquina|not[ei]?book|sistema)\b"
_DESLIGAR = re.compile(rf"\bdeslig\w*\b(?:\s+\w+){{0,2}}\s*{_SIS_ALVO}",
                       re.IGNORECASE)
_REINICIAR = re.compile(rf"\b(reinici\w*|reset\w*|reboot)\b(?:\s+\w+){{0,2}}\s*"
                        rf"{_SIS_ALVO}", re.IGNORECASE)
# "suspender"/"hibernar" são inequívocos (alvo opcional); "dormir"/"em espera"
# são ambíguos, então exigem o alvo (evita disparar em "vou dormir").
_SUSPENDER = re.compile(
    rf"\b(?:suspend\w*|hibern\w*)\b"
    rf"|\b(?:coloc\w*|poe|dorm\w*|modo de espera|em espera)\b"
    rf"(?:\s+\w+){{0,3}}\s*{_SIS_ALVO}",
    re.IGNORECASE)
_CANCELAR_SIS = re.compile(
    r"\bcancel\w*\b(?:\s+\w+){0,3}\s*\b(deslig\w*|reinici\w*|reboot)\b"
    r"|\b(deslig\w*|reinici\w*)\b(?:\s+\w+){0,2}\s*\bcancel\w*\b"
    r"|\b(?:para|pare|abort\w*)\b(?:\s+\w+){0,2}\s*\b(deslig\w*|reinici\w*)\b",
    re.IGNORECASE)

# Janela do HUD: trazer para a frente / mandar para trás. Comparados SEM acento
# (ver _handle_window_intent). "frente" traz o JARVIS à frente de tudo;
# "pra trás"/"atrás" manda ele para trás do app anterior.
_JANELA_FRENTE = re.compile(r"\bfrente\b", re.IGNORECASE)
_JANELA_TRAS = re.compile(r"\b(atras|tras)\b", re.IGNORECASE)
# Tela cheia (fullscreen) e voltar ao normal. O "sair/restaurar" é checado
# ANTES de "tela cheia" (senão "sair da tela cheia" cairia no fullscreen).
_JANELA_CHEIA = re.compile(r"\btela cheia\b|\bmaximiz\w*\b|\bfullscreen\b",
                           re.IGNORECASE)
_JANELA_NORMAL = re.compile(
    r"\b(sa[ií]r?|sai)\b.*\btela cheia\b|\brestaur\w*\b"
    r"|\b(tela|janela)\s+normal\b|\bminimiz\w*\b", re.IGNORECASE)

# "esquece o que eu disse": descarta o que veio antes. Comparado SEM acento.
# Forma FORTE (vale em qualquer ponto da frase): "esquece o que eu disse/falei",
# "esquece isso/tudo", "desconsidera isso", "deixa pra lá".
_ESQUECER_FORTE = re.compile(
    r"\besquec\w*\s+(?:isso|tudo|o\s+que\s+(?:eu\s+)?(?:disse|falei|te\s+disse)"
    r"|(?:eu\s+)?(?:disse|falei))\b"
    r"|\bdesconsider\w*\s+(?:isso|tudo|o\s+que\s+(?:eu\s+)?(?:disse|falei))\b"
    r"|\bdeixa\s+(?:pra|para)\s+la\b",
    re.IGNORECASE)
# Forma FRACA ("esquece"/"esqueça" sozinho): só no COMEÇO da fala, para não
# pegar frases normais tipo "não quero que você esqueça meu aniversário".
_ESQUECER_INICIO = re.compile(
    r"^\s*(?:jarvis[,\s]+)?(?:esquec\w*|deixa\s+(?:pra|para)\s+la)\b",
    re.IGNORECASE)

# Ficha "Me mostre X": captura o assunto após "me mostre / me mostra / mostre".
_FICHA_ABRIR = re.compile(
    r"^\s*(?:jarvis[,\s]+)?(?:me\s+)?mostr[ae]\s+(?P<assunto>.+)$",
    re.IGNORECASE)
_FICHA_FECHAR = re.compile(
    r"\b(?:fech\w+|tir\w+|remov\w+|escond\w+|sum\w+)\b(?:\s+\w+){0,2}\s+"
    r"\b(?:ficha|dossi[êe]|pesquisa|imagem|tela)\b",
    re.IGNORECASE)

# Respostas de confirmação (para ações que alteram dados).
_SIM = {"sim", "claro", "isso", "confirmo", "confirmar", "confirma", "pode",
        "manda", "positivo", "ok", "okay", "yes", "exato", "perfeito",
        "isso mesmo", "com certeza", "pode ser", "vai", "faz"}
_NAO = {"não", "nao", "cancela", "cancelar", "negativo", "deixa", "esquece",
        "para", "melhor não", "melhor nao", "não precisa", "nao precisa"}

def _sem_acento(s: str) -> str:
    """Minúsculas sem acento, para comparar 'até logo' == 'ate logo'."""
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _INSTRUCAO_EVENTO() -> str:
    """Instrução para o GPT extrair os dados de um evento (com a data de hoje)."""
    from datetime import datetime
    dias = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
            "sexta-feira", "sábado", "domingo"]
    hoje = datetime.now()
    return (
        "Você extrai dados de um evento de agenda a partir do texto do usuário. "
        f"Hoje é {hoje:%Y-%m-%d} ({dias[hoje.weekday()]}). "
        "Responda SOMENTE um JSON com as chaves: "
        "titulo (string curta do compromisso), "
        "data (formato YYYY-MM-DD), "
        "hora (HH:MM em 24h, ou null se o usuário não disser hora), "
        "duracao_min (inteiro; use 60 se não disser), "
        "dia_inteiro (true se não houver hora). "
        "Resolva datas relativas (amanhã, hoje, sexta que vem) pela data de hoje. "
        "Não invente hora se ela não foi dita."
    )


_INSTRUCAO_EMAIL = (
    "Você extrai os campos de um email a ser enviado, a partir do pedido do "
    "usuário. Responda SOMENTE um JSON com as chaves: "
    "para (endereço de email OU o nome da pessoa, exatamente como o usuário disse), "
    "assunto (curto; se o usuário não disser, gere um assunto curto adequado), "
    "corpo (o texto da mensagem). "
    "O corpo deve ser FIEL e CONCISO — escreva apenas o que o usuário pediu, "
    "sem inventar saudações longas, despedidas ou assinatura, a menos que ele "
    "peça. Não invente destinatário nem conteúdo além do solicitado."
)

_INSTRUCAO_WHATSAPP = (
    "Você extrai os campos de uma mensagem de WhatsApp a ser enviada, a partir "
    "do pedido do usuário. Responda SOMENTE um JSON com as chaves: "
    "para (o nome do contato OU um número de telefone, exatamente como o usuário "
    "disse), mensagem (o texto a enviar). "
    "A mensagem deve ser FIEL e CONCISA — apenas o que o usuário pediu, sem "
    "inventar saudações ou conteúdo extra."
)


# Estados possíveis, usados pelo HUD para animar o anel.
IDLE = "idle"
LISTENING = "listening"
THINKING = "thinking"
SPEAKING = "speaking"


class Assistant:
    def __init__(
        self,
        on_state: Callable[[str], None] | None = None,
        on_reply: Callable[[str], None] | None = None,
        on_map: Callable[[dict | None], None] | None = None,
        on_search: Callable[[dict | None], None] | None = None,
        on_window: Callable[[str], None] | None = None,
    ):
        self._on_state = on_state or (lambda _s: None)
        self._on_reply = on_reply or (lambda _t: None)
        # Recebe {nome, lat, lon, zoom, bbox} para exibir, ou None para fechar.
        self._on_map = on_map or (lambda _d: None)
        # Recebe {titulo, resumo, imagem, url} da ficha, ou None para fechar.
        self._on_search = on_search or (lambda _d: None)
        # Recebe "frente" ou "tras" para trazer/enviar a janela do HUD.
        self._on_window = on_window or (lambda _a: None)

        self.brain = Brain()
        self.speaker = Speaker()
        self.listener = Listener()
        self.memory = ObsidianMemory()
        self.wake = create_wake_word() if settings.WAKE_WORD_ENABLED else None

        # Ação aguardando confirmação (ex.: criar evento, enviar email).
        self._pending: dict | None = None

    # -- capacidades detectadas em runtime --
    @property
    def voice_input_available(self) -> bool:
        return self.listener.available

    @property
    def wake_word_available(self) -> bool:
        return self.wake is not None and self.wake.available

    # -- estado --
    def _set_state(self, state: str) -> None:
        self._on_state(state)

    # -- fluxo principal --
    def process_text(self, text: str) -> str:
        """
        Recebe uma frase (digitada ou transcrita), decide entre comando local
        e cérebro, fala a resposta e devolve o texto respondido.
        """
        text = (text or "").strip()
        if not text:
            self._set_state(IDLE)
            return ""

        # -1) "esquece o que eu disse": cancela pendência, descarta o que veio
        #     ANTES e processa só o que veio DEPOIS (se algo veio).
        resto = self._checar_esquecer(text)
        if resto is not None:
            tinha_pendencia = self._pending is not None
            self._pending = None
            if resto:
                return self.process_text(resto)   # processa só o "depois"
            if not tinha_pendencia:
                # Sem pendência: o "errado" foi a última troca do chat -> some.
                try:
                    self.brain.esquecer_ultima()
                except Exception:  # noqa: BLE001
                    pass
            reply = f"Esquecido, {settings.USER_TITLE}. Pode falar."
            self._on_reply(reply)
            self._falar(reply)
            self._set_state(IDLE)
            return reply

        reply: str | None = None

        # 0) Há uma ação aguardando confirmação (ex.: criar evento)? Tem prioridade.
        if self._pending is not None:
            reply = self._resolve_pending(text)

        # 1) Criar evento na agenda (ação com confirmação antes de gravar).
        if reply is None:
            reply = self._handle_calendar_create(text)
        # 2) Enviar email (ação com confirmação antes de enviar).
        if reply is None:
            reply = self._handle_email_send(text)
        # 2b) Enviar WhatsApp (ação com confirmação antes de enviar).
        if reply is None:
            reply = self._handle_whatsapp_send(text)
        # 2b2) Sistema: desligar/reiniciar/suspender (confirma) e cancelar.
        if reply is None:
            reply = self._handle_system_intent(text)
        # 2b4) Controle do PC: abrir/fechar apps, pastas, volume, travar tela.
        if reply is None:
            reply = apps.handle(text)
        # 2b5) Janela do HUD: "vem pra frente" / "pra trás".
        if reply is None:
            reply = self._handle_window_intent(text)
        # 2c) Mapa no HUD (abrir/fechar) — antes das buscas de leitura.
        if reply is None:
            reply = self._handle_map_intent(text)
        # 3) Integrações de leitura (Agenda / Gmail / Spotify) — sem API do GPT.
        if reply is None:
            reply = integrations.handle(text)
        # 3b) Ficha "Me mostre X" — depois das integrações (que têm prioridade).
        if reply is None:
            reply = self._handle_search_intent(text)
        # 4) Intenções de memória (Obsidian) — sem API.
        if reply is None:
            reply = self._handle_memory_intent(text)
        # 5) Comando local (horas, data, abrir site) — sem API.
        if reply is None:
            reply = local_commands.handle(text)
        # 6) Cérebro (OpenAI), com memória relevante da vault como contexto.
        if reply is None:
            self._set_state(THINKING)
            context = self.memory.recall_context(text) if self.memory.enabled else ""
            reply = self.brain.think(text, context=context)

        self._on_reply(reply)
        self._falar(reply)
        self._set_state(IDLE)
        return reply

    # ----------------------------------------------------------------- falar
    def _falar(self, texto: str) -> None:
        """
        Fala a resposta com estado SPEAKING. Se houver música tocando no
        Spotify, pausa antes e retoma depois (ducking) — controlado por
        settings.DUCK_MUSICA.

        BARGE-IN: se settings.BARGE_IN estiver ligado, um monitor escuta a wake
        word ENQUANTO o JARVIS fala; ao ouvir "Ei Jarvis", corta a fala na hora.
        Como o fluxo de voz volta a ouvir logo após falar (conversa contínua),
        o efeito é: você diz "Jarvis", ele cala e já fica te ouvindo.
        """
        if not (self.speaker.enabled and texto):
            return

        pausou = False
        if settings.DUCK_MUSICA and settings.SPOTIFY_ENABLED:
            try:
                from core.integrations import spotify
                pausou = spotify.pausar_para_fala()
            except Exception:  # noqa: BLE001
                pausou = False

        self._set_state(SPEAKING)

        # Liga o monitor de barge-in (se habilitado e houver wake word).
        monitor = None
        self._barge_parar = False
        self.fala_interrompida = False
        if settings.BARGE_IN and self.wake_word_available:
            monitor = threading.Thread(target=self._monitor_barge_in, daemon=True)
            monitor.start()

        try:
            self.speaker.speak(texto)
        finally:
            # Encerra o monitor: se a fala acabou sozinha, desbloqueia o wait().
            if monitor is not None:
                self._barge_parar = True
                self.wake.stop()
                monitor.join(timeout=1.0)
            if pausou:
                try:
                    from core.integrations import spotify
                    spotify.retomar_para_fala()
                except Exception:  # noqa: BLE001
                    pass

    def _monitor_barge_in(self) -> None:
        """
        (thread) Escuta a wake word durante a fala e a interrompe ao ouvi-la.

        Usa um limiar mais alto (BARGE_IN_LIMIAR) para a própria voz do JARVIS,
        captada pelo microfone, não disparar sozinha.
        """
        try:
            detectou = self.wake.wait(limiar=settings.BARGE_IN_LIMIAR)
        except Exception:  # noqa: BLE001
            detectou = False
        if detectou and not self._barge_parar:
            self.fala_interrompida = True
            print("[BARGE-IN] Wake word durante a fala — interrompendo.")
            self.speaker.stop()

    def saudacao(self) -> None:
        """
        Fala a saudação de "estou pronto" uma vez, quando a wake word acaba de
        armar. Como isso leva ~30-40s no boot (disco frio), a fala avisa você
        que já pode falar 'Ei Jarvis'.
        """
        if settings.SAUDACAO_INICIAL and settings.SAUDACAO_TEXTO:
            self._on_reply(settings.SAUDACAO_TEXTO)
            self._falar(settings.SAUDACAO_TEXTO)
            self._set_state(IDLE)

    # ------------------------------------------------------- ações c/ confirmação
    def _resolve_pending(self, text: str) -> str | None:
        """
        Interpreta a resposta a uma confirmação pendente.
        - "sim" -> executa a ação e devolve o resultado.
        - "não" -> cancela.
        - ambíguo -> descarta a pendência e devolve None (vira comando novo).
        """
        t = text.lower().strip(" .!?")
        pend = self._pending

        # Pendência de ESCOLHA entre contatos homônimos (ex.: "Vô Aldemar" ou
        # "Vô Gilmar") — tratada antes do sim/não.
        if "escolha" in pend:
            return self._resolver_escolha(text, pend)

        if any(t == s or t.startswith(s + " ") for s in _SIM):
            self._pending = None
            self._set_state(THINKING)
            return pend["executar"]()
        if any(t == n or t.startswith(n + " ") for n in _NAO):
            self._pending = None
            return f"Cancelado, {settings.USER_TITLE}."
        # Não foi sim nem não: desiste da confirmação e trata como comando novo.
        self._pending = None
        return None

    def _resolver_escolha(self, text: str, pend: dict) -> str | None:
        """
        Trata a resposta a uma pergunta de escolha entre contatos homônimos.
        Ao identificar a opção, monta a confirmação normal de envio; se não
        entender, repergunta; se for "não", cancela.
        """
        from core.integrations import whatsapp

        user = settings.USER_TITLE
        opcoes = pend["escolha"]
        escolhido = self._casar_opcao(text, opcoes)

        if escolhido is None:
            t = text.lower().strip(" .!?")
            if any(t == n or t.startswith(n + " ") for n in _NAO):
                self._pending = None
                return f"Cancelado, {user}."
            rotulos = " ou ".join(rot for rot, _ in opcoes)
            return f"Não entendi qual, {user}. {rotulos}?"

        rotulo, numero = escolhido
        mensagem = pend["mensagem"]
        self._pending = {"executar": lambda: whatsapp.enviar(numero, mensagem)}
        return (f"Vou mandar no WhatsApp para {rotulo}, dizendo: "
                f"\"{mensagem}\". Confirma o envio, {user}?")

    def _casar_opcao(self, text: str, opcoes: list) -> tuple | None:
        """
        Casa a fala com uma das opções: pelo nome distintivo ("Aldemar",
        "Gilmar") ou pela ordem ("o primeiro", "o segundo", "um", "dois").
        """
        t = _sem_acento(text)
        # 1) Pelo nome próprio (última palavra do rótulo, ex.: "gilmar").
        for rotulo, numero in opcoes:
            chave = _sem_acento(rotulo).split()[-1]
            if chave and re.search(rf"\b{re.escape(chave)}\b", t):
                return (rotulo, numero)
        # 2) Pela posição.
        ordinais = [
            ("primeiro", "1o", "um", "1"),
            ("segundo", "2o", "dois", "2"),
            ("terceiro", "3o", "tres", "3"),
        ]
        for i, (rotulo, numero) in enumerate(opcoes):
            if i < len(ordinais) and any(
                    re.search(rf"\b{p}\b", t) for p in ordinais[i]):
                return (rotulo, numero)
        return None

    def _handle_calendar_create(self, text: str) -> str | None:
        """Detecta 'adicione/marque ... no calendário', parseia e pede confirmação."""
        if not settings.GOOGLE_ENABLED:
            return None
        if not (_EV_VERBO.search(text) and _EV_ALVO.search(text)):
            return None

        from datetime import datetime

        from core.integrations import calendar

        user = settings.USER_TITLE
        self._set_state(THINKING)
        dados = self.brain.extract_json(_INSTRUCAO_EVENTO(), text)

        titulo = (dados.get("titulo") or "").strip()
        data_str = (dados.get("data") or "").strip()
        hora = dados.get("hora")
        dia_inteiro = bool(dados.get("dia_inteiro", not hora))
        duracao = int(dados.get("duracao_min") or 60)

        if not titulo or not data_str:
            return (f"Não consegui entender o evento, {user}. Tente, por exemplo: "
                    "\"adicione dentista no calendário dia 25 de julho às 15h\".")
        try:
            ano, mes, dia = (int(x) for x in data_str.split("-"))
            if hora and not dia_inteiro:
                hh, mm = (int(x) for x in str(hora).split(":"))
                inicio = datetime(ano, mes, dia, hh, mm)
            else:
                inicio = datetime(ano, mes, dia)
                dia_inteiro = True
        except Exception:  # noqa: BLE001
            return f"Não entendi a data do evento, {user}."

        # Guarda a ação e pede confirmação (só grava após o "sim").
        self._pending = {
            "executar": lambda: calendar.criar_evento(
                titulo, inicio, duracao, dia_inteiro
            ),
        }
        return f"Vou criar o evento {calendar.descrever(titulo, inicio, dia_inteiro)}. Confirma, {user}?"

    def _handle_email_send(self, text: str) -> str | None:
        """Detecta 'envie um email para ...', parseia, resolve o contato e confirma."""
        if not settings.GOOGLE_ENABLED:
            return None
        if not (_EM_VERBO.search(text) and _EM_ALVO.search(text)):
            return None

        from core.integrations import gmail

        user = settings.USER_TITLE
        self._set_state(THINKING)
        dados = self.brain.extract_json(_INSTRUCAO_EMAIL, text)

        para = (dados.get("para") or "").strip()
        assunto = (dados.get("assunto") or "").strip() or "(sem assunto)"
        corpo = (dados.get("corpo") or "").strip()

        if not para or not corpo:
            return (f"Não entendi o email, {user}. Tente: \"envie um email para "
                    "joao@exemplo.com dizendo que chego atrasado\".")

        # Resolve o destinatário: endereço direto, ou nome -> busca nas conversas.
        if "@" in para:
            destino, exibicao = para, para
        else:
            email = gmail.resolver_email(para)
            if not email:
                return (f"Não achei o email de {para} nas suas conversas, {user}. "
                        "Me diga o endereço completo.")
            destino, exibicao = email, f"{para} ({email})"

        self._pending = {
            "executar": lambda: gmail.enviar(destino, assunto, corpo),
        }
        return (f"Vou enviar para {exibicao}, com assunto \"{assunto}\", dizendo: "
                f"\"{corpo}\". Confirma o envio, {user}?")

    def _handle_whatsapp_send(self, text: str) -> str | None:
        """Detecta 'manda um zap pro ...', parseia, resolve o contato e confirma."""
        if not settings.WHATSAPP_ENABLED:
            return None
        if not (_WA_VERBO.search(text) and _WA_ALVO.search(text)):
            return None

        from core.integrations import whatsapp

        user = settings.USER_TITLE
        self._set_state(THINKING)
        dados = self.brain.extract_json(_INSTRUCAO_WHATSAPP, text)

        para = (dados.get("para") or "").strip()
        mensagem = (dados.get("mensagem") or "").strip()
        if not para or not mensagem:
            return (f"Não entendi a mensagem, {user}. Tente: \"manda um zap pro "
                    "João dizendo que já estou indo\".")

        # Contato AMBÍGUO (ex.: "vô" -> Aldemar OU Gilmar)? Pergunta qual antes
        # de qualquer coisa. Guarda a mensagem para enviar após a escolha.
        opcoes = whatsapp.grupo_ambiguo(para)
        if opcoes:
            self._pending = {"escolha": opcoes, "mensagem": mensagem}
            rotulos = " ou ".join(rot for rot, _ in opcoes)
            return f"{rotulos}, {user}?"

        # Resolve o destinatário: número direto, ou nome -> apelidos/contatos.
        so_digitos = re.sub(r"\D", "", para)
        if len(so_digitos) >= 10:
            numero = so_digitos
        else:
            numero = whatsapp.resolver_contato(para)
            if not numero:
                return (f"Não achei o contato \"{para}\" no seu WhatsApp, {user}. "
                        "Me diga o número com DDD.")

        self._pending = {
            "executar": lambda: whatsapp.enviar(numero, mensagem),
        }
        # Mostra só o nome/rótulo que você falou — nunca o número.
        return (f"Vou mandar no WhatsApp para {para}, dizendo: "
                f"\"{mensagem}\". Confirma o envio, {user}?")

    def _handle_map_intent(self, text: str) -> str | None:
        """Detecta 'mostre o mapa de X' / 'onde fica X' / 'feche o mapa'."""
        if not settings.MAPA_ATIVO:
            return None

        user = settings.USER_TITLE

        # Fechar o mapa.
        if _MAPA_FECHAR.search(text):
            self._on_map(None)
            return f"Mapa fechado, {user}."

        m = _MAPA_ABRIR.search(text)
        if not m:
            return None
        # O padrão tem três variações; usa a que casou.
        lugar = next(
            (m.group(g) for g in ("lugar", "lugar4", "lugar2", "lugar3") if m.group(g)),
            "",
        ).strip(" ?.!,")
        # tira um "no mapa" que sobre no fim ("onde fica Paris no mapa")
        lugar = re.sub(r"\s+n[oa]\s+mapa$", "", lugar, flags=re.IGNORECASE).strip()
        if not lugar:
            return f"Qual lugar devo mostrar, {user}?"

        from core.integrations import mapa

        self._set_state(THINKING)
        dados = mapa.buscar_lugar(lugar)
        if dados is None:
            return f"Não encontrei \"{lugar}\" no mapa, {user}."
        self._on_map(dados)          # o HUD desenha
        return mapa.descrever(dados)

    def _handle_system_intent(self, text: str) -> str | None:
        """Desligar / reiniciar / suspender (com confirmação) e cancelar."""
        if not settings.SHUTDOWN_ENABLED:
            return None
        user = settings.USER_TITLE
        t = _sem_acento(text)          # padrões são sem acento
        from core import sistema

        # Cancelar tem prioridade (é o "abortar" de um agendamento).
        if _CANCELAR_SIS.search(t):
            return sistema.cancelar_desligamento()

        if _REINICIAR.search(t):
            self._pending = {"executar": sistema.reiniciar}
            return f"Reiniciando o computador, {user}. Confirma?"
        if _SUSPENDER.search(t):
            self._pending = {"executar": sistema.suspender}
            return f"Suspendendo o computador, {user}. Confirma?"
        if _DESLIGAR.search(t):
            self._pending = {"executar": sistema.desligar}
            return f"Desligando, {user}. Confirma?"
        return None

    def _checar_esquecer(self, text: str) -> str | None:
        """
        Detecta "esquece o que eu disse" (e afins). Devolve o texto que veio
        DEPOIS do comando (string, possivelmente vazia) — ou None se não for
        esse comando.
        """
        t = _sem_acento(text)
        m = _ESQUECER_FORTE.search(t)
        if m is None:
            m = _ESQUECER_INICIO.match(t)   # forma fraca: só no começo
        if m is None:
            return None
        # _sem_acento preserva o tamanho da string, então os índices batem com
        # o texto ORIGINAL (com acento).
        resto = text[m.end():].strip(" ,.;:!?-—")
        resto = re.sub(r"^(?:e|ent[aã]o|agora|mas|a[íi]|ah|,)\s+", "", resto,
                       flags=re.IGNORECASE)
        return resto

    def _handle_window_intent(self, text: str) -> str | None:
        """
        "vem pra frente" / "frente" -> traz o HUD à frente de tudo.
        "pra trás" / "atrás"       -> manda o HUD para trás do app anterior.

        A ação real (raise/lower da janela) roda na THREAD PRINCIPAL do Qt via
        o callback on_window (ver ui/window.py) — daqui só disparamos.
        """
        if not settings.JANELA_CONTROLE:
            return None
        user = settings.USER_TITLE
        t = _sem_acento(text)

        # Ordem importa: "sair da tela cheia" antes de "tela cheia"; e "trás"
        # antes de "frente" (para "sai da frente e vai pra trás" ir para trás).
        if _JANELA_NORMAL.search(t):
            self._on_window("normal")
            return f"Voltando ao normal, {user}."
        if _JANELA_CHEIA.search(t):
            self._on_window("cheia")
            return f"Tela cheia, {user}."
        if _JANELA_TRAS.search(t):
            self._on_window("tras")
            return f"Saindo da frente, {user}."
        if _JANELA_FRENTE.search(t):
            self._on_window("frente")
            return f"Aqui estou, {user}."
        return None

    def _handle_search_intent(self, text: str) -> str | None:
        """Detecta 'me mostre X' -> ficha visual (foto + resumo) no HUD."""
        if not settings.PESQUISA_ATIVA:
            return None

        user = settings.USER_TITLE

        if _FICHA_FECHAR.search(text):
            self._on_search(None)
            return f"Pronto, {user}."

        m = _FICHA_ABRIR.match(text)
        if not m:
            return None
        assunto = (m.group("assunto") or "").strip(" ?.!,")
        # "me mostre o mapa de X" já foi tratado antes; ignora "no mapa".
        if not assunto or "mapa" in assunto.lower():
            return None

        from core.integrations import pesquisa

        self._set_state(THINKING)
        dados = pesquisa.buscar(assunto)
        if dados is None:
            return f"Não encontrei nada sobre \"{assunto}\", {user}."
        self._on_search(dados)          # o HUD desenha a ficha
        return pesquisa.descrever(dados)

    def _handle_memory_intent(self, text: str) -> str | None:
        """
        Trata comandos de memória sobre a vault do Obsidian.
        Devolve a resposta se for um comando de memória; None caso contrário.
        """
        if not self.memory.enabled:
            return None
        titulo = settings.USER_TITLE

        # Salvar uma memória.
        m = _SAVE_RE.match(text)
        if m:
            conteudo = m.group(1).strip(" .,:;")
            if not conteudo:
                return f"O que devo anotar, {titulo}?"
            rel = self.memory.save_memory(conteudo)
            self._on_reply(f"Anotado: {conteudo}")
            return f"Anotado, {titulo}. Guardei em {rel}."

        # Buscar/relembrar nas notas.
        m = _RECALL_RE.match(text)
        if m:
            consulta = m.group(1).strip(" ?.!")
            hits = self.memory.search(consulta)
            if not hits:
                return (f"Não encontrei nada sobre \"{consulta}\" nas suas notas, "
                        f"{titulo}.")
            # Deixa o cérebro responder com base nas notas encontradas.
            self._set_state(THINKING)
            contexto = self.memory.recall_context(consulta)
            pergunta = (f"Com base nas minhas anotações, responda de forma breve: "
                        f"o que há sobre \"{consulta}\"?")
            return self.brain.think(pergunta, context=contexto)

        return None

    def wait_for_wake_word(self) -> bool:
        """
        Bloqueia ouvindo em segundo plano até você dizer "Jarvis".
        Ao detectar, dá o sinal (bipe + estado LISTENING) e devolve True.
        Devolve False se a escuta foi interrompida (fechamento do app).
        """
        if not self.wake_word_available:
            return False
        detected = self.wake.wait()
        if detected:
            sound.activation_beep()      # sinal sonoro
            self._set_state(LISTENING)   # sinal visual (anel "ouvindo")
        return detected

    def listen_command(self, timeout: float | None = None) -> str | None:
        """
        Grava o comando com detecção de fala/silêncio (VAD) e devolve o texto
        transcrito (ou None se você não falou dentro do tempo).

        `timeout` sobrescreve quanto esperar você COMEÇAR a falar — usado na
        conversa contínua, que espera menos antes de encerrar por silêncio.
        """
        if not self.listener.available:
            return None
        self._set_state(LISTENING)
        heard = self.listener.listen_command(timeout=timeout)
        self._set_state(IDLE)
        return heard

    # ------------------------------------------------------- conversa contínua
    def eh_despedida(self, text: str) -> bool:
        """
        True se a frase foi SÓ uma despedida ("tchau", "até logo"...).

        Exige que a frase inteira seja a despedida (ignorando "jarvis" e
        pontuação) — assim "manda um zap dizendo tchau" NÃO encerra a conversa.
        """
        t = _sem_acento(text).strip(" .,!?;")
        # remove um "jarvis" no início ou no fim
        for _ in range(2):
            for palavra in ("jarvis", "ei jarvis", "ei"):
                if t.startswith(palavra + " "):
                    t = t[len(palavra):].strip()
                elif t.endswith(" " + palavra):
                    t = t[: -len(palavra)].strip()
        return t in {_sem_acento(p) for p in settings.PALAVRAS_DESPEDIDA}

    def despedir(self) -> str:
        """Resposta de despedida (falada) e limpeza do estado da conversa."""
        import random
        titulo = settings.USER_TITLE
        self._pending = None          # descarta confirmação pendente, se houver
        # Fecha o mapa e a ficha, devolvendo o HUD ao padrão (o JS ignora se já
        # estiverem fechados). Só no "tchau": no silêncio eles continuam
        # abertos, porque você pode estar justamente olhando.
        self._on_map(None)
        self._on_search(None)
        frases = [
            f"Até logo, {titulo}.",
            f"Estarei por aqui, {titulo}.",
            f"À sua disposição, {titulo}.",
            f"Como quiser, {titulo}.",
        ]
        resposta = random.choice(frases)
        self._on_reply(resposta)
        self._falar(resposta)
        self._set_state(IDLE)
        return resposta

    def encerrar_conversa(self) -> None:
        """Chamado quando a conversa termina por silêncio: limpa pendências."""
        self._pending = None

    def stop_listening(self) -> None:
        """Interrompe a espera pela wake word (usado ao fechar o app)."""
        if self.wake is not None:
            self.wake.stop()

    def close(self) -> None:
        if self.wake is not None:
            self.wake.close()

    def reset_conversation(self) -> None:
        self.brain.reset()
