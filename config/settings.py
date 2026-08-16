"""
Configurações gerais do JARVIS.

Tudo que o usuário pode querer ajustar sem mexer na lógica fica aqui.
"""

# --- Identidade ---
USER_TITLE = "senhor"          # Como o JARVIS trata você: "senhor", "Tony", "chefe"...
ASSISTANT_NAME = "JARVIS"

# --- Modo de operação ---
# "text"  -> você digita, ele responde (voz opcional)
# "voice" -> ele escuta o microfone e responde falando
DEFAULT_MODE = "voice"

SPEAK_RESPONSES = True         # Falar as respostas em voz alta (TTS)

# --- Wake word "Jarvis" (escuta contínua offline) ---
WAKE_WORD_ENABLED = True
WAKE_WORD = "jarvis"           # palavra que ativa a escuta do comando

# Motor de wake word:
#   "openwakeword" -> RECOMENDADO. Detector dedicado (modelo ONNX minúsculo,
#                     ~1-2% de CPU). Grátis, offline, sem cadastro/chave.
#                     Palavra: "Ei Jarvis". Escolhido porque o Vosk exigia
#                     1,41x o tempo real nesta CPU (2 núcleos, 2013) e perdia
#                     áudio — medido em 23/07/2026.
#   "porcupine"    -> ótimo e reconhece só "Jarvis", mas exige AccessKey.
#   "vosk"         -> transcreve tudo e compara com aliases; pesado demais aqui.
# A ordem de fallback é: escolhido -> openwakeword -> vosk.
WAKE_ENGINE = "openwakeword"

# -- openWakeWord --
# Modelos prontos: "hey_jarvis", "alexa", "hey_mycroft", "hey_rhasspy"...
OWW_MODELO = "hey_jarvis"
# Confiança mínima (0..1). Menor = detecta mais fácil (e mais falso positivo).
OWW_LIMIAR = 0.5

# -- Barge-in (interromper a fala dizendo a wake word) --
# Se ligado, ao dizer "Ei Jarvis" ENQUANTO o JARVIS fala, ele para na hora e
# volta a te ouvir. Usa um limiar mais ALTO que o normal porque o microfone
# capta a própria voz do JARVIS enquanto ele fala (evita autodisparo). Se ele
# se interromper sozinho, suba o limiar; se custar a interromper, baixe.
BARGE_IN = True
BARGE_IN_LIMIAR = 0.7

# -- Porcupine --
PORCUPINE_KEYWORD = "jarvis"   # palavra nativa (ver pvporcupine.KEYWORDS)
PORCUPINE_SENSITIVITY = 0.6    # 0..1 — maior = detecta mais fácil (e mais falso+)

# -- Vosk (fallback) --
# "jarvis" não existe no vocabulário do modelo PT do Vosk; ele transcreve o som
# como palavra próxima ("jarbas", "árvores"...). Casamos contra estes aliases.
# Rode a calibração (README) e ajuste com o que aparecer na SUA voz.
# A comparação ignora acentos e maiúsculas.
WAKE_WORD_ALIASES = [
    "jarvis", "jarves", "jarbes", "jarbis", "jarbas", "arves",
    "arvores", "arvore", "tarvis", "darvis", "javes",
    # Calibrados na voz do usuário (tools/testar_wake.py): o modelo PT
    # transcreve o "Jarvis" dele como "jardim" de forma consistente.
    "jardim", "jarim", "jardins",
]
# Casamento tolerante (fonético): além de conferir os aliases exatos, aceita
# palavras PARECIDAS por similaridade. 0.72 = precisa ser ~72% parecida.
# Aumente (ex.: 0.80) se disparar à toa; diminua (ex.: 0.65) se não detectar.
WAKE_WORD_FUZZY = 0.72
VOSK_MODEL_PATH = "models/vosk-model-small-pt-0.3"  # relativo à raiz do projeto
ACTIVATION_BEEP = True         # tocar um bipe curto ao detectar a wake word

