# BetterUltron

The [native Rust edition](rust/README.md) is in Phase 1. Its Windows settings app builds independently of the Python edition described below.

[![DeskDive: Rust engine](https://img.shields.io/badge/DeskDive-Rust%20engine-CE412B?logo=rust)](https://github.com/lymvista/DeskDive)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-4059AD)](LICENSE)
[![NVIDIA NIM: optional](https://img.shields.io/badge/NVIDIA%20NIM-optional-76B900?logo=nvidia)](https://build.nvidia.com/)

A Windows desktop assistant that can listen, talk and look at your screen on request. Ghost Mode puts the chat window away. DeskDive can show its compact native indicator, and short activity notices appear by the cursor. Say **“Ultron, abra o Google em silêncio”** to open Google and see the result in the HUD without a spoken response.

[Quick start](#quick-start) · [Ghost Mode](#ghost-mode) · [Português](#português-brasil)

## Ghost Mode

| Feature | What ships in this preview |
| --- | --- |
| Desktop vision | A persistent MCP connection to the native Rust DeskDive engine in Guide mode handles screenshots when installed. Qt capture handles fallback. Vision must be enabled by the user. |
| Desktop actions | Voice shortcuts can open supported apps and URLs, close apps, move the pointer and click after authorization. Python handles these actions. |
| Voice | Local Whisper recognition and Edge TTS playback. Add **“não diga nada e…”** or **“em silêncio”** to a command, or say **“modo mudo”** to mute the Ghost Mode session. |
| Themes | **Ultron** uses neon red `#FF1744`. **Jarvis** uses cyan `#00E5FF`. The window and click-through cursor notices share the selected profile. DeskDive draws its own indicator. Edit [theme.toml](theme.toml) to adjust colors, bloom and waves. |

Use BetterUltron’s tray menu to stop work or reopen the app. Say “pare a tarefa” to cancel the current job. Chat and Code also have separate workspaces, including project browsing and change review.

The Windows app and the command bridge run in Python. Rust runs in the optional DeskDive subprocess. A Rust agent runtime and DeskDive's `desktop_act` observe–act loop are roadmap work. The voice command to open 2048 opens the game page. Autonomous gameplay is still planned.

## Quick start

Use Windows 10 or 11 with Python 3.12. From PowerShell:

```powershell
git clone https://github.com/3Masked3/BetterUltron.git
cd BetterUltron
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\pythonw.exe Ultron.pyw
```

1. For cloud chat, get an API key from [NVIDIA Build](https://build.nvidia.com/). In **APIs**, select NVIDIA, paste your key, and enter a model ID available to your account. The app saves the key using Windows DPAPI. The alternative is to set `NVIDIA_API_KEY` in the process environment before starting the app. [.env.example](.env.example) lists the variable for reference.
2. For local vision, install [Ollama](https://ollama.com/) and run `ollama pull qwen3.5:2b`. Optional local chat uses `ollama pull nemotron-3.5-bolt:e2b`. Select that model in the app to use it for chat.
3. Optionally download the Windows x64 archive and checksums from [DeskDive v0.4.2](https://github.com/lymvista/DeskDive/releases/tag/v0.4.2). Check the zip with `Get-FileHash .\deskdive-x86_64-pc-windows-msvc.zip -Algorithm SHA256`, compare it with `SHA256SUMS`, and extract it so the app can find `DeskDive/deskdive.exe` beside `Ultron.pyw`. You can start Ghost Mode without DeskDive and use Qt capture.
4. Open **Exibir → Modo Fantasma**, select your microphone and enable screen vision if needed. The first voice session can download the Whisper model. Say **“Ultron, teste o microfone”** or **“Ultron, o que está na tela?”**.

### Where data goes

- Speech recognition runs locally. Edge TTS sends the text it reads to Microsoft.
- Cloud chat sends the prompt and relevant context to the selected provider. Web searches send public search terms to a search engine.
- Ghost Mode vision uses Ollama by default. With optional NVIDIA vision selected, a screen image is sent on a requested screen analysis. The preview uses `qwen/qwen4-35b-a3b` for this path and falls back to Ollama if the provider fails. NVIDIA model availability and limits depend on the account.

## Português (Brasil)

O BetterUltron é um assistente desktop para Windows com chat, ditado, área de código e comandos por voz. No **Modo Fantasma**, o DeskDive exibe seu indicador nativo quando instalado e o progresso aparece perto do cursor. Use a bandeja para interromper ou voltar à janela. O **Ultron** usa vermelho neon. O **Jarvis** usa azul ciano. Algumas telas ainda exibem rótulos em português quando outro idioma é selecionado.

1. Execute os comandos da [instalação rápida](#quick-start) no PowerShell com Python 3.12.
2. Para usar NVIDIA, configure a chave e um modelo disponível em **APIs**. Para visão local, use Ollama com `qwen3.5:2b`. O DeskDive opcional entra na pasta `DeskDive`.
3. Em **Exibir → Modo Fantasma**, escolha o microfone. Diga **“Ultron, abra o Google”** para ouvir a resposta ou **“Ultron, não diga nada e abra o Google”** para ver o resultado na HUD sem TTS.

O DeskDive é o motor em Rust que fornece as capturas de tela nesta prévia. Os comandos de desktop rodam pela ponte Python. O ciclo autônomo de observar, clicar e digitar via DeskDive ainda está no roadmap.

## License and credits

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). BetterUltron builds on [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) and [OpenJarvis](https://github.com/open-jarvis/OpenJarvis). DeskDive is an optional, separately distributed dependency with its own release notices and licenses.
