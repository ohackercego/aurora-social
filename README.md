# Aurora Social

Cliente desktop para Windows que reúne contas de **WhatsApp**, **Telegram**,
**Discord** e **Signal** numa única janela, pensado desde o início para ser
usado com **leitores de tela**.

> **Estado:** em desenvolvimento ativo (versões no formato `ano.mês.dia.dígito`;
> o que mudou em cada versão está em [`CHANGELOG.md`](CHANGELOG.md), técnico, e
> em Ajuda, Novidades, para quem usa). O executável já se instala, vira cópia
> portátil e se atualiza pelo próprio programa; falta a assinatura do
> executável (veja [`docs/decisoes.md`](docs/decisoes.md)).

## Aviso

O Aurora Social é um software **experimental**, em desenvolvimento. Pode ter
erros, inclusive em mensagens e conversas. Use por sua conta e risco. Não é
um produto oficial do WhatsApp, do Telegram, do Discord nem do Signal, e a
licença (GPL 3) não dá garantia.

Os canais oficiais são a [página do projeto](https://ohackercego.github.io/aurora-social/) (ou o
endereço equivalente <https://ohackercego.github.io/aurora-social>),
as [Releases](https://github.com/ohackercego/aurora-social/releases) deste
repositório e as atualizações feitas pelo próprio programa. Cópias obtidas
fora deles não são de responsabilidade de Juan Mathews Rebello Santos. A GPL
permite modificar e redistribuir, mas quem faz isso responde pela própria
versão, que deve dizer que foi modificada.

## Objetivos

- Trocar **mensagens, fotos, vídeos, áudios e documentos** com os quatro
  serviços na mesma interface, para que, se uma conta cair, o usuário
  continue no mesmo aplicativo.
- **Instalar e atualizar rápido**: sem navegador embutido, sem Node.js e sem
  `npm install` no computador do usuário.
- **Acessibilidade em primeiro lugar**: controles nativos do Windows, que os
  leitores de tela já sabem ler, atalhos de teclado e nenhum fluxo que
  dependa de ler o terminal.

## O que o Aurora Social faz

### Conversas e mensagens (todos os serviços)

- **Conversas** numa lista só, com filtros por serviço, conta e tipo, busca,
  arquivar, fixar, silenciar, trancar (com código secreto), modo de seleção
  para ações em massa e detalhes da conversa, do grupo, do canal ou do
  servidor.
- **Mensagens**: texto, fotos, vídeos, áudios, notas de voz, figurinhas,
  documentos, contatos, links e botões; responder, editar, encaminhar,
  favoritar, apagar, reagir com emoji, buscar emoji pelo nome, colar mídia
  com **Ctrl+V**, copiar por tipo de conteúdo e enviar arquivos grandes.
- **Status da pessoa** no título da janela (online, visto por último,
  digitando) e **mensagens temporárias** por conversa.
- **Status do WhatsApp e histórias do Telegram**: ver, tocar, marcar como
  visto, responder em particular, curtir e postar o seu.
- **Prévia de links** com o título e a descrição que quem enviou mandou
  junto (buscar a página no computador é opcional e vem desligado).
- **Progresso** de envios e downloads.

### Discord (conta de usuário)

- **Árvore** servidores → canais (texto e voz), com **DMs** num ramo próprio.
  Canais ocultos e canais sincronizados com categoria que a conta não enxerga
  ficam fora da árvore.
- Cada **servidor** e cada **canal** mostram **não lidas** e **menções** no
  próprio rótulo da árvore (ex.: `Nome (3 não lidas, 2 menções em 2 canais)`),
  atualizados **em tempo real**.
- **Aplicações** (botão direito ou tecla de menu) no servidor, no canal, no
  membro e na DM:
  - **Servidor**: marcar tudo como lido, silenciar/reativar, nível de
    notificação (todas, só menções, nenhuma), apelido, convite com opções
    (prazo, usos, entrada temporária), criar canal (**nome, tipo texto/voz/
    anúncios/palco/fórum, tópico, categoria, NSFW, privado**), criar cargo
    (**nome, cor, aparecer separado, mencionável, 13 permissões**), editar
    o servidor (**nome, descrição, nível de verificação, filtro de conteúdo
    explícito**), convites ativos, lista de banidos, auditoria (os 100 mais
    recentes em lista navegável), estatísticas e sair do servidor.
  - **Canal**: ler, silenciar, fixadas, convite com opções, editar, apagar.
  - **Membros** numa janela própria e interativa (setas navegam, Enter abre
    a conversa direta, aplicações abre as ações), com guias **Todos /
    Somente online / Somente offline** e **Fechar**: conversa direta, ver o
    perfil, **mencionar** (leva ao canal principal do servidor com a menção
    `@` pronta na caixa), silenciar 10 minutos/1 hora/remover (timeout),
    expulsar, banir e desconectar da sala de voz — cada ação só aparece com
    a permissão que a conta tem.
  - **Mensagens**: responder, reagir, editar, apagar, fixar/desafixar,
    favoritar, encaminhar, copiar, transcrição/descrição por IA.
- **Chamadas de voz** de canal: entra de verdade, janela de chamada com a
  **lista de quem está na sala**, contagem de pessoas, **Alt+S** (silenciar
  o microfone), **Alt+T** (tempo de chamada), **Alt+E** (ensurdecer),
  **Alt+G** (gravar), **setas esquerda/direita** ajustam o volume de cada
  membro, e aplicações sobre o membro na chamada: silenciar na sala,
  desconectar e mover para outra sala de voz.
- **Silenciar e nível de notificação** aplicados na conta do Discord e no
  estado local na hora. Em Configurações → Discord: **"Silenciar todos os
  servidores por padrão"** e os **volumes** do microfone e das chamadas (em
  porcentagem).
- **Threads** seguem o silêncio do servidor; canais ocultos não aparecem na
  árvore; o estado de silenciados e níveis vem do gateway (configurações do
  usuário no Discord).

### Signal

- Conversas e mensagens do Signal entram na mesma lista e nas mesmas ações
  (enviar, receber, mídia, silenciar, arquivar).

### Chamadas

- Telegram e WhatsApp fazem e atendem chamadas de voz; no WhatsApp, chamadas
  de vídeo são avisadas, registradas na conversa e o atendimento fica para
  outro dispositivo. Ao entrar numa sala de voz do Discord, a janela de
  chamada mostra quem está na sala, o tempo de chamada, os botões de
  microfone/ensurdecer e as ações por membro.

### Inteligência artificial (opcional, com a sua chave)

- **Transcreve** voz e áudio, **descreve** fotos, figurinhas e vídeos (por
  quadros) e converte **PDF em texto acessível**; pode agir sozinha nas
  conversas que você escolher. Provedores: Google Gemini, OpenAI, Claude,
  Groq, Mistral, OpenRouter e um personalizado para qualquer serviço
  compatível com a API da OpenAI (como o Ollama). As chaves ficam cifradas
  neste computador.
- As ações de IA (transcrever/descrever/copiar a transcrição) estão no menu
  da mensagem em qualquer serviço.

### Acessibilidade

- Tudo com controles nativos, lidos pelo leitor de tela; navegação por
  setas, Enter e Escape na árvore, nas listas e nos diálogos.
- Avisos falados (mensagens novas, resultados da IA e semelhantes) usam a
  fala direta do NVDA; com outros leitores, boa parte aparece na barra de
  situação.
- Atalhos, falas e sons configuráveis, pacotes de sons (Padrão, Aurora
  Social e personalizados) e uma janela de configurações com busca.

### Backup

- **Backup e restauração** de configurações, contas, conversas e mídias (as
  partes que você escolher), com senha opcional.

Fora do escopo por enquanto: vídeo nas chamadas.

## O que já foi comprovado (Windows 11, Python 3.13)

| Área | Resultado |
|---|---|
| WhatsApp (neonize) | Pareamento por código, sessão salva, texto, foto, vídeo, nota de voz e documento, nos dois sentidos, sem FFmpeg |
| Telegram (Telethon) | Login com senha de duas etapas, mesmas mídias, e transferências de ~10 MB/s com `cryptg` e partes paralelas |
| Discord (discord.py-self) | Login por token importado do navegador, árvore de servidores e canais, DMs, envio/recebimento, mídia, permissões por canal/categoria, chamadas de voz (entrar, sair, silenciar, ensurdecer, mover membros) |
| Interface (wxPython) | Protótipo lido pelo NVDA, com fala direta, marcador de não lidas, Esc, menus e atalhos |
| Empacotamento (PyInstaller) | Executável de 95 MB com todos os componentes funcionando |
| Gravação de voz (sounddevice + soundfile) | Microfone gravado em Ogg/Opus; nota de voz de ~62 kbit/s sem perda perceptível, recebida como mensagem de voz no Telegram |

Números e detalhes: [`docs/resultados-experimentos.md`](docs/resultados-experimentos.md).
Escolhas técnicas, riscos e pendências: [`docs/decisoes.md`](docs/decisoes.md).

## Dependências principais

wxPython (interface), neonize (WhatsApp), Telethon e py-tgcalls (Telegram),
discord.py-self (Discord), cryptography e pyzipper (chaves e backup com
senha), sounddevice, soundfile e soundcard (áudio), numpy e OpenCV (quadros
de vídeo para a IA), segno (QR Code) e o pacote `emoji` (nomes de emojis em
português). A lista exata está em `requirements.txt`, e as licenças em
[`docs/licencas-de-terceiros.md`](docs/licencas-de-terceiros.md).

## Baixar e instalar

1. Baixe o `Aurora Social.exe` nas
   [Releases](https://github.com/ohackercego/aurora-social/releases).
2. Abra o programa: a tela de boas-vindas tem os botões **Instalar**,
   **Criar cópia portátil**, **Guia de uso** e **Fechar**.
3. Em **Ajuda, Verificar atualizações**, o programa diz se há versão nova e
   se atualiza sozinho (cada Release traz também o `Aurora Social.zip`).

Os dados ficam em `%APPDATA%\Aurora Social` (na cópia portátil, na pasta
`dados` ao lado do programa). Os logs (menu Arquivo, Abrir a pasta de logs)
não contêm texto de mensagens, telefones, códigos nem senhas.

## Como rodar a partir do código (Windows)

1. Tenha o **Python 3.12 ou 3.13** instalado (o `venv` deste projeto usa
   3.12).
2. Dê duplo clique em **`iniciar-aurora_social.bat`**: na primeira vez ele
   cria o ambiente na pasta `venv` e instala os componentes (cerca de um
   minuto); depois abre o Aurora Social sem janela de terminal.
3. Para rodar manualmente:

   ```
   venv\Scripts\python.exe -m aurora_social
   ```

4. Adicionar contas:
   - **Telegram**: menu Arquivo, Adicionar conta do Telegram (número,
     código, senha de duas etapas, se houver). Se existir o arquivo
     `C:\Aurora Social\configuracao-telegram.txt` dos experimentos ele é
     aproveitado; senão o programa pede o *api id* e o *api hash* uma vez.
   - **WhatsApp**: menu Arquivo, Adicionar conta do WhatsApp; escolha até
     onde trazer as mensagens antigas e pareie com o número ou pelo QR Code.
   - **Discord**: menu Arquivo, adicionar conta do Discord e use **Importar
     do navegador** (lê, somente leitura, o token do localStorage dos
     navegadores instalados: Chrome, Edge, Brave, Vivaldi, Opera, Firefox).
     O login por QR não funciona porque o Discord exige hCaptcha.
   - **Signal**: adicione pela conta/telefone conforme o provedor.

### Testes automáticos

```
venv\Scripts\python.exe -m pytest testes
```

Cobrem provedores, janela (com um wx falso), configurações e chamadas.

### Compilar / empacotar

- `venv\Scripts\python.exe ferramentas\empacotar.py` gera o executável
  (PyInstaller; configuração em `build-pyinstaller/`).
- `venv\Scripts\python.exe ferramentas\publicar.py` cria a Release.
- `ferramentas/reempacotar.py` refaz o pacote e `ferramentas/gerar_sons.py`
  gera o pacote de sons "Aurora Social".

## Estrutura do repositório

```
aurora_social/              o aplicativo (pacote Python: python -m aurora_social)
  config.py            pasta de dados, opções e log
  nucleo/              modelos comuns, eventos, contas, chamadas, backup, sons
  nucleo/ia/           provedores de IA, chaves cifradas e vídeo por quadros
  provedores/          o contrato comum (base.py), WhatsApp, Telegram,
                       Discord (discord.py), Signal (signal.py)
  armazenamento/       banco local SQLite
  midia/               leitura própria de MP4 e Ogg/Opus, download, gravação
  interface/           janela principal, árvore do Discord, configurações,
                       detalhes, diálogos e janela de chamada
  acessibilidade/      fala direta (NVDA) e sons dos eventos
  ajuda/               guia de uso (texto, por assuntos) e novidades (HTML)
  sons/                pacote de sons "Aurora Social"
testes/                testes automáticos (python -m pytest testes)
ferramentas/           apoio ao .bat, empacotar, publicar e gerar os sons
build-pyinstaller/     configuração do PyInstaller
docs/                  resultados medidos, decisões, segurança e licenças
experimentos/          scripts de viabilidade (cada .bat roda um teste completo)
iniciar-aurora_social.bat   instala e abre o Aurora Social
```

Veja [`experimentos/README.md`](experimentos/README.md) para a lista de testes e
como rodá-los.

## Segurança

Sessões, tokens, `api_hash`, códigos e senhas **dão acesso às contas** e nunca
devem ser enviados ao repositório. O `.gitignore` já exclui esses arquivos;
leia [`docs/seguranca.md`](docs/seguranca.md).

## Licença

O Aurora Social é software livre, distribuído sob a **GNU General Public
License, versão 3 ou posterior** (GPL-3.0-or-later). O texto completo está em
[`LICENSE`](LICENSE). As bibliotecas de terceiros e as licenças delas estão em
[`docs/licencas-de-terceiros.md`](docs/licencas-de-terceiros.md).

Copyright (C) 2026 Juan Mathews Rebello Santos.