# --- Conversa contínua ---
# Depois de responder, o JARVIS continua ouvindo (sem precisar da wake word
# de novo). Isso também deixa natural responder "sim" nas confirmações.
CONVERSA_CONTINUA = True
# Segundos esperando você falar antes de encerrar a conversa por silêncio.
CONVERSA_SILENCIO_MAX = 12
# Frases que encerram a conversa. Precisam ser ditas SOZINHAS (com ou sem
# "jarvis"), para "manda um zap dizendo tchau" não encerrar por engano.
PALAVRAS_DESPEDIDA = [
    "tchau", "tchau tchau", "ate logo", "ate mais", "ate depois",
    "encerrar", "fim", "pode ir", "e tudo", "isso e tudo", "nada mais",
    "obrigado e tudo", "por enquanto e tudo",
]

# --- Microfone: fonte de áudio ---
# "local" = microfone do PC via PyAudio (padrão).
# "rede"  = microfone remoto que envia PCM 16-bit por UDP (ver core/mic_network.py).
# "auto"  = usa o de rede se estiver chegando áudio ao ligar; senão, o do PC.
MIC_FONTE = "local"
MIC_REDE_PORT = 3333           # porta UDP do microfone de rede
MIC_AUTO_ESPERA = 3.0          # segundos que o modo "auto" espera pela rede

# --- Microfone (ajuste fino da captação) ---
# Rode tools/calibrar_voz.py para descobrir os melhores valores para o SEU
# microfone e ambiente — ele mede e sugere os números para colar aqui.
MIC_DEVICE_INDEX = None        # None = microfone padrão; ou o número do dispositivo
MIC_ENERGY_THRESHOLD = None    # None = calibra sozinho; ou fixe (ex.: 300)
# Teto do valor auto-calibrado: sem isso, um ambiente barulhento deixa o
# limiar altíssimo e ele só ouve se você gritar.
MIC_ENERGY_MAX = 450
MIC_AJUSTE_RUIDO = 1.0         # segundos medindo o ruído ambiente ao iniciar

# Ganho por software: microfones fracos captam baixo demais e o
# reconhecimento erra tudo. Normalizamos o áudio até o pico alvo abaixo,
# sem estourar. Aumente MIC_GANHO_MAX se ainda ficar baixo.
MIC_GANHO_ATIVO = True
MIC_PICO_ALVO = 9000           # pico desejado (escala 0..32767)
# Com headset o sinal já chega forte, então o ganho quase não atua.
# Limite baixo evita distorção; aumente se voltar a usar o mic interno.
MIC_GANHO_MAX = 5.0
# Abaixo deste pico consideramos silêncio e NÃO amplificamos (senão o ruído
# de fundo seria elevado ao máximo e atrapalharia o reconhecimento).
MIC_PISO_SILENCIO = 250

# --- Voz (STT) — motor de transcrição do comando ---
# "whisper" -> OpenAI Whisper API: bem melhor em português e tolerante a
#              microfone ruim. Usa a OPENAI_API_KEY que você já tem.
#              Custo irrisório (~$0,0005 por comando).
# "google"  -> gratuito, sem chave, mas erra mais com áudio fraco.
# Se o Whisper falhar (sem internet/cota), cai para o Google automaticamente.
# Testado em 23/07/2026 com áudio fraco + ruidoso: o Whisper ALUCINOU
# ("manda um gráfico... já estou um bicho") enquanto o Google acertou a frase.
# Por isso o padrão é "google". Troque para "whisper" se quiser experimentar.
STT_ENGINE = "google"
STT_WHISPER_MODEL = "whisper-1"
STT_LANGUAGE = "pt-BR"
SILENCE_PAUSE = 1.3            # seg. de silêncio que encerram a frase (~1 a 1.5)
COMMAND_MAX_SECONDS = 30      # teto de segurança da gravação de um comando
COMMAND_START_TIMEOUT = 10   # seg. esperando você começar a falar após ativar

