# Arquitetura de migração do BetterUltron

## Decisão

Um crate Rust modular e um executável Windows na Fase 1. O crate mantém domínios separados por módulos. Se a matriz de build da voz com CUDA ou a distribuição do DeskDive precisar de independência, esses adaptadores podem virar crates num Cargo Workspace quando houver um segundo consumidor ou uma configuração de distribuição distinta. A interface mantém o loop gráfico na thread principal.

O estado persistente pertence a um worker de I/O. A UI envia pedidos por uma fila limitada e recebe resultados após a gravação. `request_repaint()` desperta a janela quando há uma resposta. Na fase com streaming, o runtime Tokio cuidará de sockets e subprocessos. A captura de áudio e a inferência do Whisper ficarão em threads dedicadas, fora do loop gráfico e dos callbacks de I/O.

## Stack por componente

| Componente Python | Stack Rust | Motivo e consequência |
| --- | --- | --- |
| `Ultron.pyw`, `ultron_restart.py` | `eframe` 0.38.1 + `egui` com `glow`, fontes incluídas e AccessKit. Win32 para bandeja e ciclo de vida na fase de paridade. | Interface imediata com binário nativo. Uma pilha gráfica reduz as dependências em relação a compilar os dois backends. Tauri acrescentaria WebView2 ao produto e Slint exigiria uma camada de componentes declarativa própria. |
| `ultron_providers.py` | `windows-sys` 0.61.2 para DPAPI, alinhado à versão usada pelo `eframe`. `serde`/TOML, `zeroize`, `tempfile`. Depois, `reqwest` 0.13 + Tokio 1. | Windows protege a chave no escopo do usuário. O aplicativo mantém texto puro só durante operações que precisam dele. Um cliente HTTP reutilizado trata OpenAI compatível via SSE e Ollama via NDJSON, com cancelamento e política de redirecionamento por origem. |
| `ultron_audio.py` | `cpal` 0.18 com WASAPI, `whisper-rs` 0.16 CPU primeiro e CUDA opcional, `rodio` 0.23 se necessário para decodificação/reprodução. | CPAL cobre dispositivos Windows. Use fila limitada de PCM e um contexto Whisper reaproveitado. O binário de CPU evita impor CUDA a todo usuário. Vozes neurais podem entrar pelo Azure Speech REST e Windows SAPI atende ao caminho local. Edge Read Aloud e Azure são integrações diferentes. |
| `ultron_studio.py` | `egui::TextEdit`, `similar` 3, `syntect` 5 com `default-fancy` e `rfd` para seletor de pastas. | Diffs e realce ficam em Rust. O realce pode rodar fora da UI por revisão. A escrita em disco só ocorre depois de revisar a proposta e confirmar o conjunto de arquivos. |
| `ultron_agents.py`, `ultron_skills.py` | `serde_json`, `tokio::mpsc`/ `watch`, `tokio-util` para cancelamento e `pulldown-cmark` para Markdown. | Mensagens tipadas separam execução, resultado e áudio. Os eventos de progresso são fatos reportáveis a partir da ferramenta. Raciocínio privado não passa ao HUD ou TTS. |
| `ultron_computer.py` | Win32 para abrir apps e UI Automation para janelas. DeskDive por stdio MCP. `chromiumoxide` 0.9 usando Chromium já instalado em perfil dedicado quando CDP for necessário. | O executável não precisa levar uma instalação Chromium. Capturas só entram no fluxo de visão após ativação. Permissões, confirmação e cancelamento continuam sob controle do usuário. |
| `ultron_accuracy.py` | `reqwest`, `scraper` 0.29 e estruturas tipadas para fontes, trechos e evidência. | Páginas estáticas podem ser analisadas sem browser. A revisão precisa apontar para um trecho realmente recuperado e preservar números e datas. A busca usa um serviço configurável e trata o conteúdo das páginas como dados externos. |
| `ultron_language.py`, `ultron_locale.py` | `Language` tipado na base e `fluent-bundle` 0.16 + `unic-langid` quando o catálogo crescer. | Português, inglês e espanhol podem mudar em runtime. Texto da UI e normalização de termos reconhecidos pela voz são problemas distintos. |

O [Cargo.toml](Cargo.toml) habilita as dependências necessárias para o que já roda. Para a fase de rede, a configuração planejada é `tokio` com `rt-multi-thread, macros, sync, time` e `reqwest` com `default-features = false` e `native-tls, json, stream`. No Windows, `native-tls` usa Schannel. Adicione `process, io-util` quando a ponte MCP chegar. O browser deve usar `chromiumoxide` sem `fetcher`, e Whisper deve começar sem flags de GPU.

