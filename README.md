# Sexta-Feira

Assistente pessoal de voz para Linux (Wayland/X11), com IA local por padrão (Ollama) e opção de API (OpenRouter).

## O que ela faz

- **Ativação por voz**: só responde quando você chama "Sexta-Feira" (configurável); depois disso fica em conversa aberta e adormece após ~20s sem interação. Com a sessão fechada, um modelo Whisper `tiny` filtra o nome e o modelo principal transcreve o comando; com a sessão já aberta, a transcrição é feita uma única vez
- **Interrupção**: diga "Sexta-Feira" **enquanto ela fala/pensa** e ela para na hora para te ouvir (barge-in); `Ctrl+X` também interrompe; `Ctrl+E` fecha o orb
- **Voz**: transcrição local (faster-whisper), fala (edge-tts) em streaming (frase por frase), detecção de fala por VAD (energia ou Silero opcional)
- **Aquecimento**: o modelo do Ollama é pré-carregado no boot com o mesmo prompt fixo usado nas respostas (aquece também o cache de prompt)
- **Comandos instantâneos** (sem LLM): horas/data, clima (wttr.in), abrir navegador/sites/pastas/apps, pesquisar na web, organizar área de trabalho, volume, música (playerctl), timers, captura de tela, bloquear tela, notícias (RSS)
- **Memória**: histórico da conversa durante a sessão; anota fatos que você disser ("lembre que...", "meu nome é...")
- **Interface**: orb flutuante que reage ao volume da sua voz, muda de cor por estado (azul=escutando, laranja=pensando, verde=falando) e fica apagada fora da sessão

## Requisitos

- Linux (testado no niri/Wayland; funciona em outros com ajustes)
- Python 3.10+
- Ollama com um modelo (`ollama pull qwen2.5:3b`)
- `mpv` ou `ffplay` para reproduzir a voz
- Opcional: `playerctl` (controle de música), `notify-send` (timers), `grim`/`scrot`/`flameshot` (captura)

## Instalação

```bash
git clone https://github.com/Rafael-Behling/Assistente-pessoal.git
cd Assistente-pessoal
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config.example.json config.json
ollama pull qwen2.5:3b
```

### Atalho global (Ctrl+E fecha o orb)

```bash
sudo cp 66-sexta-feira-input.rules /etc/udev/rules.d/
sudo usermod -aG input $USER   # depois faça logout/login
sudo udevadm control --reload && sudo udevadm trigger
```

## Uso

```bash
python main.py
```

Na primeira vez abre o menu para escolher a voz; depois o orb aparece no canto da tela. Fale "Sexta-Feira..." seguido do comando.

Exemplos: "que horas são", "como está o tempo", "abre o youtube", "pesquisar receita de bolo", "me avisa em 10 minutos", "próxima música", "lembre que eu gosto de pizza", "o que você sabe sobre mim".

### Iniciar junto com o sistema

```bash
cp assets/sexta-feira.desktop ~/.config/autostart/
```
(Ajuste os caminhos dentro do arquivo para o seu diretório.)

## Configuração

Edite `config.json` (ou pelo menu gráfico ao abrir sem voz) — veja `config.example.json`:

| Chave | Descrição |
|---|---|
| `voice` | Voz do edge-tts (ex: `pt-BR-FranciscaNeural`) |
| `activation.mode` | `wake_word` (só responde ao nome) ou `always_on` |
| `activation.wake_words` | Variações aceitas do nome |
| `activation.session_timeout_s` | Segundos de silêncio até adormecer |
| `vad.engine` | `energy` (padrão) ou `silero` (requer `pip install silero-vad`) |
| `vad.end_silence_ms` | Silêncio que encerra a fala (menor = resposta mais rápida) |
| `stt.model` | Modelo Whisper (`tiny`, `base`, `small`...). `base` é ~3x mais rápido que `small` |
| `activation.barge_in` | Interromper com a voz enquanto ela fala (precisa `stt.wake_model`) |
| `llm.mode` | `local` (Ollama) ou `api` (OpenRouter, precisa `api_key`) |
| `llm.local.keep_alive` | Tempo que o modelo fica carregado (`-1` = nunca descarrega) |
| `llm.local.options` | Opções do Ollama (`num_predict`, `num_ctx`, `num_thread`, `temperature`...) |
| `llm.history_messages` | Máximo de mensagens de histórico enviadas ao modelo (padrão 6) |
| `web_search.timeout_s` | Tempo máximo da busca na web (padrão 2s) |
| `weather.location` | Cidade para o clima (vazio = por IP) |

### Dicas de latência

- Deixe `llm.local.keep_alive` em `-1` para evitar recarregar o modelo (~2s) entre perguntas.
- `llm.local.options.num_ctx` baixo (ex.: 2048) reduz o tempo de avaliação do prompt.
- Com a sessão de conversa já aberta, a fala é transcrita uma única vez com o modelo principal; o `tiny` só filtra quando a sessão está fechada.
- O Piper toca o áudio direto na saída de som (sem abrir `mpv` por frase) e a busca na web roda Wikipedia e DuckDuckGo em paralelo.
- Em CPU, usar `stt.model: "base"` acelera bastante a transcrição; `small` traz mais precisão.

## Estrutura

```
main.py            entrada (lock de instância única, escolhe orb/menu)
core/vad.py        captura de microfone + detecção de fala (energia/Silero)
core/stt.py        transcrição (faster-whisper)
core/brain.py      orquestra tudo: wake word, sessão, comandos, LLM, memória
core/commands.py   comandos locais por regex
core/memory.py     histórico e fatos (data/*.jsonl, data/fatos.json)
core/llm/          provedores (Ollama, OpenRouter)
ui/orb.py          orbe visual (PyQt6)
ui/menu.py         seleção de voz
```