# --- Cérebro (OpenAI) ---
# O modelo real vem do .env (OPENAI_MODEL); este é só o fallback.
FALLBACK_MODEL = "gpt-4o-mini"
MAX_HISTORY_MESSAGES = 20      # Quantas mensagens manter na memória da sessão
TEMPERATURE = 0.7
MAX_TOKENS = 500

# --- Memória via Obsidian ---
# Pasta da sua vault do Obsidian (uma vault é só uma pasta de arquivos .md).
# Deixe "" para autodetectar a vault aberta (lê o obsidian.json do sistema).
OBSIDIAN_VAULT_PATH = r"C:\Users\Fabricio Menegotto\Documents\Obsidian Vault"
OBSIDIAN_JARVIS_FOLDER = "Jarvis"     # subpasta onde o Jarvis escreve (não mexe no resto)
MEMORY_ENABLED = True
MEMORY_CONTEXT_COUNT = 4              # quantas notas relevantes injetar no GPT por resposta
MEMORY_SNIPPET_CHARS = 500           # tamanho de cada trecho de nota usado como contexto
# Pastas da vault a ignorar na busca (config do Obsidian, lixeira, etc.).
MEMORY_IGNORE_DIRS = [".obsidian", ".trash", ".git"]

# --- Pesquisa "Me mostre ..." no HUD (ficha da Wikipédia PT, sem chave) ---
PESQUISA_ATIVA = True
PESQUISA_FRASES = 4        # quantas frases do resumo trazer

# --- Mapas no HUD ---
# Usa Leaflet com tiles "Dark Matter" da CARTO e geocoding do Nominatim
# (OpenStreetMap). Ambos GRATUITOS e sem chave de API — só precisam de internet.
MAPA_ATIVO = True

# --- Integração Spotify (API oficial via OAuth) ---
SPOTIFY_ENABLED = True
# ATENÇÃO: o Spotify NÃO aceita "localhost" — use o IP explícito 127.0.0.1.
# Este mesmo valor precisa estar cadastrado no painel do Spotify Developer.
SPOTIFY_REDIRECT_URI = "http://127.0.0.1:8888/callback"
SPOTIFY_TOKEN_CACHE = ".spotify_cache"   # token salvo aqui (não versionar)
SPOTIFY_VOLUME_STEP = 30                 # quanto "abaixa/aumenta o volume" muda (%)
# Se não houver dispositivo ativo, abre o app do Spotify sozinho (via .bat)
# e espera ele aparecer antes de tocar.
SPOTIFY_AUTO_ABRIR = True
SPOTIFY_ESPERA_APP = 25                  # segundos esperando o app ficar disponível
SPOTIFY_ESTABILIZAR = 5                  # segundos extras após o app abrir (fica pronto)
# Preferir tocar no COMPUTADOR (abre o app se preciso) em vez do celular.
# Também resolve o volume, que o Spotify do iPhone não deixa controlar.
SPOTIFY_PREFERIR_COMPUTADOR = True
# Permissões: ler o que toca + controlar a reprodução + ler suas playlists.
# ATENÇÃO: se mudar esta lista, apague o .spotify_cache e autorize de novo.
SPOTIFY_SCOPES = (
    "user-read-playback-state user-modify-playback-state "
    "user-read-currently-playing "
    "playlist-read-private playlist-read-collaborative"
)
# Playlist usada quando você pede música sem dizer qual ("toca uma música").
SPOTIFY_PLAYLIST_PADRAO = "Viagem"

