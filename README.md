# JARVIS

Assistente pessoal em Python inspirado no J.A.R.V.I.S. do Homem de Ferro:
um **HUD holográfico** (relógio + anel giratório estilo sci-fi) rodando em
paralelo a um **assistente conversacional** com personalidade de mordomo
britânico, movido pela API da OpenAI.

## Estrutura

```
Jarvis-Claude/
├── main.py                 # Ponto de entrada (sobe o HUD + assistente)
├── config/
│   ├── settings.py         # Ajustes do usuário (nome, modo, voz, wake word)
│   └── persona.py          # Personalidade -> system prompt (isolada)
├── core/
│   ├── brain.py            # OpenAI + histórico da conversa
│   ├── stt.py              # Voz -> texto (SpeechRecognition/Google)
│   ├── tts.py              # Texto -> voz (pyttsx3 offline)
│   ├── local_commands.py   # Comandos locais (horas, data, abrir site)
│   └── assistant.py        # Orquestrador (agnóstico de UI)
├── ui/
│   ├── hud.html/.css/.js   # O HUD (anéis, relógio, estados)
│   └── window.py           # Janela PySide6 + QWebChannel + thread
├── requirements.txt
└── .env.example
```

## Como rodar

Use Python **3.11+**. No Windows, com o launcher `py`:

**1. Ambiente virtual (recomendado)**
```bash
py -3.11 -m venv .venv
.venv\Scripts\activate
```

**2. Dependências**
```bash
pip install -r requirements.txt
```
> A voz por microfone (STT) exige o **PyAudio**, comentado no `requirements.txt`.
> Sem ele, o JARVIS cai automaticamente para o **modo texto** — o HUD funciona
> igual. Para habilitar depois: `pip install pipwin && pipwin install pyaudio`.

**3. Chave da OpenAI**
```bash
copy .env.example .env
```
Edite `.env` e cole sua `OPENAI_API_KEY`. Nunca comite esse arquivo.

**4. Executar**
```bash
python main.py
```
O HUD abre em janela. O assistente conversa pelo **terminal** (modo texto) ou
pelo **microfone** (modo voz). O anel muda conforme o estado:
ouvindo · processando · respondendo.

Atalhos: **F11** alterna tela cheia · **Esc** sai.

## Conversa por voz + wake word "Jarvis"

No modo voz (`DEFAULT_MODE = "voice"`), o fluxo é:

1. Ele fica **ouvindo em segundo plano** (offline, via Vosk) esperando a palavra
   **"Jarvis"** — sem gastar internet/API nem você clicar em nada.
2. Ao ouvir "Jarvis": toca um **bipe** e o anel do HUD vai para **OUVINDO**.
3. Ele **grava seu comando** com detecção de fala/silêncio: começa quando você
   fala, para sozinho após ~1,3s de silêncio (teto de segurança de 30s).
4. Transcreve (Google), responde (GPT), **fala** a resposta e volta a esperar
   "Jarvis".

O motor da wake word é escolhido em `config/settings.py` → `WAKE_ENGINE`
(`"porcupine"` recomendado, `"vosk"` como alternativa sem cadastro).

### Opção A — Porcupine (recomendado, detecção limpa)

Tem a palavra **"jarvis" nativa** e é feito só para isso. Precisa de uma
AccessKey **gratuita**:

1. Acesse https://console.picovoice.ai/ e crie uma conta grátis.
2. Copie o **AccessKey** do painel.
3. Cole no `.env`:
   ```
   PICOVOICE_ACCESS_KEY=sua-access-key-aqui
   ```

Pronto — `WAKE_ENGINE = "porcupine"` já é o padrão. Ajuste a sensibilidade em
`PORCUPINE_SENSITIVITY` (0..1) se quiser.

### Opção B — Vosk (offline, sem cadastro)

Fallback automático caso não haja AccessKey. Baixe o modelo PT em `models/`:
- https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip
- Extraia de modo que exista `models/vosk-model-small-pt-0.3/`.

"Jarvis" não existe no vocabulário do modelo PT, então a detecção é aproximada.
Rode a calibração e cole a sugestão em `config/settings.py` → `WAKE_WORD_ALIASES`:

```bash
.venv\Scripts\python.exe tools\calibrar_wake.py
```

## Memória via Obsidian

O JARVIS lê e escreve direto na sua **vault do Obsidian** (uma vault é só uma
pasta de arquivos `.md`), sem API nenhuma. Isso dá memória persistente entre
sessões e o transforma numa interface de voz para o seu "segundo cérebro".

Configure a vault em `config/settings.py` → `OBSIDIAN_VAULT_PATH` (ou deixe `""`
para autodetectar a vault aberta).

**Três capacidades:**

1. **Salvar** — *"Jarvis, anote que a reunião é terça às 15h"* /
   *"lembre-se de comprar café"*. Grava em `Jarvis/Memórias/AAAA-MM-DD.md`
   com hora e `#tags`. Não gasta API e nunca toca nas suas outras notas.
