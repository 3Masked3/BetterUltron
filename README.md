# BetterUltron

Assistente desktop para Windows com chat, ditado, pesquisa com revisão de fontes e uma
área de código para editar projetos com revisão das diferenças.

## Começar

No PowerShell, na pasta clonada, com Python 3.12 instalado:

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m playwright install chromium
    .\.venv\Scripts\pythonw.exe Ultron.pyw

Abra **APIs** e informe sua chave e o ID do modelo. Prefixos conhecidos preenchem o provedor.
APIs com autenticação Bearer e endpoint de chat compatível com OpenAI aceitam uma URL base HTTPS.
As chaves ficam protegidas no Windows pelo DPAPI, vinculado ao usuário atual.

Para o Nemotron Bolt local, instale o Ollama e rode **ollama pull nemotron-3.5-bolt:e2b**.
O Whisper pode baixar o modelo na primeira utilização. A transcrição roda no PC.
A leitura Edge TTS envia o texto à Microsoft. Buscas enviam termos aos mecanismos de busca.
Modelos em nuvem recebem as mensagens e o contexto fornecido.

- **Código** abre pastas, cria projetos, mostra arquivos alterados e oferece revisão.
- **Precisão** revisa respostas pesquisadas com trechos de evidência.
- **Voz** oferece ditado em português, inglês e espanhol, leitura e efeitos.
- **Exibir → Idioma** muda os principais controles. Alguns textos ainda estão em português.

Interface independente desenvolvida a partir do trabalho iniciado com
[OpenUltron](https://github.com/codeWithNitish01/OpenUltron). Veja LICENSE e NOTICE.
