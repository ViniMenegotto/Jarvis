"""
Camada gráfica: janela PySide6 com o HUD (QWebEngineView) e a thread do
assistente. O Python e o HUD trocam o estado atual via QWebChannel.
"""

import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QMainWindow

from config import settings

# NÃO importamos core.assistant aqui: ele puxa openai, google, spotipy,
# elevenlabs... — dezenas de segundos de import no boot (disco frio). Isso
# atrasaria a ABERTURA do HUD. O import acontece na thread do worker (run()),
# com o HUD já na tela. Só usamos o tipo para anotação.
if TYPE_CHECKING:
    from core.assistant import Assistant

_HUD_HTML = Path(__file__).with_name("hud.html")


class Bridge(QObject):
    """
    Objeto exposto ao JavaScript do HUD (ver ui/hud.js) e ponto de emissão de
    TODOS os sinais vindos do worker.

    O worker roda numa `threading.Thread` comum (NÃO uma QThread — ver
    AssistantWorker) e não pode ter sinais próprios. Ele emite pelos sinais
    DESTE QObject, que vive na thread principal; o Qt entrega os sinais na
    thread do HUD via conexão enfileirada (thread-safe).
    """
    stateChanged = Signal(str)      # idle | listening | thinking | speaking
    replied = Signal(str)           # texto respondido pelo JARVIS
    ready = Signal(bool)            # emitido com voice_input_available
    mapaSolicitado = Signal(str)    # JSON com {nome, lat, lon, zoom, bbox}
    mapaFechado = Signal()
    dossieSolicitado = Signal(str)  # JSON com {titulo, resumo, imagem, url}
    dossieFechado = Signal()
    janelaOrdem = Signal(str)       # "frente" | "tras" — z-order da janela