# "Vibes": apelidos de estilo -> buscas usadas para montar a sessão.
# Ex.: "coloca uma bandinha" junta faixas de todas as buscas abaixo,
# embaralha, toca uma e enfileira o resto. Adicione seus próprios estilos.
SPOTIFY_VIBES = {
    "bandinha": [
        "vaneira", "vanerão", "bandinha do sul", "baile gaúcho",
        "Os Monarcas", "Porca Véia", "Bandinha do Garrafão", "Corpo e Alma",
    ],
    "gauchesca": [
        "vaneira", "chamamé", "Grupo Rodeio", "Baitaca", "Gaúcho da Fronteira",
    ],
    "sertanejo": [
        "sertanejo raiz", "sertanejo universitário", "modão sertanejo",
    ],
    "pagode": ["pagode anos 90", "samba pagode", "Grupo Revelação"],
    "rock": ["classic rock", "rock nacional", "rock anos 80"],
}
SPOTIFY_VIBE_FAIXAS = 8          # quantas faixas enfileirar na sessão da vibe
# "Ducking": pausa a música enquanto o JARVIS fala e retoma quando ele termina.
DUCK_MUSICA = True

# --- Integração WhatsApp via Evolution API (Docker local) ---
WHATSAPP_ENABLED = True
EVOLUTION_API_URL = "http://localhost:8080"   # servidor Evolution (docker-compose)
EVOLUTION_INSTANCE = "jarvis"                 # nome da instância (criada no painel)
# Se a Evolution API não responder, abre o Docker Desktop sozinho (via .bat)
# e espera os containers subirem antes de enviar a mensagem.
WHATSAPP_AUTO_ABRIR_DOCKER = True
WHATSAPP_ESPERA_DOCKER = 150                  # segundos (o Docker demora a subir)
# A chave vem do .env (AUTHENTICATION_API_KEY) — a MESMA do servidor Evolution.

# Contatos salvos (apelido -> número). Têm PRIORIDADE sobre a busca nos
# contatos do WhatsApp. Pode escrever o número com ou sem o 55 (o código
# completa o DDI sozinho). Combina por palavra inteira, ignorando acentos.
# Os números abaixo são EXEMPLOS. Os reais ficam em config/segredos_local.py
# (git-ignorado) e sobrepõem estes no fim deste arquivo.
WHATSAPP_CONTACTS = {
    "mãe": "5511999990001",
    "pai": "5511999990002",
    # A vó tem várias grafias porque a fala cola o "a" de "para": "minha vó"
    # sai como "avó". Cadastro as variantes todas apontando para o mesmo número.
    "vó": "5511999990003",
    "avó": "5511999990003",
    "vovó": "5511999990003",
}
# Semelhança mínima (0..1) para casar um apelido "parecido" com o que foi
# ouvido (ex.: "avó"~"vó"). Menor = mais tolerante (e mais chance de errar).
WHATSAPP_CONTATO_FUZZY = 0.8

# Contatos AMBÍGUOS: um mesmo apelido falado que pode ser mais de uma pessoa.
# Ao ouvir um dos "gatilhos", o JARVIS PERGUNTA qual das "opcoes" você quis
# ("Vô Aldemar ou Vô Gilmar, senhor?") e só depois pede a confirmação de envio.
# Os gatilhos são comparados COM acento — é o que separa "vô" (avô) de "vó".
# >>> PREENCHA os números dos dois vôs (com DDD; o 55 é completado sozinho). <<<
WHATSAPP_CONTATOS_AMBIGUOS = [
    {
        "gatilhos": ["vô", "avô", "vovô"],
        "opcoes": [
            ("Vô Fulano", "5511999990004"),   # EXEMPLO — veja segredos_local.py
            ("Vô Beltrano", "5511999990005"),  # EXEMPLO
        ],
    },
]

# --- Integração Google (Gmail + Agenda) via OAuth ---
GOOGLE_ENABLED = True
# Arquivos relativos à raiz do projeto:
GOOGLE_CREDENTIALS_FILE = "credentials.json"  # baixado do Google Cloud (você cria)
GOOGLE_TOKEN_FILE = "token.json"              # gerado na 1ª autorização (não versionar)
# Permissões pedidas (mínimo necessário). Se mudar esta lista, apague o token.json
# e autorize de novo.
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",  # ler/criar eventos
    "https://www.googleapis.com/auth/gmail.readonly",    # ler/buscar emails
    "https://www.googleapis.com/auth/gmail.send",        # enviar emails
]
CALENDAR_ID = "primary"        # sua agenda principal
GMAIL_MAX_RESULTS = 5          # quantos emails listar por padrão
GMAIL_BODY_CHARS = 600         # quanto do corpo do email ler ao pedir o conteúdo