2. **Buscar** — *"o que eu anotei sobre wifi?"* / *"procure física"*. Varre a
   vault **inteira** (suas notas + as memórias dele) e responde.
3. **Contexto automático** — antes de cada resposta do GPT, ele busca notas
   relevantes na vault e as injeta como memória, então "lembra" do que você já
   anotou, mesmo em outra sessão.

Ajustes em `config/settings.py`: `MEMORY_ENABLED`, `MEMORY_CONTEXT_COUNT`
(quantas notas injetar), `OBSIDIAN_JARVIS_FOLDER` (subpasta dele na vault).

## Integração Google (Gmail + Agenda)

O JARVIS acessa sua Agenda e Gmail pela **API oficial do Google via OAuth**:
você autoriza uma vez pelo navegador e um `token.json` local é reutilizado.
**Sua senha nunca é vista pelo código.**

### Configuração única (Google Cloud)

1. Acesse https://console.cloud.google.com/ e crie um **projeto** (grátis).
2. Em **APIs e Serviços → Biblioteca**, ative: **Gmail API** e **Google Calendar API**.
3. Em **APIs e Serviços → Tela de permissão OAuth**:
   - Tipo **Externo**; preencha o básico.
   - Em **Usuários de teste**, adicione o seu próprio e-mail.
4. Em **Credenciais → Criar credenciais → ID do cliente OAuth**:
   - Tipo de aplicativo: **App para computador (Desktop)**.
   - Baixe o JSON e salve como **`credentials.json`** na raiz do projeto.

### Autorizar

```bash
.venv\Scripts\python.exe tools\conectar_google.py
```

Abre o navegador para você autorizar. Ao final, cria o `token.json` e já testa
Agenda + Gmail. (Ambos os arquivos ficam no `.gitignore`.)

### Comandos (voz ou texto)

- *"o que eu tenho hoje?"* / *"minha agenda de amanhã"* / *"o que tenho essa semana"*
- *"tenho algum email novo?"* / *"ver minha caixa de entrada"*
- *"procure emails do João"* / *"emails sobre nota fiscal"*

Enviar email e criar evento já existem no código (`core/integrations/`), e serão
disparados **sempre com confirmação** antes de executar.

## Integração Spotify

Controle de música pela API oficial do Spotify (OAuth).

### Configuração única

1. Acesse https://developer.spotify.com/dashboard e crie um **app** (grátis).
2. Em **Redirect URIs**, adicione **exatamente**:
   ```
   http://127.0.0.1:8888/callback
   ```
   ⚠️ O Spotify **não aceita** `localhost` — tem que ser o IP `127.0.0.1`.
3. Copie o **Client ID** e o **Client Secret** para o `.env`:
   ```
   SPOTIFY_CLIENT_ID=...
   SPOTIFY_CLIENT_SECRET=...
   ```
4. Autorize (abre o navegador uma vez):
   ```bash
   .venv\Scripts\python.exe tools\conectar_spotify.py
   ```

### Comandos

- *"toca Bohemian Rhapsody"* / *"coloca uma música do Pink Floyd"*
- *"que música está tocando?"*
- *"pausa a música"* / *"continua a música"*
- *"pula essa música"* / *"música anterior"*
- *"coloca o volume da música em 40"*

### Limites da API do Spotify (não do nosso código)

- **Controlar a reprodução exige Spotify Premium.** Em conta gratuita só a
  leitura funciona (ver o que está tocando).
- Precisa de um **dispositivo ativo**: o Spotify tem que estar aberto no PC,
  celular ou web player para receber os comandos.

## Ajustes rápidos

| O quê | Onde |
|------|------|
| Como ele te chama ("senhor", seu nome) | `config/settings.py` → `USER_TITLE` |
| Modo padrão (`text` / `voice`) | `config/settings.py` → `DEFAULT_MODE` |
| Ligar/desligar wake word | `config/settings.py` → `WAKE_WORD_ENABLED` |
| Aliases da wake word (calibração) | `config/settings.py` → `WAKE_WORD_ALIASES` |
| Silêncio que encerra a fala / teto | `config/settings.py` → `SILENCE_PAUSE` / `COMMAND_MAX_SECONDS` |
| Falar as respostas em voz | `config/settings.py` → `SPEAK_RESPONSES` |
| Personalidade / tom | `config/persona.py` |
| Modelo da OpenAI | `.env` → `OPENAI_MODEL` |

## Roadmap (arquitetura já preparada)

- **STT com Whisper** (melhor em PT): ver bloco comentado em `core/stt.py`.
- **TTS da OpenAI** (voz muito superior): ver bloco comentado em `core/tts.py`.
- **Respostas no próprio HUD**: gancho `_on_reply` em `ui/window.py`.
