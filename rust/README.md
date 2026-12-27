# BetterUltron Rust · Fase 1

Base nativa para Windows 10/11 x64. A janela configura tema, idioma e conexões NVIDIA, Ollama e compatíveis com OpenAI. As chaves salvas usam DPAPI do usuário atual. O botão de verificação lê a chave localmente pelo DPAPI. Chamadas a provedores entram na Fase 2.

## Compilar e executar

Use o Rust estável `x86_64-pc-windows-msvc`, Visual Studio Build Tools com **Desktop development with C++** e um Windows SDK. No PowerShell, abra a pasta `rust/`:

```powershell
cargo run --locked
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
cargo build --release --locked
```

O Cargo gera `target/release/betterultron.exe`, ou o caminho definido em `CARGO_TARGET_DIR`. A versão de release usa LTO e otimização de nível 3. Esta fase usa o Windows e seu renderer gráfico, sem instalar Python, Node, WebView2 ou Chromium.

## Usar

1. Escolha o idioma e o tema. A mudança visual aparece na hora. **Salvar configurações** persiste essa escolha.
2. Escolha um provedor e confirme o modelo. O perfil NVIDIA usa o endpoint oficial. O perfil Ollama começa em `http://127.0.0.1:11434` com `nemotron-3.5-bolt:e2b`. Para outro provedor, informe uma URL HTTPS e o ID do modelo.
3. Para adicionar ou trocar uma chave, preencha **Nova chave** e salve. Para removê-la, marque **Remover chave ao salvar**. O botão **Verificar chave local** testa a leitura DPAPI sem pedir a chave de volta nem contactar um servidor.

As configurações ficam em `%LOCALAPPDATA%\BetterUltron\Rust\settings.toml`. O arquivo guarda preferências e o blob cifrado quando uma chave é salva. O bloqueio exclusivo do arquivo de apoio evita duas instâncias gravando no mesmo diretório. A base Rust usa um diretório próprio. A importação das configurações Python será uma etapa explícita da Fase 2.

O [plano de migração](ARCHITECTURE.md) detalha a stack, a estrutura final e o critério de aceite de cada fase.