Referências das escolhas [eframe](https://docs.rs/crate/eframe/latest/features), [DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata), [Tokio](https://docs.rs/crate/tokio/latest/features), [reqwest](https://docs.rs/crate/reqwest/latest/features), [CPAL com WASAPI](https://docs.rs/cpal/latest/x86_64-pc-windows-msvc/cpal/platform/enum.HostId.html), [whisper-rs](https://docs.rs/crate/whisper-rs/latest/features), [Azure Speech REST](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-text-to-speech), [chromiumoxide](https://docs.rs/crate/chromiumoxide/latest/features), [Fluent](https://docs.rs/crate/fluent-bundle/latest).

## Árvore funcional da Fase 1

```text
rust/
├── .gitignore
├── Cargo.lock
├── Cargo.toml
├── ARCHITECTURE.md
├── README.md
└── src/
    ├── main.rs         # Janela e ponto de entrada
    ├── app.rs          # UI, tema e estado apresentado
    ├── config.rs       # Modelo, validação, bloqueio e escrita
    ├── i18n.rs         # Seleção de PT-BR, EN e ES
    ├── platform.rs     # DPAPI e diálogo de falha de inicialização
    └── worker.rs       # Fila de configuração e verificação local
```

## Módulos previstos para paridade

Os caminhos abaixo mostram onde colocar código quando houver implementação que passe no critério de aceite correspondente.

```text
rust/
├── assets/
│   └── locales/{pt-BR,en,es}.ftl
├── src/
│   ├── app/
│   │   ├── chat.rs
│   │   ├── settings.rs
│   │   ├── code.rs
│   │   └── ghost.rs
│   ├── providers/{openai_compatible,ollama,streams}.rs
│   ├── audio/{capture,transcription,synthesis,playback,effects}.rs
│   ├── studio/{workspace,editor,diff}.rs
│   ├── agents/{router,tools,skills}.rs
│   ├── computer/{windows,deskdive,browser}.rs
│   ├── web/{search,reader,evidence}.rs
│   └── platform/{credentials,lifecycle}.rs
└── tests/
    ├── fixtures/
    ├── provider_streams.rs
    ├── ghost_lifecycle.rs
    └── workspace_edits.rs
```

## Sequência de execução

| Fase | Entrega | Critério de aceite |
| --- | --- | --- |
| **1. Base** | Janela, perfis de conexão, temas, PT/EN/ES, gravação atômica e DPAPI. | Windows abre a janela. Salvar, reabrir, verificar, preservar e remover uma chave de teste funciona. Uma falha de validação preserva o estado anterior. |
| **2. Chat e migração dos dados** | Armazenamento de sessões, importação de perfis Python sob confirmação, streaming SSE e NDJSON, Web Auto/Off e recuperação de erros de provedor. | APIs simuladas validam fragmentos, cancelamento e erros. Smoke test com chave do usuário somente quando ela estiver disponível e o usuário solicitar. |
| **3. Voz** | Seleção WASAPI, ditado editável, Whisper offline, síntese e interrupção. | PT-BR e frases mistas passam em gravações de teste. A fila não cresce indefinidamente e silenciar interrompe o áudio sem travar o desktop. |
| **4. Código, pesquisa e agentes** | Workspace, editor, diffs, skills, pesquisa, evidências e tarefas canceláveis. | Prévia exige confirmação, arquivos continuam dentro do workspace e as afirmações verificadas batem com a fonte. |
| **5. Computador e Fantasma** | Sessão MCP persistente, HUD, comandos nativos e navegador autorizado. | Captura com permissão explícita, execução controlada, resultado visível e parada testada em uma conta de teste. Medir p50 e p95 do comando ao primeiro pedido MCP. |
| **6. Distribuição** | Comparação lado a lado com Python, migração de sessões, artefato Windows e troca do ponto de entrada. | Máquina Windows limpa inicia a versão Rust e a matriz de paridade cobre o fluxo original. Documentar modelos Whisper e executáveis opcionais como dependências externas. |

O aplicativo pode ser entregue como `.exe`. Um navegador Chromium, pesos Whisper, Ollama e o executável DeskDive são recursos opcionais que podem continuar fora do instalador básico. Quando a meta for um pacote completo offline, eles precisam de medidas próprias de tamanho, licença e atualização.