class AssistantWorker(threading.Thread):
    """
    Roda o assistente numa thread comum do Python para o HUD nunca travar.

    IMPORTANTE — por que thread comum e NÃO QThread: criar o modelo da wake
    word (openWakeWord / onnxruntime) e o PyAudio DENTRO de uma QThread TRAVA
    indefinidamente nesta máquina, com o QtWebEngine já iniciado. Numa thread
    comum do Python (ou na principal) funciona normalmente. Por isso o worker
    é uma threading.Thread e fala com o HUD só por sinais do `Bridge`.

    Cria o Assistant *dentro* da thread (TTS/STT/OpenAI usados aqui mesmo).
    """

    def __init__(self, bridge: "Bridge") -> None:
        super().__init__(daemon=True)
        self._running = True
        self.bridge = bridge
        self.assistant: Assistant | None = None

    def _emitir_mapa(self, dados) -> None:
        """Callback do Assistant: manda o lugar (ou None p/ fechar) ao HUD."""
        if dados is None:
            self.bridge.mapaFechado.emit()
        else:
            self.bridge.mapaSolicitado.emit(json.dumps(dados, ensure_ascii=False))

    def _emitir_dossie(self, dados) -> None:
        """Callback do Assistant: manda a ficha (ou None p/ fechar) ao HUD."""
        if dados is None:
            self.bridge.dossieFechado.emit()
        else:
            self.bridge.dossieSolicitado.emit(json.dumps(dados, ensure_ascii=False))

    def _emitir_janela(self, acao: str) -> None:
        """Callback do Assistant: pede à janela do HUD para vir à frente/trás."""
        self.bridge.janelaOrdem.emit(acao)

    def run(self) -> None:
        try:
            # Import pesado (openai, google, spotipy, elevenlabs, openwakeword)
            # feito AQUI, na thread do worker — o HUD já está visível.
            from core.assistant import Assistant

            self.assistant = Assistant(
                on_state=self.bridge.stateChanged.emit,
                on_reply=self.bridge.replied.emit,
                on_map=self._emitir_mapa,
                on_search=self._emitir_dossie,
                on_window=self._emitir_janela,
            )
        except Exception as exc:  # noqa: BLE001
            self.bridge.replied.emit(f"[ERRO ao iniciar o JARVIS] {exc}")
            self.bridge.ready.emit(False)
            return

        voice = settings.DEFAULT_MODE == "voice" and self.assistant.voice_input_available
        self.bridge.ready.emit(self.assistant.voice_input_available)

        try:
            if voice:
                self._voice_loop()
            else:
                self._text_loop()
        finally:
            self.assistant.close()  # libera o PyAudio da wake word

    def _voice_loop(self) -> None:
        use_wake = self.assistant.wake_word_available
        if use_wake:
            print(f"\n[JARVIS] Ouvindo em segundo plano. Diga "
                  f"\"{settings.WAKE_WORD.capitalize()}\" para ativar.\n")
        else:
            print("\n[JARVIS] Modo voz ativo (sem wake word). Fale com o microfone.\n")

        # Avisa (por voz) que está pronto — a wake word acabou de armar.
        self.assistant.saudacao()

        while self._running:
            if use_wake:
                # 1) Espera a wake word (bloqueante, offline). Dá bipe + LISTENING.
                if not self.assistant.wait_for_wake_word():
                    continue  # interrompido (fechando) ou nada detectado
            else:
                self.stateChanged.emit("listening")

            # 2) CONVERSA: fica ouvindo comando após comando, sem exigir a
            #    wake word de novo. Sai ao ouvir uma despedida ("tchau") ou
            #    após CONVERSA_SILENCIO_MAX segundos sem você falar.
            primeira = True
            while self._running:
                espera = (None if primeira
                          else settings.CONVERSA_SILENCIO_MAX)
                heard = self.assistant.listen_command(timeout=espera)

                if not heard:
                    if primeira:
                        break          # nem falou depois do "Ei Jarvis"
                    print("[JARVIS] Conversa encerrada por silêncio.\n")
                    self.assistant.encerrar_conversa()
                    break
                primeira = False
                print(f"você: {heard}")

                # 3) Despedida encerra a conversa (sem ir para o GPT).
                if self.assistant.eh_despedida(heard):
                    print(f"JARVIS: {self.assistant.despedir()}\n")
                    break

                # 4) Processa e responde — e segue ouvindo.
                reply = self.assistant.process_text(heard)
                print(f"JARVIS: {reply}\n")

                if not settings.CONVERSA_CONTINUA:
                    break              # modo antigo: uma pergunta por ativação

    def _text_loop(self) -> None:
        print("\n[JARVIS] Modo texto. Digite e tecle Enter. ('sair' encerra)\n")
        while self._running:
            try:
                text = input("você> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if text.lower() in {"sair", "exit", "quit"}:
                break
            if not text:
                continue
            reply = self.assistant.process_text(text)
            print(f"JARVIS: {reply}\n")

    def stop(self) -> None:
        self._running = False
        # Interrompe a escuta da wake word para a thread poder encerrar.
        if self.assistant is not None:
            self.assistant.stop_listening()


class JarvisWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("JARVIS")
        self.resize(1280, 800)
        self.setStyleSheet("background:#131519;")

        # --- HUD ---
        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)

        # O HUD é carregado de file://, e o QWebEngine bloqueia conteúdo remoto
        # em páginas locais por padrão — sem isto os tiles do mapa NÃO baixam
        # (ficam no DOM com naturalWidth 0 e o mapa aparece vazio).
        cfg = self.view.settings()
        cfg.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)

        self.bridge = Bridge()
        self.channel = QWebChannel()
        self.channel.registerObject("bridge", self.bridge)
        self.view.page().setWebChannel(self.channel)

        self.view.load(QUrl.fromLocalFile(str(_HUD_HTML)))

        # --- Thread do assistente ---
        # O worker é uma threading.Thread comum e emite tudo pelo `bridge`
        # (as conexões de sinal já estão feitas: bridge -> HUD/JS). O único
        # sinal com slot Python nosso é `replied`.
        self.bridge.replied.connect(self._on_reply)
        # Ordem de z-order da janela ("frente"/"tras") — roda na thread principal.
        self.bridge.janelaOrdem.connect(self._ordem_janela)
        self.worker = AssistantWorker(self.bridge)

        # Deixamos o HUD aparecer primeiro; um instante depois iniciamos o
        # worker, que faz os imports pesados e constrói o Assistant JÁ na sua
        # própria thread. Numa thread comum isso funciona; numa QThread travava.
        QTimer.singleShot(300, self.worker.start)

        # --- Atalhos: F11 alterna tela cheia, Esc sai ---
        QShortcut(QKeySequence(Qt.Key_F11), self, self._toggle_fullscreen)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.close)

    @Slot(str)
    def _on_reply(self, text: str) -> None:
        # Ganchо para, no futuro, mostrar a resposta também no HUD.
        pass

    @Slot(str)
    def _ordem_janela(self, acao: str) -> None:
        """
        (thread principal) Traz o HUD à frente ("frente") ou o manda para trás
        do app anterior ("tras"). O Qt sozinho nem sempre consegue trazer à
        frente quando o JARVIS não é o app ativo, então reforçamos com a API
        do Windows (ver _win_frente).
        """
        if acao == "cheia":
            self.showFullScreen()
            self.raise_()
            self.activateWindow()
            self._win_frente()
        elif acao == "normal":
            self.showNormal()
            self.raise_()
            self.activateWindow()
        elif acao == "frente":
            # Desminimiza SEM sair da tela cheia (se estiver em fullscreen).
            if self.windowState() & Qt.WindowMinimized:
                self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
            self.show()
            self.raise_()
            self.activateWindow()
            self._win_frente()
        else:  # "tras"
            self.lower()
            self._win_tras()

    def _win_frente(self) -> None:
        """Força o foco pela API do Windows (contorna a restrição de foreground)."""
        try:
            import ctypes
            u = ctypes.windll.user32
            k = ctypes.windll.kernel32
            hwnd = int(self.winId())
            fg = u.GetForegroundWindow()
            th_fg = u.GetWindowThreadProcessId(fg, None)
            th_me = k.GetCurrentThreadId()
            # "Anexa" a fila de input do app ativo à nossa para o Windows
            # deixar trazer a janela à frente.
            u.AttachThreadInput(th_fg, th_me, True)
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
            u.AttachThreadInput(th_fg, th_me, False)
        except Exception:  # noqa: BLE001
            pass

    def _win_tras(self) -> None:
        """Manda a janela para o fundo do z-order pela API do Windows."""
        try:
            import ctypes
            u = ctypes.windll.user32
            hwnd = int(self.winId())
            HWND_BOTTOM = 1
            SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
            u.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0,
                           SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
        except Exception:  # noqa: BLE001
            pass

    def _toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def closeEvent(self, event) -> None:
        self.worker.stop()
        if self.worker.is_alive():
            self.worker.join(1.5)
        super().closeEvent(event)