# --- Voz do JARVIS (TTS) ---
# Cadeia de motores, do melhor para o mais simples. O JARVIS usa o primeiro
# que funcionar e, se ele falhar (sem chave, cota estourada, sem internet),
# cai para o próximo automaticamente — nunca fica mudo.
#   "elevenlabs" -> a mais realista (precisa de chave; cota mensal no grátis)
#   "edge"       -> Microsoft Edge TTS: voz masculina PT natural, GRÁTIS e sem
#                   cadastro. Ótima reserva quando a cota do ElevenLabs acaba.
#   "pyttsx3"    -> offline total, robótico (só há voz feminina em PT aqui)
TTS_ENGINE = "elevenlabs"
TTS_FALLBACKS = ["edge", "pyttsx3"]

# -- Edge TTS (Microsoft, grátis, sem chave) --
EDGE_VOICE = "pt-BR-AntonioNeural"   # masculina, natural (pt-BR)
EDGE_RATE = "+0%"                     # velocidade (ex.: "-8%" mais lento)
EDGE_PITCH = "-3Hz"                  # tom levemente mais grave (mordomo)

# -- ElevenLabs --
# Voz padrão: "Daniel" (britânico, grave, tom de locutor) — cara do JARVIS.
# Troque por outra do seu painel; o código busca pelo NOME e usa o ID como reserva.
ELEVENLABS_VOICE = "Daniel"
ELEVENLABS_VOICE_ID = "onwK4e9ZLuTAKqWW03F9"   # reserva, caso o nome não seja achado
ELEVENLABS_MODEL = "eleven_multilingual_v2"    # multilíngue: fala português
ELEVENLABS_OUTPUT = "mp3_44100_128"            # disponível em todos os planos
# Estabilidade x expressividade (0..1). Mordomo: estável e contido.
ELEVENLABS_STABILITY = 0.55
ELEVENLABS_SIMILARITY = 0.80

# -- pyttsx3 (reserva offline) --
TTS_RATE = 165                 # Palavras por minuto (voz de mordomo: mais pausada)
TTS_VOLUME = 1.0
# Prefira uma voz masculina/grave. O núcleo tenta achar por estes termos:
TTS_PREFERRED_VOICE_HINTS = ["daniel", "george", "male", "masculin", "brazil", "portug"]

# --- Saudação inicial ---
# Quando a wake word termina de armar (leva ~30-40s no boot, disco frio), o
# JARVIS FALA esta frase — assim você sabe exatamente quando pode falar com ele.
SAUDACAO_INICIAL = True
SAUDACAO_TEXTO = "Sistemas online, senhor. Às suas ordens."

# --- Sistema (desligar o computador) ---
SHUTDOWN_ENABLED = True
SHUTDOWN_DELAY = 8             # segundos antes de desligar (dá tempo de falar)

# --- Controle do PC (abrir/fechar apps, pastas, volume, travar tela) ---
CONTROLE_PC = True

# --- Controle da janela do HUD por voz ("vem pra frente" / "pra trás") ---
JANELA_CONTROLE = True

# --- Interface ---
CLOCK_24H = True               # True = 23:59 | False = 11:59 PM
DATE_LOCALE = "pt_BR"          # Idioma da data no HUD

# --- Sobreposição de dados PESSOAIS (git-ignorado) ---
# config/segredos_local.py fica só na sua máquina e substitui os placeholders
# acima (contatos, etc.) pelos valores reais. Se não existir, seguem os
# exemplos — assim o repositório público nunca leva número/segredo de verdade.
try:
    from config import segredos_local as _seg
    for _nome in dir(_seg):
        if _nome.isupper():           # só constantes de configuração
            globals()[_nome] = getattr(_seg, _nome)
except ImportError:
    pass
