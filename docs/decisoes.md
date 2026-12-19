# Decisões e propostas

"Adotada" = escolhida pelo responsável do projeto. "Proposta" = recomendada a
partir dos experimentos, ainda a confirmar.

## Arquitetura

| # | Tema | Situação | Escolha | Por quê (evidência) |
|---|---|---|---|---|
| 1 | Linguagem | Adotada | **Python 3.13** | Familiaridade; os experimentos rodaram sem problemas |
| 2 | Interface | Proposta | **wxPython** (controles nativos) | Lido corretamente pelo NVDA no protótipo |
| 3 | WhatsApp | Proposta | **neonize** (ligação Python da whatsmeow) | Sem navegador, Node nem `npm`; transferências de 7 a 18 MB/s |
| 4 | Telegram | Proposta | **Telethon + `cryptg`**, partes de 512 KB, 4 a 8 transferências paralelas | De 0,6 para ~10 MB/s |
| 5 | Mídia sem FFmpeg | Adotada | Montar vídeo e nota de voz no próprio app. **Sem `hachoir`**: duração, largura e altura lidas por código próprio da família MP4 (MP4, MOV, M4V, 3GP). Outros formatos (MKV, AVI, WMV, WEBM...) vão como **documento**. Vídeo HEVC vai como vídeo, com aviso de que pode não tocar em todos os celulares. Conversão por FFmpeg, se vier, será opcional e baixada só por quem ativar | O FFmpeg só serve ao neonize para ler duração e fazer miniatura; os apps de celular convertem para MP4 antes de enviar, e outros formatos chegam como documento; o `hachoir` é GPL-2.0 (ver decisão 11). Ao receber, a duração e o tamanho vêm na própria mensagem |
| 6 | Nota de voz | Adotada | **Ogg/Opus mono 48 kHz, nível padrão do `soundfile` (~62 kbit/s)**, ajustável nas configurações | Exigência dos dois serviços para aparecer como mensagem de voz; no teste de microfone, nenhuma diferença perceptível entre ~260 e ~62 kbit/s, com um quarto do tamanho |
| 7 | Fala | Proposta | DLL do controlador do NVDA, carregada por `ctypes` | Fala direta funcionou (código 0) |
| 8 | Empacotamento | Proposta | **PyInstaller `--onedir`** | 95 MB; todos os componentes carregam |
| 9 | Provedores | Proposta | Uma interface comum (conectar, listar, ler, enviar, baixar, eventos), uma implementação por serviço, cada uma em sua thread | Telethon usa `asyncio`; o neonize bloqueia ao conectar |
| 10 | Histórico | Proposta | Banco local (SQLite) | O WhatsApp só entrega mensagens como eventos |
| 11 | Licença | Adotada | **GPL-3.0-or-later** | Escolha do responsável: versões derivadas devem continuar abertas. O `hachoir` (GPL-2.0) fica fora do aplicativo (decisão 5); restam licenças a conferir (pendência 1 e `docs/licencas-de-terceiros.md`) |

## Interface e acessibilidade

- Nenhum fluxo pode depender de ler o terminal ou de ver a tela.
- Tratar Enter e Esc na janela (`EVT_CHAR_HOOK`); o `ListBox` não entrega o Enter.
- Ao abrir uma conversa: foco no item "Início das mensagens não lidas" ou, se
  não houver, na última mensagem. Esc volta para a lista de conversas.
- Na caixa de digitação, Enter envia e Shift+Enter quebra a linha; Control+Enter também envia (função `enviar_msg` dos atalhos, trocável). 22/10/2026: a opção `enter_envia` (Escrita) vem ligada; desmarcada, só Control+Enter envia e Enter quebra a linha, como no Telegram Web e no Gmail.
- Três estilos de leitura da mensagem (autor primeiro, conteúdo primeiro, autor
  só quando muda), escolhidos num menu.
- Avisos de mensagem nova: fala pelo NVDA mais som, ambos desligáveis.
- **Login em janelas próprias** (adotado): campos rotulados e erros em caixa de
  mensagem do Windows. Nada de Bloco de Notas nem terminal no aplicativo (o
  Bloco de Notas era só um recurso dos experimentos).
- **WhatsApp** (etapa 2, adotado): pareamento por código numérico **ou** QR
  Code, na mesma janela; o QR se renova sozinho e a troca é anunciada.
- Esc na caixa de digitação cancela a resposta em andamento, se houver; senão
  volta para a lista de conversas.

## Aplicativo (etapa 1)

- **Dados fora do programa**: sessões, banco (`aurora_social.db`), configuração e
  logs em `%APPDATA%\Aurora Social`. Nada que dê acesso às contas fica na pasta do
  repositório.
- **Credenciais do Telegram** (`api_id`/`api_hash`) identificam o aplicativo;
  o projeto vai registrar as suas e embuti-las (`config.py`). Até lá, vêm do
  arquivo dos experimentos ou são pedidas uma vez.
- **Etapas**: 1) Telegram com texto; 2) WhatsApp; 3) mídias; 4) várias contas,
  avisos e configurações.
- **WhatsApp (etapa 2a)**: neonize fixado na versão testada (0.5.2), com
  `connect()` numa thread própria e os envios numa fila; o aparelho aparece no
  celular como "Aurora Social". Encerrar usa `stop()` (o `disconnect()` não termina
  a conexão). As conversas vêm do banco local e das mensagens que chegam.
  Conversas com endereço LID são trocadas pelo número quando o WhatsApp
  informa. O QR Code é desenhado com o `segno`, que já vem com o neonize.
- **Histórico do WhatsApp (etapa 2b)**: o celular só manda histórico logo
  depois do pareamento. Antes de parear, a pessoa escolhe até onde trazer
  (recentes, 30 dias, 6 meses, 1 ano ou tudo); o pedido vai ao celular
  (`requireFullSync` e `fullSyncDaysLimit`) e o app guarda o que vier dentro
  do período. Medido no 1º pareamento real (padrão do WhatsApp): 145
  conversas, 585 não lidas, 2.000 nomes de perfil e ~30.500 mensagens.
  Conversas de status e canais ficam de fora.
- **Pareamento acessível**: modo código primeiro, com o número já preenchido;
  o código abre numa janela só dele, com o foco no código (como no WinZapp);
  sons de pronto, atualizado e conectado. QR com margem de 6 módulos, preto
  puro sobre branco, ampliado só por números inteiros, e opção de tela cheia
  (verificado com um leitor de QR nos testes). Conta desconectada pelo
  celular: o app oferece parear de novo na mesma conta, mantendo as
  conversas. Menu Arquivo, Remover uma conta.
- **Testes automáticos** rodam fora do Windows (núcleo, banco, leitura de MP4,
  provedor do Telegram com cliente simulado e lógica da janela com um wx
  simulado). O que depende de tela, NVDA e conta real é testado no Windows.

## Riscos e pendências

1. **Licenças.** O `hachoir` declara GPL-2.0 sem "ou posterior" (conferido
   no pacote 3.4.0), incompatível com a GPL-3.0-or-later: **não entra no
   aplicativo** (decisão 5); só os experimentos antigos o usam. Falta
   conferir a licença da DLL do controlador do NVDA e das dependências Go
   embutidas na DLL do neonize (veja `docs/licencas-de-terceiros.md`).
2. **Bloqueio de contas**: nenhum dos dois serviços oferece API oficial para
   contas pessoais. O risco existe e não foi medido. A troca de conta dentro do
   mesmo app mitiga o efeito, não a causa.
3. **Dependência de terceiros**: o neonize é mantido por terceiros e acompanha a
   whatsmeow; mudanças do WhatsApp podem quebrá-lo.
4. **Distribuição**: executáveis sem assinatura costumam gerar alerta do
   SmartScreen e de antivírus em outros computadores (não testado aqui).
5. **Notas de voz gravadas no app**: qualidade padrão definida (decisão 6).
   Falta enviar uma nota gravada pelo WhatsApp. O app deve medir o nível e
   avisar quando a gravação saturar (aconteceu no teste) e listar microfones
   pela WASAPI; microfones Bluetooth limitam a voz a 8 kHz.
6. **Vídeo sem miniatura** e arquivos acima de 20 MB: ainda não avaliados.
7. **Chamadas**: fora do escopo no WhatsApp (desde 19/10 o Aurora Social ao
   menos avisa e registra a chamada na conversa). O neonize só avisa e recusa; uma
   biblioteca separada (meowcaller) existe, mas é jovem e não está exposta
   ao Python. **No Telegram, em investigação (15/10/2026)**: o `py-tgcalls`
   3.0.0 (LGPL-3.0, sobre a NTgCalls, a mesma família de motor de chamada que
   os clientes oficiais usam) tem chamada 1 a 1 com Telethon e rodas prontas
   para Windows; instala em ~63 MB e lista microfone e alto-falante do
   Windows sem FFmpeg. **Teste real (15/10/2026, `9-teste-chamada-telegram.bat`)**:
   chamada de voz de 45 s, ligando do computador para um celular; atendida
   após 16,8 s de toque e **voz boa nos dois lados**, sem FFmpeg, só com o
   microfone e a saída padrão do Windows. Ambiente de ~59 MB (a NTgCalls
   sozinha tem 26 MB). **Não medido**: uso de CPU (veio vazio), latência,
   chamada recebida, vídeo, queda de rede, microfone Bluetooth. Sem janela
   nem tecla de atender/recusar/mudo: só existe o experimento.

## Plano do projeto (lista de ideias do responsável, 13/10/2026)

Aprovado pelo responsável. As ideias foram divididas pelo efeito na base.

### Grupo 1: afeta a base, feito antes da etapa 3 (CONCLUÍDO)

Todos os itens abaixo estão implementados (conferido no código em
14/10/2026, versão 2026.10.14.15). Não foram todos verificados no app real.

- [x] **Versão `ano.mês.dia.dígito`** (ex.: 2026.10.9.0; uma segunda versão no
  mesmo dia é 2026.10.9.1). Cabe nos metadados de versão do Windows (quatro
  números até 65535); entra no instalador, no executável portátil e na lista
  de programas instalados quando eles existirem (etapa 4).
  Feito: `VERSAO` e `versao_valida` em `aurora_social/__init__.py`.
- [x] **Menu vertical**, como no aurora_social migration: uma única entrada "Menu" na
  barra, aberta pelo Alt, com as seções como submenus.
- [x] **Guia de uso em HTML** no estilo do NVDA, sempre com a versão atual e um
  rodapé com licença, desenvolvedores e site (`ajuda/guia.html`).
- [x] **Dois registros de mudanças**: `novidades.html` para o usuário (da versão
  mais nova para a mais antiga, sem termos técnicos) e `CHANGELOG.md`, o
  registro técnico.
- [x] **Rotas limpas**: dados só em `%APPDATA%\Aurora Social`; arquivos temporários
  numa subpasta própria, limpa pelo app; nada solto no `%temp%` do Windows
  (`config.pasta_temporaria` e `limpar_temporarios`).
- [x] **Recibos por participante** (data e hora de entrega, leitura e
  reprodução; nos grupos, por membro), guardados desde já para a janela de
  dados da mensagem. No Telegram, em grupos, só existe "lida até tal
  mensagem". Feito: tabela `recibos`.
- [x] **Status do WhatsApp guardados** em vez de descartados, para postar,
  curtir e responder depois. Feito: tabela `status`. Postar, curtir e
  responder continuam no Grupo 3.
- [x] **Registro das opções de configuração** (nome, categoria, descrição), base
  da janela de configurações com busca (`config.OPCOES` e `buscar_opcoes`).
  A janela de configurações em si é da etapa 4.
- [x] **Mídias baixadas registradas no banco** (caminho, tamanho, data), base da
  limpeza de conversas: tabela `midias` e `Banco.registrar_midia`. A limpeza
  de conversas em si é do Grupo 3.

### Grupo 2: nas etapas previstas

- **Etapa 3, mídias**: baixar, abrir e enviar foto, vídeo, documento e
  áudio; gravar nota de voz.
- **Etapa 4**: várias contas (acabamento); sons de eventos com arquivos e
  opções; janela de configurações no estilo do NVDA (categorias na vertical,
  itens por Tab, busca); backup e restauração das configurações (sem
  sessões nem senhas); ordem das informações da mensagem definida pelo
  usuário; instalador, portátil, desinstalação limpa e atualização com uma
  janela de novidades em texto somente leitura, com o foco no texto.

### Grupo 3: depois (etapa 5 em diante)

| Ideia | Viabilidade |
|---|---|
| IA multiprovedores (transcrição, descrição de imagem e vídeo, PDF acessível) | Viável |
| Limpeza de conversas com filtros e total antes de confirmar | Feita (17/10/2026): mídias baixadas ou mensagens, com registro (`limpas`) para não voltarem; só um novo pareamento zera |
| Privacidade, editar perfil, bloquear e desbloquear | Viável nos dois serviços |
| Enquetes | Viável nos dois |
| Status: postar, curtir, responder | Viável no WhatsApp, com cuidado |
| Comunidades | Viável para ver (grupos ligados) |
| Contatos | Telegram sim; WhatsApp só leitura (a agenda é do celular) |
| Listas de transmissão | Incerto: suporte limitado da whatsmeow |
| Chamadas de áudio e vídeo | Fora por enquanto: o neonize não tem; no Telegram exigiria componente pesado |

## Etapa 3a: receber e abrir mídias (14/10/2026)

Decisões do responsável: tudo roda dentro do app (como nos clientes do
gênero), as mídias ficam contidas no programa e baixar ao sincronizar ou sob
demanda é configurável.

- **Onde**: `%APPDATA%\Aurora Social\midias\<conta>\<conversa>`; apagadas com a
  conta. Nada vai para Documentos nem para o `%temp%`.
- **Quando baixar**: opção "sob demanda" (padrão) ou "automático" até um
  limite (5 a 100 MB). Mídias do histórico do WhatsApp sempre sob demanda.
- **Como abrir**: leitor próprio. Imagem em janela; áudio e voz com
  soundfile + sounddevice (validados no experimento de voz); vídeo, e áudio
  que a libsndfile não abre (m4a/aac), com o `wx.media.MediaCtrl` do Windows.
  Documentos: texto pequeno no app; os demais têm um botão explícito para o
  programa do Windows (única saída do app).
- **WhatsApp**: o download exige a mensagem original; passa-se a guardar uma
  "ficha" mínima por mídia (sem miniatura). Mídias recebidas antes não têm
  ficha e não baixam.
- **Não verificado nos testes automáticos**: o `MediaCtrl` e as janelas reais
  (só no Windows). Velocidade de reprodução e envio de arquivos ficam para a
  etapa 3b.

## Etapa 3b: enviar arquivos e gravar voz (14/10/2026)

Pedido do responsável: um botão para gravar do microfone e outro para gravar
o som interno do computador, se fosse possível.

- **Som interno é possível**: loopback do WASAPI pela biblioteca `soundcard`
  (BSD-3-Clause). A `sounddevice` do Windows não tem essa captura; a "Mixagem
  estéreo" de alguns drivers não existe em todos os computadores, então não
  serve de base. Verificado no computador de desenvolvimento: um tom de 440 Hz
  tocado nos alto-falantes foi gravado e voltou a 440 Hz. O microfone continua
  na `sounddevice`, validada no experimento de voz.
- **O som interno também grava a fala do leitor de tela** (e qualquer outro
  som). A janela de gravação avisa. Não há como excluir um programa só.
- **Formato**: Ogg/Opus mono 48 kHz, o mesmo do experimento de voz; a
  gravação vai para um WAV temporário e é convertida ao parar.
- **Ambos os botões enviam como mensagem de voz.** Enviar o som interno como
  "arquivo de áudio" (sem a forma de onda de voz) ficou para depois: o
  WhatsApp com Ogg/Opus fora do modo voz não foi testado.
- **Anexar arquivo**: foto (JPG, PNG, WEBP), vídeo (MP4/MOV/M4V/3GP), áudio e
  documento; tudo o mais vai como documento, sem recodificar. Limite de 2 GB.
  O texto da caixa vira legenda.
- **Mídia enviada** é copiada para o armazém da conversa (gravações
  temporárias são movidas) e registrada em `midias`: abre sem baixar.
- **Pendências**: citar a mensagem respondida ao enviar mídia; ~~progresso do
  envio de arquivos grandes~~ (feito em 19/10); escolher microfone e saída
  de som (hoje o padrão do Windows); cancelar um envio em andamento;
  enviar várias mídias de uma vez; miniatura de vídeo e de foto no
  WhatsApp. Nada disto foi verificado nos serviços reais, só com clientes
  simulados.

## Feito depois da etapa 3b (14 e 15/10/2026)

Detalhes técnicos de cada item em `CHANGELOG.md`. Nada abaixo foi verificado
com leitor de tela nem com os serviços reais, salvo onde indicado.

- [x] **Botões de resposta e listas do WhatsApp** (2026.10.14.10 a .15):
  tocar nos botões como `wx.Button` na ordem de Tab. Modelo
  (`templateButtonReplyMessage`) aceito e entendido no teste real;
  `buttonsResponseMessage` recusado com 479 (variantes em teste).
- [x] **Menu Depurar** (2026.10.14.11): estrutura bruta das mensagens,
  registro técnico detalhado do WhatsApp, padrão desligado.
- [x] **Links e botões de endereço pelo Tab; Enter abre mídia ou texto**
  (2026.10.15.0).
- [x] **Velocidade do áudio de 0,25x a 3x**, passo ajustável (2026.10.15.1):
  era pendência da etapa 3b. Só medido com senoides e amostra de voz.
- [x] **Janela de configurações com busca** (2026.10.15.2): parte da etapa 4,
  cobre só as opções que já existem em `config.OPCOES`.
- [x] **Nome de grupo renomeado atualizado** (2026.10.15.3 e .4): no
  Telegram e no WhatsApp, inclusive ao reconectar. Falta verificar
  `get_joined_groups` com um WhatsApp real.

## Chamadas de voz no Telegram (15/10/2026, versão 2026.10.15.5)

Decisão do responsável: seguir com as chamadas depois do experimento 9.

- **Motor**: `py-tgcalls` 3.x (NTgCalls), opcional. Sem ele, o app roda igual
  e o menu Chamada avisa que a conta não faz chamadas. Entra no
  `requirements.txt` (`py-tgcalls>=3.0,<4`).
- **Escopo**: só áudio, só Telegram, só conversas com uma pessoa. Vídeo,
  grupos e o WhatsApp ficam de fora.
- **Janela única que muda de estado** (`interface/chamada.py`), com o foco
  sempre no botão mais provável: Atender ao tocar; Desligar ao chamar,
  conectar e em chamada. Ao tocar, a fala diz "Enter atende, Escape
  recusa". O título da janela e a fala trazem o nome de quem liga.
- **Esc não desliga uma chamada conectada** (fácil de apertar sem querer):
  recusa ao tocar, cancela ao chamar ou conectar; em chamada só lembra do
  botão Desligar. Fechar o Aurora Social com chamada aberta pergunta antes.
- **Microfone e saída**: os do Windows vistos pela NTgCalls; a escolha fica
  em `chamada_microfone` e `chamada_saida` e troca no meio da chamada.
- **Sons**: toque repetido a cada 3 s (recebendo), tom de espera (chamando),
  conectado e desligada; "Som de chamada" desliga os que repetem, a fala
  continua.
- **Segunda chamada** enquanto há uma aberta é recusada sem incomodar.
- **Atalhos** com a janela principal em foco: Ctrl+Shift+L (ligar), J
  (janela da chamada), K (silenciar) e H (desligar).
- **Pendências**: chamada recebida e leitura da janela pelo NVDA ainda não
  testadas no app real; registrar a chamada (perdida, recusada, duração) na
  conversa; escolher dispositivo nas configurações; aviso de áudio em
  silêncio; empacotamento com a NTgCalls (PyInstaller) e as dependências
  Go/C++ para a conferência de licenças; vídeo e grupos.

## Versão 2026.10.18.0 (18/10/2026)

O que entrou neste dia, com as decisões que não aparecem só no código. O texto
para o usuário está em `aurora_social/ajuda/novidades.html`; o técnico, em
`CHANGELOG.md`. **Nada disto foi visto ainda no app real** (só testes
automáticos): a lista do que falta testar fica na memória do projeto.

- **Mensagens**: copiar por tipo de conteúdo; colar mídia (Control V) como
  anexo que espera o Enter, com o texto da caixa de legenda (também em Nova
  mensagem); editar mensagem (F2; 15 min no WhatsApp, 48 h no Telegram);
  encaminhar por reenvio do conteúdo, sem o rótulo "Encaminhada" (decisão do
  responsável); responder em particular a mensagem de grupo; contatos
  recebidos viram botão "Iniciar conversa com" e o aviso "sem suporte" só
  fica para o que não é reconhecido; botão "Entrar no grupo" para convites de
  administrador e links (chat.whatsapp.com, t.me).
- **Conversas**: modo de seleção (Control Espaço) com ações em massa; Delete
  apaga; apagar grupo pergunta entre limpar, apagar da lista e sair do grupo;
  salvar conteúdo em .zip; conversas somente leitura escondem a caixa e os
  botões de envio; janela de detalhes (Control I) com mídias filtradas,
  membros, grupos em comum e administração de grupo (WhatsApp e Telegram) e
  de canal (WhatsApp).
- **Sincronia com o WhatsApp**: aviso de conversa lida no celular
  (`ChatMarkAsReadEv`). A marca de "ouvida" feita no celular com o Aurora Social
  fechado **não chega**: o aviso é efêmero e não há outra fonte. Rejeitada a
  aproximação "conversa lida = áudios ouvidos" (o responsável quer saber o
  que realmente ouviu).
- **Sons**: 18 eventos (16 em 18/10; a reação recebida e a menção ou resposta num grupo entraram em 19/10), cada um com som padrão, sem som ou arquivo na pasta
  `sons` (dentro da pasta de dados, no backup). Eventos novos acompanham o
  som do evento parecido enquanto não têm escolha própria.
- **Backup e restauração**: .zip com senha opcional (AES-256 por `pyzipper`);
  partes escolhidas; configurações valem na hora e o resto troca na próxima
  abertura, guardando o anterior em `antes-da-restauracao`. Depuração e
  exigência do código secreto nunca são restauradas por arquivo. As chaves de
  IA só entram em backup **com senha** (zip cifrado em AES-256; sem senha
  ficariam legíveis): vão em `ia_chaves.json` dentro do zip, decifradas do
  DPAPI na hora de gravar, e na restauração da parte de configurações voltam
  ao cofre cifradas de novo pelo DPAPI do usuário e do computador de destino
  (20/10/2026, a pedido do responsável).
- **Qual versão está em vigor** (07/11/2026): antes de escrever no CHANGELOG ou
  em `novidades.html`, ou de numerar uma versão, conferir no GitHub e não no
  clone local: `git fetch --tags`, `gh release list -L 3` (a marcada Latest
  é a em vigor; ver se não é rascunho nem pré-lançamento) e `VERSAO` em
  `aurora_social/__init__.py`. Mudança feita depois da publicação vai em "Próxima
  versão (ainda sem número)"; o número (o dígito sobe se já saiu versão no
  mesmo dia) só se dá no lançamento.
- **Distribuição**: `ferramentas/publicar.py` monta zip, hash e notas;
  Ajuda, Verificar atualizações só avisa. Instalar, portátil e atualizador
  ficam para perto do lançamento (decisão do responsável). Aviso de software
  experimental no README, no guia, em Sobre e nas notas da Release. Para
  quem recebe um zip: apagar a pasta antiga antes de extrair (instrução dada
  pelo responsável, não automática).
- **Inteligência artificial**: provedores Gemini, OpenAI, Claude, Groq e
  OpenRouter (`nucleo/ia`), desenho dos adaptadores como no WinZapp
  (GPL-3). Por tarefa (voz/áudio, imagem e figurinha, vídeo, PDF) o
  responsável organiza a ordem de tentativa; se um falha, vai ao próximo.
  Chaves cifradas pelo DPAPI do Windows, fora do log e só no backup com senha; consentimento
  por provedor antes do primeiro envio. Modelos padrão vieram do catálogo do
  WinZapp (Gemini 3.8 Flash entra no gratuito; Gemini tem modo automático com
  alternativos). Aprendizados: a Groq (Cloudflare) devolve 403, erro 1010, ao
  User-Agent do Python, e a OpenAI devolve 429 `insufficient_quota` sem
  saldo; ambos pareciam "chave recusada". O Enter em mídia é configurável
  (abrir, baixar ou usar a IA). Fica para depois: perguntas de acompanhamento.
  2026-12-06: o limite de tamanho deixou de ser um número fixo (14 MB). O
  Juan era barrado por um limite local; agora vale o que a documentação de
  cada provedor diz por tipo de mídia (`ia/limites.py`, com fonte e data da
  conferência) e, onde ela não diz, só o teto de 100 MB (memória). Recusa real
  do provedor (413, ou 400/422 com texto de tamanho) vira o limite da conta por
  30 dias (`ia_limites_aprendidos`, fora do backup) e some se um arquivo igual
  ou maior passar. Nenhum provedor informa o limite por API. Gemini acima de
  14 MB: envio pela API de arquivos (`ia/gemini_arquivos.py`, resumable, em
  partes direto do disco, até 2 GB e 50 MB em PDF), apagado logo depois do
  uso. Sem teste ao vivo.
  2026-10-19: vídeo fora do Gemini vai por quadros (uma grade de 4, 9 ou 12
  quadros com a hora, em uma imagem só, via OpenCV) e a fala é transcrita a
  parte; modo automático escolhido conversa por conversa (voz/áudio e
  fotos/figurinhas; vídeo e PDF nunca automáticos), por ser uma chave paga e
  haver grupos barulhentos. Ainda não visto no app real nem no exe (conferir
  se o PyInstaller leva o cv2).
- **Chamadas do WhatsApp (pesquisa, em espera)**: o neonize só tem a
  sinalização. O WhatsApp Web ganhou chamadas (jul/2026) e o WA-JS aciona a
  pilha de VoIP dele; o WinZapp já faz chamadas assim (WPPConnect + Chrome,
  áudio ligado ao Python). Plano proposto, não iniciado: experimento (Playwright
  + Edge + WA-JS, pareamento por código como segundo aparelho, medir tempo e
  memória), opcional e desligado por padrão, sem trocar o acesso atual às
  mensagens pelo WPPConnect. O responsável deixou o assunto de lado.

## Versão 2026.10.21.0 (21/10/2026): botões e listas de empresa, registro e barras de progresso

- **Resposta a botões e listas de mensagens de empresa**: o servidor do
  WhatsApp recusava (erro 479) porque o whatsmeow põe um nó `<biz>` nessas
  respostas e o WhatsApp Web não. Decisão: tirar o nó na DLL de teste do
  neonize, em vez de embrulhar a resposta em "documento com legenda" (o
  servidor aceita, mas a empresa ignora a mensagem, e o aplicativo diria
  "enviada" sem resposta). Um PR para o whatsmeow foi proposto. Sem a DLL de
  teste, as respostas voltam a dar 479 (`docs/neonize/sem-no-biz-whatsmeow-send.go.diff`).

- **Verificado ao vivo pelo responsável** (o que só os testes automáticos não mostram):
  - lista de uma empresa de energia (Equatorial, "Consulta de Débitos"): a empresa respondeu, em 21/10/2026, com a DLL de teste sem o nó `biz`;
  - barras de progresso (atualizar, instalar, backup, transferências): ficaram como ele queria (confirmado em 20/10/2026, em outra conversa);
  - não verificado ao vivo: o quick_reply nativo de mensagens interativas pelo Aurora Social (só testes automáticos; no WinZapp foi visto).

### Áudio, grupos, sons e quedas

- **M4A/AAC no player do app**: decodificar com o PyAV para WAV temporário em
  vez de mandar ao player do Windows, para entrar na sequência de áudios.
- **Abrir grupo sem esperar as menções**: a releitura de nomes (rede, ~0,3 s
  cada) vai para segundo plano; quem segue sem nome só é procurado após 10 min.
  Mensagem editada passa a mostrar o nome.
- **Sons**: uma thread por vez no PortAudio (acessos simultâneos derrubavam o
  programa); sons de até 2 s pré-carregados na RAM; espera do Enter de 40 para
  10 ms. `falha-nativa.log` recebe também o stderr das DLLs.
- **Visto no app real pelo responsável (21/10/2026)**: barras de progresso (envio
  de arquivo grande), espera de 10 ms, M4A tocando e entrando na sequência, e o
  exe novo abrindo normal. Não visto: som de envio mais rápido e atualização
  pela janela (a barra de progresso da atualização só aparece quando a 21.0
  atualizar para a versão seguinte).

### Registro e barras de progresso

- **Registro (log) que o usuário manda ao suporte**: o texto prometia nunca
  guardar telefone completo nem texto de mensagem, mas o log real trazia
  telefones (aviso "mensagem não decifrada" e avisos do whatsmeow, com
  endereços `@s.whatsapp.net`, `@lid` e `@g.us`) e os 80 primeiros
  caracteres de mensagens de empresa. Agora todo o registro passa por
  `mascarar_texto` e a estrutura das mensagens de empresa sai sem os textos.
  O que pedir: `aurora_social.log` (e `.1` a `.4`) e, se o programa fechou
  sozinho, `falha-nativa.log`, mais a versão e a hora do problema. Nunca
  `sessoes`, `config.json`, `aurora_social.db`, `ia_chaves.json`, backups nem o
  que o modo de depuração grava. Nomes de grupos e de contatos não são
  mascarados.

### Barras de progresso

- **Por que**: o NVDA toca bipes que sobem do grave ao agudo numa barra de
  progresso (só na janela em primeiro plano); isso diz mais ao cego do que a
  fala "20 por cento" (pedido do responsável). Avanços longos abrem uma
  janela com `wx.Gauge`: atualizar (com Cancelar), instalar, criar portátil,
  fazer e restaurar backup, download pedido (Cancelar) e envio grande. Os dois
  últimos só abrem depois de 1 s e há a opção `barra_de_progresso` para eles.
- **Cuidado**: a janela toma o foco; no envio, quem está digitando perde as
  teclas para a janela (ela não tem Enter padrão, então um Enter perdido não
  cancela nada). Por isso a opção e o atraso de 1 s.
- **Não visto no app real**: nada disso foi visto com o NVDA ligado (bipes,
  foco na volta à janela principal).

## Versão 2026.10.20.0 (20/10/2026): mensagens temporárias

- **Identificar e definir**: o WhatsApp manda o prazo em cada mensagem
  (`contextInfo.expiration`) e o ajuste da conversa em
  `ProtocolMessage.EPHEMERAL_SETTING`; o Telegram, `ttl_period` na mensagem e
  o aviso de serviço `MessageActionSetMessagesTTL`. Períodos: WhatsApp 24
  horas, 7 dias e 90 dias; Telegram 1 dia, 1 semana e 1 mês; 0 desliga. Em
  Detalhes da conversa (só conversas e grupos; canais não têm). Chats
  secretos do Telegram ficam de fora (o Telethon não os cobre).
- **Enviar**: o whatsmeow não põe o prazo sozinho, então o Aurora Social o põe em
  cada mensagem (`com_expiracao`); sem isso a mensagem enviada daqui não some
  no celular. O Telegram aplica o prazo da conversa no servidor.
- **Apagar aqui**: cada aparelho apaga no prazo; o Aurora Social apaga daqui (e a
  mídia baixada) por uma varredura ao abrir e a cada minuto, com a opção
  `temporarias_apagar_aqui` (Privacidade, ligada, decisão do responsável).
  Usa `limpeza.apagar_mensagem`, que registra para a sincronia não trazer de
  volta. Desligada, a mensagem fica e a linha diz que passou do prazo.
- **Não verificado no app real**: nada disso foi visto em conta real
  (mudar o prazo no WhatsApp, receber e enviar com prazo, a unidade que a DLL
  espera, o aviso do Telegram). O `set_disappearing_timer` do neonize não
  serve (confunde nanossegundos e milissegundos e manda a hora errada), por
  isso o Aurora Social chama a DLL direto.

## Versão 2026.10.19.1 (19/10/2026): instalar e portátil

- **Como o NVDA, sem administrador**: o executável de uma cópia portátil
  oferece "Instalar o Aurora Social neste computador..." (Menu); a instalada
  oferece "Criar cópia portátil..." e "Desinstalar". Instala em
  `%LOCALAPPDATA%\Programs\Aurora Social`, com atalhos (menu Iniciar, área de
  trabalho opcional) e entrada em Aplicativos instalados. Decidido com o
  responsável: por usuário (sem UAC), dados portáteis na pasta `dados` ao
  lado do executável.
- **Dados**: a instalada usa `%APPDATA%\Aurora Social`. A portátil usa `dados` se
  essa pasta existir; sem ela (o zip das Releases), continua em
  `%APPDATA%`. Criar a cópia portátil pode levar os dados (inclui as
  sessões, com aviso); instalar a partir de uma portátil com `dados` pode
  levá-los para o computador, guardando os de antes.
- **Download em um arquivo só**: o que as pessoas baixam é o `Aurora Social.exe`
  das Releases (instalador de um arquivo, com o programa embutido): abre
  direto nos botões Instalar, Criar cópia portátil, Guia de uso e Fechar,
  sem "usar sem instalar" (a portátil cobre esse caso). O `Aurora Social.zip`
  (nome fixo) continua nas Releases para o atualizador e para quem quiser
  extrair à mão. Sem assinatura, o SmartScreen e alguns antivírus podem
  avisar; UPX desligado para não piorar. MSI descartado: não comporta a tela
  de botões. Pendente: assinar os dois executáveis.
- **Janela da atualização e o GitHub**: a janela abre com o texto (versão
  oferecida e novidades de todas as versões desde a que está em uso)
  focado; Tab leva a Sim e Não. Para uma versão instalada hoje receber o
  aviso basta publicar uma Release com `ferramentas/publicar.py`: tag
  `ano.mes.dia.digito` maior que a em uso, `Aurora Social.zip` e
  `Aurora Social.zip.sha256` anexados e as notas com `## Novidades da versão X`
  (o `publicar.py` já faz tudo isso, a partir de `novidades.html`). Sem o
  texto de novidades no `novidades.html` a Release sai vazia.
- **Desinstalar e backup**: antes de desinstalar (menu ou Aplicativos
  instalados) o programa pergunta se quer o backup de sempre; se o backup
  falhar ou a pessoa desistir de escolher o arquivo, nada é desinstalado.
  Depois, os dois caminhos perguntam se apaga os dados (Sim, Não, Cancelar).
  O menu fecha o programa de verdade, mesmo com "Continuar em segundo plano"
  ligado (05/11/2026: antes ia para a bandeja e segurava as pastas), e o que
  estava em uso é apagado por um processo separado, fora das pastas.
  Princípio (do responsável, desde o início; reforçado em 06/11/2026):
  desinstalar não deixa partes do aplicativo espalhadas pelo sistema. Fica
  só o que a pessoa escolher guardar (os dados) e os backups que ela salvou.
  Nada novo pode gravar fora da pasta do programa e da pasta de dados sem
  entrar na lista do que `nucleo.instalacao.desinstalar` apaga.
- **Tela de boas-vindas**: ao abrir o executável de uma cópia não
  instalada, sem `dados` e sem `sem-boas-vindas.txt`, aparece um texto
  curto sobre o programa e os botões Instalar, Criar cópia portátil, Guia de
  uso, Usar sem instalar (com opção de não mostrar de novo) e Fechar. O
  botão "Usar sem instalar" foi acrescentado ao pedido, senão o zip das
  Releases não abriria o programa.
- **Atualização pelo programa**: Ajuda, Verificar atualizações oferece
  "Baixar e instalar a atualização" quando a Release tem o zip e o
  `.sha256`. Baixa só de github.com por https, confere o SHA-256, extrai ao
  lado da pasta do programa (`.atualizacao`) e, depois de fechar, um `.bat`
  troca a pasta (a antiga vira `.antiga` até a nova abrir), mantendo `dados`.
  Vale para instalada e portátil. A verificação automática ao abrir só
  avisa. Para as versões antigas (sem este código) a troca continua manual.
- **Não feito**: assinatura do executável, instalar para todos os
  usuários, restauro automático se a versão nova não abrir. **Não testado
  no app real**: instalar, desinstalar, criar portátil e atualizar com o
  executável gerado e uma Release de verdade (o script de troca foi testado
  com pastas de mentira).

## Versão 2026.10.19.0 (19/10/2026)

O que entrou neste dia, com as decisões. Texto para o usuário em
`aurora_social/ajuda/novidades.html`; técnico em `CHANGELOG.md`. **Visto pelo
responsável no app real** (19/10): leitura única do nome na lista de
conversas, busca das configurações (seta para baixo), presença no título,
transcrição e descrição automáticas e reações. **O resto só passou nos testes
automáticos** e entra na lista de testes pendentes. O commit do dia é feito
no fechamento, por assunto.

- **Leitor de tela**: a lista de conversas virou `ListCtrl` de uma coluna
  (como as categorias das configurações), por causa da leitura dupla do NVDA;
  a busca das configurações leva ao primeiro resultado com a seta para baixo;
  a fala das mensagens novas se separou em três opções independentes do som
  (conversa aberta, outras conversas e fora do Aurora Social; quem tinha a antiga
  ligada continua ouvindo tudo); o texto da IA é falado inteiro ao ficar
  pronto e a linha da mensagem traz a descrição inteira (transcrição até 1000
  letras, ajustável); a porcentagem falada do download é configurável (só o
  Telegram informa o avanço). A documentação passou a falar em "leitores de
  tela"; a fala direta continua sendo do NVDA e isso está dito.
- **IA**: descrição de vídeo por quadros (uma grade de 4, 9 ou 12 quadros com
  a hora, via OpenCV) para qualquer provedor que veja imagens, com a fala
  transcrita à parte; o Gemini segue recebendo o vídeo inteiro (desde 06/12/2026 até 2 GB, pela API de arquivos).
  Transcrição e descrição automáticas ao receber, **ligadas conversa por
  conversa** (voz/áudio e fotos/figurinhas; vídeo e PDF nunca), sem janelas e
  sem pedir consentimento no automático (o consentimento do provedor é dado
  uma vez, pelo menu da mensagem).
- **Pareamento do WhatsApp**: janela com dois botões (telefone, com o número
  em formato internacional, e QR Code já em tela cheia). Os erros "código não
  aceito" e "HMAC do pareamento" vêm de dentro do whatsmeow (a janela e o
  provedor não mudaram); um testador com o executável do dia anterior teve o
  mesmo, então a causa provável é instabilidade do WhatsApp. O Aurora Social agora
  detecta a falha, avisa e refaz a conexão (até 3 vezes) para vir QR e código
  novos.
- **Presença**: status da pessoa no título (online, visto por último,
  digitando). No WhatsApp isso exige que a conta fique "disponível" enquanto a
  conversa está aberta (e quem esconde o próprio status não vê o dos outros);
  ao fechar a conversa volta a "indisponível". O Telegram não recebe nada do
  Aurora Social. Opção desligável.
- **Reações e emojis**: reagir (lista curta, "Outro emoji..." e tirar) no
  WhatsApp e no Telegram, e buscar emoji pelo nome em português para escrever
  (pacote `emoji`, BSD, sem tons de pele). O Telegram passou a mostrar as
  reações recebidas.
- **Detalhes de mensagem de grupo (WhatsApp)**: resumo (enviada em, recebida,
  aberta e reproduzida por N pessoas) e um botão por item com a lista de
  membros, data e hora e o menu dos membros do grupo. O Telegram só mostra a
  hora do envio (não guarda recibo por membro).
- **Chamadas do WhatsApp**: continuam sem atendimento no Aurora Social. Ele avisa
  quem liga (janela OK e Conversar, opção desligável) e registra na conversa
  (recebida, perdida, recusada ou atendida em outro aparelho, com duração).
- **Status e histórias**: o status do WhatsApp e as histórias do Telegram
  viram uma "conversa" de tipo status por pessoa, no filtro "Status e
  histórias" (fora de "Todas"). Ver, tocar, marcar como visto, responder em
  particular (só texto) e curtir. Somem após 24 h; no WhatsApp só chegam os
  publicados com o app conectado. **Postar** status (texto, foto ou vídeo) e
  história (foto ou vídeo, com legenda; no Telegram escolhe-se contatos ou
  todos). **Decisão do responsável**: quem vê o status do WhatsApp se define
  pelo celular; o neonize só lê essa privacidade (não há setter), e a tela de
  Privacidade mostra a escolha em modo leitura.
- **Prévia de links**: usa a prévia que o remetente manda junto (padrão).
  Buscar a página no computador é opcional e **desligado por padrão**, para
  receber e para enviar, porque o site vê o IP; só abre http/https públicos,
  nunca a rede local (nem por redirecionamento), com 5 s e 400 KB. No
  Telegram, com a opção de enviar desligada, a mensagem sai sem a prévia que o
  servidor montaria.
- **Sons**: tela refeita no estilo do WinZapp (caixa de pacote, lista de
  eventos ativados ou desativados, Ouvir som e, nos personalizados, Procurar
  som). Pacotes: Padrão (bips do sistema), Aurora Social (18 sons sintetizados
  aqui, sem amostras de terceiros, por causa das licenças; estéreo, até 2 s,
  começam no primeiro instante) e personalizados (arquivos importados para
  `sons\pacotes\<nome>` ao aplicar). Os dois primeiros não se editam. As
  opções `som_*` antigas viram o pacote "Personalizado". O exe precisa levar
  `aurora_social/sons` como dado (o spec local já leva; fora do git).
- **Menu de contexto de mídia**: reproduzir ou abrir, baixar e salvar cópia
  sempre aparecem, mesmo com o Enter configurado para a IA ou só baixar.
- **neonize**: o pino segue em 0.5.2. O venv usa uma DLL e arquivos de teste
  (avisos ao vivo, `send_app_state`, `fetch_app_state`); a cópia fica em
  `Backup\neonize-0.5.2-teste` (fora do git, com `SHA256SUMS.txt` e
  `Backup\restaurar_neonize_teste.py`), e `Backup\neonize-0.5.2-original`
  agora tem os 7 originais. Para atualizar: conferir se a versão nova traz os
  PRs (#227 a #232), trocar o pino, testar numa conta real e lançar um
  Aurora Social novo; sem eles, a atualização desfaz os recursos de teste.
- **Progresso de download e envio**: no Telegram para todo arquivo; no
  WhatsApp só com a DLL de teste do neonize (que ganhou download direto para o
  arquivo e upload lendo do disco, com progresso e cancelamento), usada em
  arquivos a partir de 8 MB. Com o neonize oficial volta ao comportamento
  antigo (tudo em memória, sem porcentagem). A mudança precisa de PR no
  neonize, como as outras (patch em `docs/neonize/`).
- **Menções e nomes de perfil (WhatsApp)**: o nome de perfil passou a ser
  guardado pelos dois endereços da pessoa (telefone e LID, o segundo vem em
  `SenderAlt`) e procurado também nas mensagens guardadas por todos eles;
  as menções antigas só com telefone são refeitas ao abrir o grupo. As
  listas de quem recebeu, abriu e reproduziu usam a mesma busca, sem rede.
- **Sons de reação e de menção**: dois eventos novos (reação a uma mensagem
  sua; menção ou resposta a você num grupo, que substitui o som comum de
  grupo e não depende da opção "Som ao receber mensagem"). O tom de
  "chamando" do pacote Padrão passou de 0,4 s para 1,5 s.
- **Enter e a palavra digitada**: o Enter da caixa é tratado antes do
  controle, então o NVDA não fecha a última palavra digitada e a junta com a
  primeira da próxima mensagem. Dica sem código: espaço antes do Enter (é
  tirado ao enviar). Há uma opção experimental e desligada que entrega o
  Enter ao controle antes de enviar; falta ver como o NVDA reage.
- **Ainda não visto no app real**: avisos de chamada, vídeo por quadros,
  progresso de download e envio no WhatsApp (DLL nova), os dois sons novos
  (reação e menção), a opção do Enter, nomes de perfil nas menções e nas
  listas de recibos, detalhes de grupo, busca de emojis (Control Ponto) e menu de mídia, pacotes
  de sons e a tela nova, status e histórias (ver, responder, curtir e postar),
  prévia de links, o reinício do pareamento e o executável com OpenCV, emoji e
  `aurora_social/sons` (conferir o PyInstaller).

## Mídia como resposta e menção por @ (23/10/2026)

Pedido do usuário: o programa dizia que a mídia ia sem citar a mensagem respondida; agora cita. E, em grupo, digitar @ lista os membros para mencionar. Decisões: a menção fica na caixa como "@Nome" (legível pelo leitor de tela) e só vira o formato do serviço no envio; o @ só abre a lista no começo ou depois de espaço (não atrapalha e-mails); Esc na lista deixa o @ digitado. Pendente: o usuário testar com contas reais (resposta com documento e foto no WhatsApp e no Telegram; menção com e sem @usuario no Telegram).

## Versão 2026.10.23.0 (23/10/2026): menus novos, criar grupos, chamadas e enquetes

Reúne tudo o que entrou depois da 2026.10.21.0 (o detalhe técnico está no CHANGELOG): chamadas de voz do WhatsApp pela DLL de teste do neonize, corretor ortográfico, atalhos personalizáveis, gravar por atalho, segundo plano e bandeja, enquetes, menus Novo e Ir para, configurações Interface e Mensagens, criar grupo, canal e comunidade, tópicos de grupo do Telegram, estado reproduzida, correção do áudio Ogg, credenciais do Telegram embutidas e o formulário de relatos. As confirmações do responsável estão nas seções abaixo. **Ainda sem teste no app real:** criar grupo, canal e comunidade nos dois serviços, tópicos do Telegram, Nova chamada, Novo contato, a busca em Gerenciar contatos, as credenciais embutidas no executável, a tela de Atalhos e o gravar por atalho, o segundo plano, votar e quem votou no Telegram, e o estado reproduzida nas mensagens antigas.

## Segurança dos dados: só documentar por ora (23/10/2026)

- Perguntaram ao responsável sobre a segurança dos dados do WhatsApp e do
  Telegram. Hoje só as chaves de IA são cifradas (DPAPI); sessões, banco de
  mensagens e mídias ficam em arquivos comuns na pasta de dados, e o código
  secreto das trancadas só as esconde na interface.
- Decisão do responsável: **dizer isso com clareza no guia** (seção
  "Segurança e privacidade dos seus dados": o que sai do computador, o que é
  e o que não é cifrado, BitLocker e conta com senha, o que fazer se perder o
  computador, risco de restrição da conta) e **não aumentar a complexidade
  agora**. Só reabrir se muitas pessoas questionarem ou se acontecer algo.
- Se reabrir, ordem sugerida: sessão do Telegram via DPAPI (custo mínimo);
  SQLCipher no banco de mensagens, medindo antes e depois (faixa típica de 5 a
  15%, não medida aqui); sessão do WhatsApp por último, pois depende da DLL do
  neonize. Mídias ficam de fora (BitLocker cobre).

## Funções do plano original que faltavam (23/10/2026)

Conferido o plano de 13/10 contra o código. Decisões do responsável:

- **Janela de atualização**: está exatamente como planejado.
- **Listas de transmissão**: ficam quietas. Se algumas pessoas pedirem, o
  responsável avalia se implementa.
- **A fazer (vale a pena)**:
  1. **Bloquear e desbloquear contatos**, com uma **lista dos bloqueados**.
  2. **Editar o perfil** (nome, recado e foto), com a alteração indo para os
     dois serviços.
  3. **Ordem das informações**, escolhida pelo usuário, nas mensagens e
     também na lista de conversas ("é algo a ver", ou seja, a estudar o
     desenho antes).
- **Continuam fora**: chamadas de vídeo; assinatura do executável (depende de
  certificado).
- **Viabilidade** (conferida em 23/10/2026): o neonize do venv tem
  `update_blocklist`, `get_blocklist`, `set_profile_name`,
  `set_status_message` e `set_profile_photo`; o Telethon cobre o Telegram
  (`contacts.Block`, `Unblock`, `GetBlocked`, `account.UpdateProfile`,
  `photos.UploadProfilePhoto`). Falta desenhar a interface e testar ao vivo.

### Bloquear e desbloquear (23/10/2026, versão 2026.10.23.1)

- Feito nos dois serviços: `Provedor.bloqueados`, `esta_bloqueado` e `bloquear`; janela "Contatos bloqueados" (menu Contatos) e "Bloquear ou desbloquear" (menu Contatos e menu de contexto da conversa privada). Só pessoas; grupos e canais não.
- Decisões: o item da conversa **inverte o estado atual** (confere o serviço antes e pergunta), em vez de um rótulo que muda, porque o estado só se sabe indo à rede e o menu de contexto não pode esperar; na lista, Desbloquear age direto (Enter também) e Bloquear alguém pergunta antes.
- **Verificado ao vivo pelo responsável (23/10/2026):** "tudo se comportou conforme eu esperava" (dito depois de testar o bloqueio, o perfil e a lista de conversas; ele não detalhou caso a caso, então não se sabe se testou os dois serviços em cada função). Os pontos de atenção abaixo ficam como foram escritos, sem relato de problema.
- Pontos de atenção no WhatsApp (antes do teste): a lista de bloqueio pode guardar o endereço LID (o código compara pelo número e desbloqueia pelo endereço da lista) e o bloqueio por telefone novo usa o JID do número; se o serviço recusar, o erro aparece na fala e numa mensagem.
- Junto veio a correção do voto em enquete do WhatsApp (`EncodeError` do `MessageInfo`, visto no log de 23/10 às 13:27 e 13:27:50). No Telegram não há falha de voto nesse log; o relato do responsável sobre o Telegram por volta das 13h28 não bate com as linhas do log, que são do WhatsApp.

- **Voto em enquete de canal do WhatsApp: adiado (23/10/2026).** O whatsmeow só tem reação e "visto" para canais (conferido em `newsletter.go`), e o neonize não vota; o Aurora Social avisa que não vota e manda votar pelo celular. Implementar exigiria descobrir o formato do voto em canal e mexer na DLL. Só voltar ao assunto se virar demanda.

### Editar o perfil (23/10/2026, versão 2026.10.23.1)

- Feito nos dois serviços: nome, recado e foto (e o sobrenome no Telegram), em Ferramentas, "Editar o meu perfil". Envia só o que mudou e diz o que ficou salvo e o que o serviço recusou.
- Decisões: a foto é preparada pelo Aurora Social (centro em quadrado, 640 px, JPEG) para o responsável poder escolher qualquer imagem; **sem remover a foto** por ora (o neonize não tem e o Telegram pediria outra chamada); o recado do Telegram aceita até 140 no formulário (Premium) e o serviço recusa acima de 70 sem Premium, com a frase explicada.
- **Verificado ao vivo pelo responsável (23/10/2026):** "tudo se comportou conforme eu esperava" (ver a nota do bloqueio acima: ele não detalhou). Pontos de atenção (antes do teste): o `set_profile_name` do neonize grava o nome de exibição (push name) e não confirmei que o WhatsApp o mostra na hora a quem já tem a conversa aberta; ler o recado próprio no WhatsApp depende de `get_user_info` do próprio JID.

### Lista de conversas configurável (23/10/2026, versão 2026.10.23.1)

- A ordem das informações **da mensagem** já existe (estilos em Exibir, "Como cada mensagem é lida"); o que faltava era a **lista de conversas**. Quatro itens: nome da conversa, serviço, quantidade de não lidas e trecho da última mensagem. Cada um liga e desliga, com ordem escolhida pelos botões Mover para cima e para baixo.
- Onde: botão "Lista de conversas" na categoria Interface (valor pendente até OK ou Aplicar, como as outras configurações) e submenu "Lista de conversas" em Exibir (efeito imediato).
- Decisões: pelo menos um item sempre ativado (a tentativa de tirar o último é recusada e falada); **o trecho vem desligado por padrão** (a leitura da lista segue como sempre foi); fixada e silenciada aparecem sempre, depois do serviço (ou do nome); se os itens ativados não têm nada a mostrar numa conversa (sem não lidas e sem trecho, por exemplo), mostra o nome. Trecho: até 80 caracteres, "Você:" nas minhas e o autor nos grupos.
- O trecho vem do banco numa consulta só, em segundo plano, quando o item está ligado, e depois acompanha as mensagens novas, editadas e apagadas.
- **Verificado ao vivo pelo responsável (23/10/2026):** "tudo se comportou conforme eu esperava" (ver a nota do bloqueio acima). Antes disso, a janela de ordem foi aberta com o wx de verdade (sem mostrar) e funciona; falta ver com o leitor de tela e com muitas conversas (o tempo da consulta do trecho num banco grande).

### Arquivar avisa o celular (23/10/2026, versão 2026.10.23.1)

- Arquivar e desarquivar uma conversa do WhatsApp no Aurora Social nunca avisava o
  celular (a fala dizia "só no Aurora Social"; o comentário dizia que a biblioteca
  não deixava). Depois do conserto do `send_app_state` (17/10) fixar,
  silenciar e apagar passaram a avisar, mas arquivar ficou sem código. Agora
  `ProvedorWhatsApp.arquivar_conversa` manda o aviso de estado `archive`
  (coleção `regular_low`, versão 3, `ArchiveChatAction` com a hora da última
  mensagem), pelo mesmo `_enviar_estado`.
- **Verificado ao vivo pelo responsável (23/10/2026):** arquivar no celular já
  chegava ao Aurora Social; arquivar e desarquivar no Aurora Social agora "refletiu no
  celular".

### Ler no celular zera as não lidas (23/10/2026, versão 2026.10.23.1)

- Com a confirmação de leitura ligada, o celular avisa os outros aparelhos com
  um recibo de leitura comum (tipo `READ`) cujo `MessageSource.IsFromMe` é
  verdadeiro, não com `READ_SELF`. `_ao_recibo` descartava esse recibo. Agora
  `READ` e `PLAYED` com `IsFromMe` valem como "li" e "ouvi no celular".
  Descoberto no registro bruto da ponte do WinZapp (36 recibos `read` com o
  próprio identificador como participante).
- **Verificado ao vivo pelo responsável (23/10/2026):** "aurora_social marcou como
  lida" depois da correção. O aviso só chega com o aparelho conectado.

### Trancar e destrancar só pelo celular (23/10/2026, versão 2026.10.23.1)

- **Decisão do responsável:** trancar e destrancar é coisa sensível para fazer
  no computador, então só vale pelo celular, no Aurora Social e no WinZapp. No
  Aurora Social a tranca só local "não faz sentido" e saiu: o comando de menu, o
  atalho, a opção da seleção em massa, o item do menu de contexto e
  `Janela._trancar_conversa`. Continua tudo que mostra o que o celular trancou:
  o tipo Trancadas, o código secreto e o aviso `ChatLockEv`
  (celular → Aurora Social, conferido: trancar e destrancar no celular chegam).
  A tranca local de versões anteriores (`trancadas_locais`) é esvaziada ao
  carregar a lista.
- No WinZapp o cofre que o Gabriel fez fica como está (tranca local).
- Descartado: avisar o celular a partir do Aurora Social. O WhatsApp guarda a tranca
  com o código secreto do celular e o aviso `lock` não tem versão conhecida.

### Estado do app sincronizado de tempos em tempos (23/10/2026, versão 2026.10.23.1)

- Pedido do responsável: "melhor sincronizado com algum atraso do que não
  sincronizar". O Aurora Social busca no WhatsApp, a cada 90 s, as coleções
  `regular_low` e `regular_high` (arquivar, fixar, silenciar, favoritar,
  trancar, ler, apagar mensagem); repara sozinho a coleção que sai de
  sincronia e, se o celular não mandar a cópia (o iPhone só manda com o
  WhatsApp aberto na tela), repete o pedido a cada 180 s por cerca de uma hora.
  A ponte do WinZapp busca a cada 60 s e a cada pedido da lista de conversas.
- **Verificado ao vivo pelo responsável (23/10/2026):** com o WhatsApp aberto
  no celular, a conversa arquivada lá se arquivou no Aurora Social; desarquivar no
  Aurora Social chegou ao celular; reproduzir uma voz no celular apareceu como
  ouvida "nos dois apps" (Aurora Social e WinZapp). Áudio ouvido não está no estado
  do app: chega como recibo ao vivo (o servidor entrega os acumulados ao
  reconectar), por isso não entra na busca periódica.

### IA para redigir, resumir e corrigir (23/10/2026, versão 2026.10.23.1)

- Pedido do responsável como último tema do dia, com a regra de que o que levasse muito tempo ficaria para a próxima versão. Feito o núcleo: corrigir e redigir na caixa, resumir mensagem e conversa. Reaproveita provedores, chaves, ordem e modelos da IA de mídia, como tarefa nova. Decisões: redigir nunca envia (só rascunho na caixa, Control Z volta); consentimento de texto separado do de mídia; o texto da conversa é tratado como dado (não como instrução ao modelo).
- Mesmo dia, segunda rodada a pedido do responsável: tom (opção `ia_tom` e item para escolher na hora), tradução (caixa e mensagem, seis idiomas) e resumo das não lidas, este só disparado manualmente.
- **Não feito / a decidir:** resumo automático, mais idiomas, ligar a redação ao atalho de enviar. **Não verificado com provedor real nem ao vivo.**

### Digitar numa lista (23/10/2026, versão 2026.10.23.1)

- Pedido do responsável: manter o pulo por inicial e permitir, por opção, ir direto ao campo de texto vizinho (caixa de mensagem; busca de conversas). Padrão: pular. **Não verificado ao vivo:** o EVT_CHAR de ListBox/ListCtrl no Windows e o foco com o leitor de tela.

### Dispositivos de som (23/10/2026, versão 2026.10.23.1)

- Pedido do responsável: um slot de atalho para definir o dispositivo de som.
  Escopo escolhido por ele: tudo (tocar, gravar e chamadas). Uma janela única,
  "Dispositivos de som", com Saída de som e Microfone, "Padrão do Windows"
  primeiro; o item de Mídias nasce sem combinação de teclas.
- A escolha usa as mesmas chaves das chamadas (`chamada_microfone`,
  `chamada_saida`) para ter uma só fonte. Nomes são comparados por prefixo
  porque a API de som padrão do Windows corta os nomes; dispositivo que sumiu
  cai no padrão em silêncio. O som do computador captura a saída escolhida.
- **Não verificado ao vivo:** ouvir um áudio, gravar e ligar com outro
  dispositivo; só os testes automáticos (sounddevice falso) e a listagem real
  da máquina (um microfone, uma saída).

### Gravar o som do computador com o microfone (23/10/2026, versão 2026.10.23.1)

- Pedido de usuários, esclarecido pelo responsável: a gravação do computador
  deve poder levar também o microfone. Janela "Gravar o som do computador"
  com a caixa "Gravar também o microfone" (padrão ligado, opção em
  Configurações, Mídias), ligável e desligável durante a gravação; atalho novo
  `gravar_som_mic` (Ctrl+Shift+B) para a gravação rápida dos dois. O
  Ctrl+Shift+S continua só com o som. Sem microfone: grava só o som e avisa.
- **Verificado ao vivo pelo responsável (23/10/2026):** gravação do som do
  computador com o microfone, pela janela e pelo atalho Control Shift B:
  "tudo uma maravilha".

### "Não avisar mais nesta versão" (23/10/2026, versão 2026.10.23.1)

- Pedido do responsável: depois do Não na janela de versão nova, uma pergunta
  separada, em vez de uma caixa de verificação na janela; a janela continua
  como era. Os botões da pergunta têm frases próprias (não "Sim" e "Não", que
  confundiam): "Não me avise mais sobre essa versão" (não avisa mais dessa
  versão ao abrir, só quando sair outra) e "Talvez mais tarde", o padrão (avisa
  de novo na próxima abertura). O aviso automático deixou de
  ser "uma vez por versão": passa a ser a cada abertura, até atualizar ou
  responder Sim. Guarda `atualizacao_ignorada` (a versão).
- Primeira versão, com uma caixa de verificação na janela, foi testada ao vivo
  com um lançador que finge a versão 2099.1.1.0 e depois trocada pela pergunta,
  como o responsável queria. **A pergunta ainda não foi vista ao vivo.**

### Banco de dados corrompido e recuperado (23/10/2026)

- Ao abrir uma cópia de teste, o Aurora Social não iniciou: `database disk image is
  malformed` em `aurora_social.db` (páginas referenciadas duas vezes, linhas fora
  de ordem). Causa não provada; havia dois processos do Aurora Social abertos ao
  mesmo tempo mais cedo e registros de quedas anteriores.
- Recuperado lendo as linhas legíveis para um banco novo (integridade `ok`):
  106.584 mensagens (o índice do banco ruim dizia 109.152), 354 conversas (58
  linhas de conversa recriadas a partir das mensagens, com o nome vindo dos
  contatos), todos os recibos, contatos, status e apagadas; índice de mídias
  2.002 de 2.179. Trocado com o consentimento do responsável. Cópias do
  original ficam em `%APPDATA%\Aurora Social`: `aurora_social.db.corrompido-20261023` e
  `aurora_social.db.antes-da-troca` (podem ser apagadas depois de alguns dias).

## Chamadas de voz do WhatsApp: fase 0 (21/10/2026)

- Experimento em `experimentos/10-chamada-whatsapp-meowcaller/` (Go, meowcaller sobre o hypermeow) com a ponte de voz em Python (`experimentos/chamada_whatsapp.py`, microfone e alto-falante por socket local). Ainda fora do app.
- **Verificado ao vivo pelo responsável (21/10/2026, 20:38):** ligação de saída de 60 s para um celular, atendida e com "voz boa nos dois lados". Codec MLow, memória do Go entre 11 e 21 MB. Houve 111 quedas de som no resumo (concentradas no meio e no fim da chamada): a investigar.
- **Verificado ao vivo pelo responsável (21/10/2026, 21:12), com o whatsmeow do neonize:** o meowcaller, copiado com o import do hypermeow trocado por `go.mau.fi/whatsmeow` (pin `35ae40906e74`, o mesmo da DLL do neonize), compila (build, vet e testes) e fez uma ligação de saída de 50 s com "voz boa nos dois lados" (837 quadros enviados, 658 recebidos, memória do Go 15 a 25 MB). Não é preciso trocar de motor de conexão. Requisito do responsável: um único pareamento para mensagens e chamadas, então a integração será na própria DLL.
- **Verificado ao vivo pelo responsável (21/10/2026, à noite), no Aurora Social do código:** chamada de voz **feita** pelo app, com a opção "Chamadas de voz do WhatsApp (experimental)" ligada e a DLL com o meowcaller dentro (um só login), "com sucesso e qualidade". Também visto: **atender** uma chamada recebida (boa qualidade) e **recusar** (a pessoa viu "recusado"; antes da correção da DLL, que passou a usar `Reject` no lugar de `Hangup` para chamada de entrada ainda tocando, a chamada seguia tocando nos dois lados). O celular da conta seguiu tocando depois de recusar no Aurora Social, o que o responsável diz acontecer às vezes até no WhatsApp oficial: observar. Também visto: **silenciar** o microfone. Com a DLL reconstruída (a mesma das chamadas), **arquivar uma conversa no celular chegou ao vivo** ao Aurora Social. **Trancar** uma conversa no celular também chegou ao vivo; destrancar pelo Aurora Social não destrancou no celular (não se sabe se antes destrancava; o responsável aceitou assim). Não verificado no app: trocar microfone ou saída no meio (o responsável só tem um de cada, só há teste automático); trocar microfone ou saída no meio; chamada longa; vídeo e grupos.
- **Não verificado:** receber chamada, vídeo, grupos, chamada longa, o reaproveitamento do mesmo cliente da DLL (o teste usou um cliente whatsmeow próprio, com sessão separada) e a troca automática de código de pareamento quando digitado errado.

## Corretor ortográfico (22/10/2026)

- F7 na caixa de digitar (menu Mensagens): verificador do próprio Windows por ctypes, sem dependência nova; janela com palavra, frase, "Trocar por", sugestões e botões Trocar, Trocar todas, Ignorar, Ignorar todas e Adicionar ao dicionário (dicionário pessoal do Windows). Opções na categoria Escrita: idioma do corretor e aviso ao enviar (desligado por padrão).
- **Verificado ao vivo pelo responsável (22/10/2026):** ele usou o corretor no Aurora Social do código e disse que gostou da função. Testado só em português do Brasil. Testado com o NVDA, sem dificuldade em nenhuma das telas. Também testado o aviso de ortografia incorreta ao enviar. Não foram testados os outros idiomas.

- **Enter da caixa (22/10/2026):** a caixa passou a ter `TE_PROCESS_ENTER` e envia pelo `EVT_TEXT_ENTER`, como o WinZapp (o Enter chega ao controle e o leitor de tela fecha a última palavra). Sai a opção experimental `enter_chega_ao_leitor`. **Verificado ao vivo pelo responsável (22/10/2026):** parou de falar a última palavra colada com a primeira da mensagem seguinte. Foi o envio comum de mensagem, que era o principal. Shift+Enter, a edição (F2) e a resposta de status ficam só com teste automático.

## Enquetes (22/10/2026)

- Ver, votar e criar enquetes no WhatsApp e no Telegram (dados em `extras["enquete"]` da mensagem; janelas `interface/enquete.py` e `interface/nova_enquete.py`).
- **Verificado ao vivo pelo responsável (22/10/2026), no WhatsApp:** criou uma enquete pelo Aurora Social, outras pessoas votaram e os resultados atualizaram na enquete criada por ele (depois de consertar o `decrypt_poll_vote` do neonize 0.5.2, que dava TypeError); um voto dado **com o Aurora Social fechado** chegou quando ele abriu. Entrou também com outra conta no Aurora Social e a enquete chegou e funcionou como enquete recebida. No Telegram só tentou criar. Não verificado: votar e ver quem votou no Telegram.

- **Envio de áudio que não é gravação direta (22/10/2026, corrigido em 23/10/2026):** encaminhar uma voz e colar um `.ogg` apareciam como enviados e nunca chegavam. O log mostrava `audio enviado` com o tipo `audio/ogg` sem `codecs=opus`; agora o Ogg com Opus vai como áudio comum com `audio/ogg; codecs=opus`, Ogg Vorbis vai como documento e encaminhar uma voz que não é Ogg/Opus segue como arquivo. **Verificado ao vivo pelo responsável (23/10/2026):** "me parece que o envio e o encaminhamento de áudio funcionou". Não se sabe quais casos ele testou além de encaminhar e colar; não verificado: Ogg Vorbis, M4A e MP3 como áudio comum.

- **Verificado ao vivo pelo responsável (23/10/2026):** navegou pelo menu reorganizado (Novo, Ir para, Ferramentas) e pela janela de configurações nova (Interface, Mensagens e o botão Conteúdo falado), sem relatar problema. O arquivo de áudio que não chegava em 22/10 foi reenviado e **chegou ao destino como áudio**. Outros formatos (Ogg Vorbis, M4A, MP3) ele só vai testar numa oportunidade ou se um usuário relatar. **Não verificado:** criar grupo, canal e comunidade (WhatsApp e Telegram), tópicos de grupo do Telegram, Nova chamada, Novo contato e as credenciais do Telegram embutidas no executável (ainda não empacotado).

- **Formulário de relatos (23/10/2026):** `site/relatar.html` envia para o Worker `aurora_social-relatos` (pasta `relatos/`, KV, relatos guardados 90 dias, leitura em `/admin` com senha, aviso por notificação do ntfy). **Verificado ao vivo pelo responsável (23/10/2026):** um relato de teste mandado direto ao Worker apareceu na lista do `/admin` e a notificação chegou ao celular. A página foi publicada (PR #25) e o envio por ela, com um log anexado, chegou ao Worker (visto por mim com um relato de teste, depois apagado); o responsável confirmou em 23/10/2026 que "tudo funcionou na página de relatos". O endereço do `/admin` com a senha ficou guardado por ele fora da pasta do projeto.

## Versão 2026.10.28.0 (28/10/2026): relatos de usuários, listas escolhíveis, emojis e ícone

- **Pedidos do responsável:** lista de mensagens escolhível no lugar do estilo "Como cada mensagem é lida" (`lista_mensagens`; quem tinha o estilo 2 ou 3 é migrado), backup e restauração por categoria (configurações, atalhos e sons), ícone do app (teclado com fone de ouvido), foto do contato e "Descrever a foto" (WhatsApp e Telegram), item de Ajuda para o grupo de suporte do WhatsApp, tons de pele com as setas (como no WinZapp), busca de emojis por sinônimos (CLDR em português, Unicode-3.0), prioridade acima do normal ao abrir (opção, ligada), quatro pacotes de sons, provedor de IA Mistral, rótulos na busca por critérios, menu "Buscar mensagens que faltam no celular".
- **Decisões:** sem cores por remetente nem miniaturas nas listas (o `ListBox` não aceita e desenhar à mão arriscaria o leitor de tela); as fotos de perfil ficam numa pasta temporária apagada ao abrir e ao fechar, e a documentação diz que só aparece a foto que a conta já vê. Decisão em aberto: tirar o "Ver a foto" do WhatsApp e manter só a descrição. Nenhum instalador avulso: Nuno (ARM), Lucas (acento no nome de usuário), Valmir (chamada sem som) e José Gabriel (queda ao abrir) esperam esta versão.
- **Relatos tratados:** Lucas (libmagic com caminho acentuado; 429 nos nomes de grupo), Nuno (ordem de importação do neonize no Windows ARM), Valmir (ligar de volta quando a chamada recebida fica sem som, opção `chamada_retornar_sem_audio`), José Gabriel (queda ao abrir: `GetPNFromLID` chamado antes de a conexão registrar o cliente no Go; agora `_pn_do_lid` e `_lid_do_pn` só perguntam conectado), Fátima (som que some no meio de uma chamada recebida: causa não achada, a DLL ganhou só diagnóstico, `docs/neonize/mc-whatsmeow-diagnostico-srtp.diff`).
- **Sem teste ao vivo:** quase tudo acima (só testes automáticos, 1116 passando): janelas novas com o NVDA, foto e descrição de contato, entrada no grupo de suporte, tons de pele, busca por sinônimos, prioridade na abertura, correção da queda do José Gabriel, ligar de volta e a busca de mensagens que faltam. Quem relatar o som que some no meio da chamada deve mandar o `aurora_social.log` (linhas `unprotect: diagnostico` e `controle da chamada recebido`).
- **Pacote `emoji` 2.16.0:** tem os mesmos 3.963 emojis completos do `emoji-test.txt` do Unicode 18.0 (30/04/2026); nada faltava.
- **Cuidado com o ambiente:** o Claude desktop vê um `AppData\Roaming` virtualizado (ver a memória "AppData virtualizado pelo Claude"): o `aurora_social.db` e o `config.json` que ele lê ali são cópias velhas, não os do usuário.

## Pós-release 26.1 (27/10/2026): contatos ao abrir e grupos nas listas

- **Pedido do responsável, a partir de relatos:** muita gente questiona que os contatos não aparecem com o nome de perfil ou o nome salvo. Decisão: o botão "Trazer das contas" vira a caixa "Obter os contatos das contas ao abrir o Aurora Social", **marcada por padrão**; quem não quiser sincronizar desmarca. Implementado (opção `trazer_contatos_ao_abrir`, na janela Contatos e em Configurações, Interface).
- **Pedido do responsável:** ao encaminhar não aparecem os grupos de destino, e o mesmo na janela de Nova mensagem. Ideia dele: "escolher das conversas e/ou dos contatos". Implementado como caixa Mostrar (contatos, conversas e grupos / só contatos / só conversas / só grupos) nas duas janelas, mais a lista dos grupos de que a conta participa, mesmo sem conversa guardada. A causa exata dos grupos faltando não foi confirmada num caso real; esta é a explicação pelo código. **Nada visto no app real.**

## Versão 2026.10.26.1 (26/10/2026): botão de entrar para canais, favoritas nos detalhes e filtro de favoritas

- **Pedido do responsável (26/10/2026), três itens.** (1) Botão para entrar em grupo, comunidade ou canal quando a mensagem traz link de convite: o que faltava era o canal do WhatsApp (`whatsapp.com/channel/`); grupo e comunidade já passavam por `chat.whatsapp.com` e o Telegram já tinha convite e `t.me/nome`. (2) Botão "Mensagens favoritas" nos detalhes da conversa. (3) Tipo de conversa "Com mensagens favoritas". Tudo coberto por testes; **nada visto no app real** (seguir canal por link e a lista de favoritas aguardam teste dele).
- **Confirmado pelo responsável (26/10/2026):** segundo plano na barra de tarefas sem aparecer no Alt+Tab (estilo de janela de ferramenta + `ITaskbarList.AddTab`, `interface/segundo_plano.py`), com a volta pelo atalho global. O botão de entrar no grupo para convite só na prévia também apareceu.
- **Gravar pelo atalho sem anúncio falado (pedido, 26/10/2026):** começar a gravar só toca o bipe; fica falado o aviso de falta de microfone, a pausa, o parar e o descartar.
- **Confirmado pelo responsável (26/10/2026):** a opção "o cursor acompanha o áudio que toca" (`seq_acompanhar`, desligada por padrão) e a gravação pelo atalho sem falar "Gravando".
- **Confirmado pelo responsável (26/10/2026):** o botão "Mensagens favoritas" nos detalhes da conversa e o tipo "Com mensagens favoritas".
- **Sem teste ao vivo (decisão do responsável, 26/10/2026):** seguir canal do WhatsApp por link e o link de convite fora dos botões de Tab (continua copiável pelo menu). Só há testes automáticos.
- **Decisão:** o filtro de favoritas consulta o banco (`conversas_com_favoritas`) só quando o tipo está ativo, em vez de guardar um campo novo na conversa; evita mudar o esquema e acompanha as marcas feitas pelo celular na próxima vez que a lista é refeita.


- **Pós-release 26.1, relato 1 (27/10/2026): chamada recebida atendida pelo atalho global, "alguma das partes não se escutaram".** Lido o `aurora_social.log` do usuário (versão 26.1). Única chamada recebida do WhatsApp no log: tocou às 09:34:24, atendida 4 s depois (atalho), `microfone aberto` e `alto-falante aberto` sem erro, 228 quadros do microfone enviados, **0 quadros vindos do outro lado**, 0 tocados; quem ligou desistiu aos 18 s (`encerrada cancelada`). Não aparece nenhum `first authenticated peer SRTCP`, `first RTP` nem `unprotect: authentication failed`: do relay não chegou pacote nenhum, ao contrário da chamada de saída logo depois (09:34:56), que recebeu o primeiro RTP em 6 s e correu bem por 10 min. O atalho e o botão Atender chamam o mesmo `_atender_chamada`, então o atalho não é a causa pelo código; o caso repete o de 25/10 (entrada sem pacote do relay) e a hipótese de som preso fora da janela fica descartada (o som abriu). **Em aberto:** causa na DLL/relay da chamada recebida. Próximo passo: pedir que o usuário atenda também pelo botão da janela para comparar, e reconstruir a DLL registrando a resposta ao STUN allocate. O log não tem `relay silent after allocate`, ou seja, o relay respondeu ao allocate; faltou a mídia do outro lado. Esclarecido pelo responsável: o atalho só indica que a chamada foi atendida de fora da janela. Feito: (1) `_atender_chamada` registra se a janela está visível, minimizada e ativa; (2) DLL das chamadas reconstruída (`neonize-build\saida\chamadas`, backup da anterior em `Backup
eonize-0.5.2-chamadas-antes-do-relay-rx`, diff em `docs/neonize/mc-whatsmeow-relay-rx-log.diff`) com `relay rx count` a cada 5 s (pacotes vindos do relay, 40 s). **A DLL ainda não foi copiada para o venv nem empacotada; não visto no app real.**

- **Pós-release 26.1, relato 2 (27/10/2026): não conseguem chamar o Aurora Social de volta pelo atalho global quando está em segundo plano (Alt+F4 com a opção ligada).** Dois usuários: o atalho (ex.: Ctrl+Alt+L) não abre; só a barra de tarefas ou o atalho da área de trabalho. O atalho da área de trabalho passa pelo mesmo `_mostrar_da_bandeja`, então a restauração funciona. **Não reproduzido:** com o wx real do venv, `RegisterHotKey` com os ids de `wx.NewIdRef` (negativos) registra, a tecla chega em `_ao_atalho_global` com a janela minimizada e fora do Alt+Tab, também com Ctrl esquerdo + Alt direito (AltGr), e a janela volta. Achado à parte, real: a janela de escolher o atalho recebia `self.fala` (objeto, não função) e dava `'Fala' object is not callable` a cada tecla (visto no log da 26.0): a combinação era guardada, mas a pessoa não ouvia qual tecla foi gravada. Corrigido. Acrescentado ao log: `atalho global X registrado` ao ligar e `atalho global apertado (...)` com janela visível/minimizada ao apertar. **Causa do relato ainda não confirmada**; pedir o `aurora_social.log` de quem falhar: se não houver "registrado", a combinação não foi guardada/aplicada ou outro programa a usa; se houver "registrado" mas não "apertado", o Windows não entrega a tecla (outro programa, AltGr/layout). Não visto no app real.
- **Pós-release 26.1, relato 3 (27/10/2026): Aurora Social não abre ou fecha em menos de 1 s depois de reiniciar o PC (mesmo usuário nas versões portátil e instalada).** Logs lidos: as aberturas das 10:31 e 11:12 terminam logo depois do aviso do `ffmpeg` que o neonize escreve ao ser carregado, ao conectar o WhatsApp já pareado; sem `encerrado normalmente`, sem erro e sem nada no `falha-nativa.log`. A primeira abertura (22:04 de 26/10, pareamento) funcionou até as 00:25. O usuário diz que não encerrou o processo à força. **Confirmado pelo usuário:** apagar a pasta `%APPDATA%\Aurora Social` (config, banco e sessão do WhatsApp) fez o programa funcionar. Logo a causa está nos dados guardados (provável: sessão do WhatsApp ou `aurora_social.db`), não no executável; nada indica qual arquivo. Os logs e os dados foram perdidos com a pasta. Acrescentado, sem causa confirmada: etapas e ambiente da abertura no log, hora do último sinal na marca `sessao-aberta`, saída de erro nativa redirecionada para `falha-nativa.log` e `GOTRACEBACK=all`, caixa de erro se a janela não montar. Executável de teste gerado em `lancamento/` e mandado só a ele (sem lançamento). Se voltar a ocorrer em alguém, guardar a pasta de dados antes de apagar.
## Versão 2026.10.26.0 (26/10/2026): atalhos de chamada, foco na conta e autor do contato

- **Eco nas chamadas (pedido, 26/10/2026).** Fiz o que o WinZapp fez (WebRTC AEC3 pelo pacote `livekit`) em vez de escrever um cancelador próprio: lá um cancelador feito à mão tirava só 5 a 11 dB e foi trocado pelo AEC3 (~32 a 70 dB). Reescrevi o módulo para o nosso fluxo (16 kHz, sem reamostrar) e incluí a medida de atraso para retorno de mesa de som. Custo: uns 25 MB a mais no executável (a `livekit_ffi.dll`) e uma dependência. Ligado por padrão, com duas opções (eco e ruído). O que falta: ouvir uma chamada real com alto-falante e, principalmente, com retorno de mesa de som; empacotar e conferir que a DLL do livekit entrou no `.exe`.
- **Atalhos globais de atender e recusar (pedido do responsável).** Funções `atender_global` e `recusar_global` no registro de atalhos, na categoria Chamadas e sem tecla de fábrica, ligadas por `RegisterHotKey` como o "Chamar o Aurora Social". Atender só age com chamada tocando. Pedido do responsável depois: a mesma tecla de recusar também desliga a chamada em andamento (um slot só, `recusar_global`). Opção em `config.OPCOES` não foi criada: a escolha da tecla já mora na janela de Atalhos.
- **Nova mensagem com foco na conta (pedido).** Com mais de uma conta, o foco inicial vai para "Pela conta"; com uma só, segue no campo Para.
- **Enter toca o áudio em silêncio (pedido, 26/10/2026).** O config.json do responsável tem `falar_quem_toca: true` (valor antigo, quando o padrão era ligado), por isso ele ouvia quem, duração e velocidade. Não mexi no arquivo dele (o app pode estar aberto); com a opção desmarcada agora não há fala nenhuma ao começar, nem "Tocando" nem a velocidade. Não visto ao vivo.
- **Manter mensagens apagadas pelo remetente (pedido, 26/10/2026).** Opção `manter_apagadas`, desligada por padrão porque o comportamento atual (apagar o conteúdo e a mídia) foi uma correção pedida antes para o áudio. Ligada, nada é descartado: só se marca `apagada_pelo_autor`, que é um extra novo e separado de `apagada`, para as travas de abrir/encaminhar/copiar não dispararem. Só vale daqui para frente. No Telegram não dá para distinguir quem apagou, então tudo que é de outra pessoa fica. Pergunta em aberto para o responsável: se quiser, o aviso falado "Fulano apagou uma mensagem" pode dizer também que ela foi mantida.
- **Ocultar contatos duplicados (pedido, 25/10/2026).** Só esconde na exibição (Contatos e escolha em Nova mensagem/chamada); o banco fica como está, então desmarcar traz tudo de volta. Critério conservador de propósito: mesmo telefone, ou mesmo nome quando a cópia não tem telefone; nome igual com telefones diferentes não é fundido. Pedido seguinte: na janela Contatos o critério vale entre contas (mesma pessoa em WhatsApp e Telegram, ou em duas contas do WhatsApp, aparece uma vez); limitação: Editar e Remover agem na cópia que ficou, as outras mantêm o nome antigo até serem editadas com a caixa desmarcada. Liguei por padrão por ser só visual. Não vi o que a lista dele mostra de repetido: se sobrar duplicata, o jeito é ver `Depurar conversa`/o banco e ajustar o critério.
- **Contato salvo e autores diferentes (relato).** Causa achada no código, não vista no app real: o autor de mensagem de conversa privada é gravado na chegada (nome de perfil, ou o telefone se a conversa ainda não tinha nome) e só o fluxo de grupo (`_salvar_autor`) o reescrevia ao salvar contato. Escolhi alinhar tudo ao nome da conversa (que já prefere o contato salvo) em vez de mudar só a exibição, para o arquivo salvo e a exportação também ficarem iguais; o alinhamento acontece ao abrir a conversa, e por isso as mensagens antigas se consertam sozinhas. Quando a conversa só tem telefone, nada é apagado. Ponto aberto: contato salvo sob um id que não é o da conversa (por exemplo só o LID) continua sem ser achado por `nome_de_contato`; só vale investigar se o relato voltar com a conversa já nomeada.
- **Confirmado pelo responsável (25/10/2026):** o nome do contato salvo já aparece nas mensagens dentro da conversa.
- **Não verificado ao vivo:** os atalhos globais no Windows (conflito com outro programa, tecla com Ctrl Alt), o foco do leitor de tela na janela de Nova mensagem e o alinhamento em uma conversa real.

## Versão 2026.10.25.1 (25/10/2026): chamadas, banco de sessão e limpar a conversa

- **Banco de sessão travando (25/10/2026):** o outro lado relatou nova falha de ligar ("failed to store session ... database is locked"). Reproduzi com o mesmo driver e a regra de abrir (`_foreign_keys=on`): 1177 falhas em 1800 transações concorrentes; com WAL, espera de 30 s e `_txlock=immediate`, 0 falhas. Aplicado na DLL (todas as contas WhatsApp usam esse banco). **Risco a observar:** WAL não funciona em pasta de rede; quem usar a pasta de dados num disco de rede pode ter problemas. Não verificado ao vivo.

- **Segundo log (do outro lado, 21:49 a 21:59 dele) e o log do responsável.** Os dois lados casam pelo `call_id`. Entre dois Aurora Social o `<accept>` nunca sai, porque o meowcaller só aceita depois do `<mute_v2>` de quem liga e ele não o envia ao ligar. Sem o aceite: quem ligou segue "chamando", a chave de mídia fica a do aparelho principal (`peer SRTCP failed authentication`) e o microfone dele nunca abre (`quadros do microfone=0`; os quadros que o outro lado recebeu eram silêncio de preenchimento). Decisão: aceitar 2 s depois do Atender se o `<mute_v2>` não veio (patch no meowcaller local). **Pendente:** o caso original dos relatos é Aurora Social ligando para um celular que atende; ainda não há log disso. Teste pedido: ligar para o responsável e ele atender no celular, não no Aurora Social, e ver se aparece `sinal: ACEITE`.

- **Primeiro log real (25/10, 21:15 a 21:26, versão 25.1 de teste, instalada em D:\Aurora Social).** (1) A espera de 20 s que eu pus cortava a chamada de saída ainda tocando: erro meu, corrigido (ver CHANGELOG); esse instalador de teste deve ser descartado. (2) Na saída, o relay conectou, o Aurora Social enviou áudio (332 quadros) e chegou um pacote do relay ("relay is bridging the peer's media"), mas o meowcaller disse "audio RTP did not match an authenticated active participant" e "peer SRTCP failed authentication" para o ssrc do outro lado, e os pré-aceites vieram de dois aparelhos da pessoa (`:66` e o principal). Nunca apareceu "peer accepted outgoing call" (o aceite): ou a pessoa não atendeu a tempo, ou o aceite não chegou ao meowcaller; o novo registro de sinais responde isso. (3) Na entrada (atendida 26,8 s depois de tocar), a mídia subiu e o Aurora Social enviou áudio, mas nenhum pacote do outro lado chegou em 20 s. (4) Problema à parte, grave no mesmo log: dezenas de `database is locked` do banco de sessão do WhatsApp (a conta tinha acabado de ser pareada e sincronizava o histórico). Três tentativas de ligar falharam em 8 a 18 s por isso (`encrypt callKey ... database is locked`) e várias mensagens não foram decifradas. Nos meus logs de três dias não há nenhuma. A DLL abre o banco só com `_foreign_keys=on` (sem `_busy_timeout` maior nem WAL). Proposta, ainda não aplicada: `_journal_mode=WAL&_busy_timeout=30000`; o banco de sessão vive em `sessoes/`, e o backup do Aurora Social já ignora `-wal`/`-shm`.

- **Limpar a conversa nos detalhes (25/10/2026):** pedido do responsável para a próxima release. Botão "Limpar a conversa..." em todos os detalhes de conversa, abrindo a janela de limpeza já presa àquela conversa (sem os campos Conta e Conversa), com as opções que a limpeza geral tem. Sem confirmação extra além do total. **Não visto no app real.**

- Relato de dois usuários com a 2026.10.25.0: ligando **do Aurora Social**, a pessoa atende e o celular dela conta os segundos, mas o Aurora Social continua "chamando" e ninguém se ouve; ligando **do celular para o Aurora Social** funciona (um deles viu funcionar uma vez, e a chamada do Aurora Social feita com a do celular em curso também). Isso difere do teste do responsável de 21/10, em que a chamada de saída funcionou. Leitura do código: a chamada só vira "ativa" quando o primeiro RTP do relay é decodificado; a aceitação só leva a `Connecting`. Então a sinalização funciona e o som do relay não chega (ou não decodifica). Hipóteses não confirmadas: UDP do relay barrado pela rede ou pelo firewall do Windows (o executável instalado pergunta ao firewall na primeira vez; "Cancelar" cria regra de bloqueio), ou a chave de mídia indo para outro aparelho da pessoa chamada (`rekeyed media to answering device`). Decisão: mostrar Conectando, abrir o som cedo, encerrar com explicação em 20 s, e registrar as fases. Próximo passo, se persistir: reconstruir a DLL ligando o log do meowcaller (`WithLogger`) para ler `peer accepted`, `rekeyed` e `first RTP`. Pedir aos usuários: firewall liberado para o Aurora Social e o `aurora_social.log` da chamada. **Não verificado ao vivo.** Em seguida o responsável pediu a DLL com log: o log do meowcaller passou a sair no `aurora_social.log` (WARN, prefixo `chamadas:`), com as fases, o primeiro RTP, os contadores de quadros a cada 5 s e o fim da chamada. DLL em `neonize-build\saida\chamadas` (backup da anterior em `Backup
eonize-0.5.2-chamadas-antes-do-log`). Quem rodar o Aurora Social pelo código precisa copiar a DLL para o venv com o programa fechado.

## Versão 2026.10.25.0 (25/10/2026): relatos de usuários (menções, segundo plano, grupos, lista de conversas, chamadas)

- Relato do responsável: ao apagar a conversa de um grupo e escolher apagar também no celular, a pessoa sai do grupo. O código só manda o `deleteChat` (não chama `leave_group`); quem tira a conta do grupo é o celular. Decisão: manter a opção e avisar com um segundo diálogo ao tocar em "Apagar aqui e no celular" num grupo ("fará você sair do grupo", Não é o padrão). Alternativa não adotada: não oferecer apagar no celular para grupos, deixando só "Sair do grupo e apagar da lista". **Não verificado ao vivo.** Ainda não publicado: vai junto na próxima release depois da 2026.10.24.2.

- **Reações na lista de conversas (25/10/2026):** pedido do responsável: acrescentar "reações às minhas mensagens" aos itens da lista de conversas. Virou o quinto item (`reacoes`), desligado por padrão. Mostra a contagem de reações novas recebidas desde que a conversa foi aberta; a contagem só vive na sessão (não é guardada). Valor guardado antigo recebe o item desligado. Pedido em seguida: dizer quem reagiu. Virou o sexto item (`quem_reagiu`), também desligado, separado da contagem para cada pessoa escolher. **Não verificado ao vivo.**

- **Chamada atendida fora da janela (25/10/2026):** relato de que, atendida com o Aurora Social fora da janela da conversa, as pessoas não se escutavam. Lendo o código, o som não depende da janela (threads próprias, sem wx), então a causa provável é o Windows tratando o processo como "de fundo" (eficiência/EcoQoS, relógio fino ignorado com janela minimizada ou escondida) ou uma falha silenciosa do som (dispositivo que não abre ou um erro passageiro encerrava a thread e a chamada seguia muda). **Não reproduzido nem confirmado**; a correção cobre as duas hipóteses (ver CHANGELOG) e deixa o log mais informativo. Se o relato continuar, pedir o `aurora_social.log` da chamada: as linhas "microfone aberto", "alto-falante aberto" e "quadros enviados/tocados" dizem de que lado o som parou. Ainda não usado: a janela da chamada ao atender usa os dispositivos guardados em Configurações, não os que a caixa mostra.

- **Áudio apagado pelo autor ainda tocava (25/10/2026):** relato de usuário no WhatsApp, testado por ele em mais de uma mensagem. Confirmado no código: o `REVOKE` só marcava `apagada` e limpava o texto; o arquivo ficava e só o menu de contexto checava a marca. Decisão: a mensagem fica na lista como "apagada" (como já era), a mídia baixada é apagada do disco e nenhuma ação abre mais mídia de mensagem apagada. Não apaguei retroativamente os arquivos de mensagens apagadas antes (pode ser feito num passo de limpeza se pedirem). **Não visto no app real**; só teste automático.

## Versão 2026.10.24.2 (24/10/2026): canal do Telegram e selo de IA

- Relato recebido: mensagens enviadas pelo Aurora Social chegavam ao destinatário com o selo "IA" e botões de positivo e negativo, também em WhatsApp sem ser Business (captura de tela de um iPhone). Causa: o neonize acrescenta `<bot biz_bot="1"/>` a toda mensagem de conversa privada. Correção: `NEONIZE_BOT_TAG=off` antes de criar o cliente. **Não verificado ao vivo:** só teste automático (a variável fica em `off`); a versão sai justamente para o responsável reunir mais relatos. Se o selo continuar, o próximo passo é tirar o nó na DLL.
- Relato do responsável: "Deixar de seguir" um canal do Telegram dizia "essa conta não gerencia canais por aqui". O `ProvedorTelegram` não tinha `administrar_canal` (só o WhatsApp tinha); Silenciar o canal tinha o mesmo defeito. Corrigido, e depois de deixar de seguir o Aurora Social pergunta se mantém o canal na lista (padrão) ou apaga a conversa e as mensagens locais, a pedido dele.
- **Verificado ao vivo pelo responsável (24/10/2026):** "funcionou" (deixar de seguir um canal do Telegram, rodando a `main` pelo `iniciar-aurora_social.bat`). Não detalhou a pergunta de manter ou apagar nem o Silenciar; esses dois não foram confirmados.

## Versão 2026.10.24.1 (24/10/2026): ferramentas de grupo do WhatsApp

- Pedido do responsável: o que o WinZapp tem em grupos e o Aurora Social não tem, feito em paralelo ("se foi possível para o Aurora Social deve ser possível para o WinZapp"). Auditoria primeiro: o Aurora Social já tinha detalhes, membros, promover/rebaixar/remover/adicionar por telefone, nome, descrição, só administradores enviam/editam, link (numa caixa de mensagem), sair, grupos em comum, criar grupo/comunidade e entrar pelo botão da mensagem. Faltavam: pedidos de entrada (listar, aprovar, recusar), foto do grupo (ver e trocar), convite com QR Code, entrar por link digitado e adicionar uma pessoa a um grupo pela conversa dela. Todos feitos. O Aurora Social não mostrava nenhuma foto de perfil, só trocava a própria.
- Aprovação de entrada: feita em 20/11 (função `set_group_join_approval_mode` do neonize 0.10 + leitura pela `GroupSettings` da DLL do Aurora Social); "só administradores adicionam membros" ainda não está na janela (a função `set_group_member_add_mode` existe); remover a foto do grupo (o neonize não documenta foto vazia; não tentado).
- Aprovar e recusar usam `client.update_group_request_participants`, só existente na DLL de teste `0.5.2-winzapp-teste.2` (contrato combinado com a sessão que a recompila). Sem a função, a mensagem diz que precisa da DLL de teste nova; a lista de pedidos funciona com o neonize atual. **Correção (24/10/2026):** o pacote da Release 2026.10.24.1 leva a DLL nova (o empacotador copia o neonize do `venv`; conferido no `Aurora Social.zip`: SHA-256 `51f845e3…`, com a função), então aprovar e recusar funcionam para quem baixa o exe; o aviso só aparece rodando pelo código-fonte com o neonize oficial. A primeira versão das notas da Release e das novidades dizia o contrário.
- Sem opção nova em `config.OPCOES` (nada ajustável); o item de menu "Entrar em um grupo por link" nasce sem combinação de teclas.
- **Não verificado ao vivo:** nada disto foi visto com conta real, só testes automáticos com cliente simulado. A conferir: a foto baixar e abrir; trocar a foto do grupo; o QR salvo ser lido pelo celular; o pedido de entrada aparecer com nome e telefone e, com a DLL nova, aprovar e recusar.

## Próximos passos sugeridos

1. ~~Grupo 1 do plano acima~~ (concluído).
2. ~~Etapa 3b: enviar arquivos e gravar nota de voz~~ (implementada na
   2026.10.14.16; falta testar no WhatsApp e no Telegram reais, e as
   pendências da seção acima, exceto a velocidade do áudio, já feita).
3. ~~Adicionar o aviso de licença nos arquivos~~ (SPDX presente em todos os
   `.py` do pacote); conferir ainda as licenças de terceiros pendentes.
4. Etapa 4 (ver o plano). ~~Janela de configurações~~ (2026.10.15.2),
   ~~sons de eventos~~ e ~~backup e restauração~~ (2026.10.18.0). Falta:
   ordem das informações da mensagem, instalador, portátil, desinstalação
   limpa, atualização com janela de novidades e assinatura.
   Distribuição (2026-10-18): um só zip por versão nas Releases do GitHub,
   montado por `ferramentas/publicar.py` (pré-lançamento, aviso de software
   experimental) e checagem de versão nova em Ajuda (feita, só avisa).
   Falta: instalar e criar cópia portátil dentro do app (como o NVDA),
   atualizador que troca a pasta com conferência do hash, assinatura.
5. Testes de estabilidade e de arquivos maiores. Visto pelo responsável em
   19/10/2026: download de um arquivo de quase 600 MB recebido pelo WhatsApp,
   com comportamento satisfatório; e envios repetidos, pelo WhatsApp, do zip
   do Aurora Social (cerca de 70 MB), também sem problemas. Falta testar arquivos
   maiores (o neonize baixa o arquivo inteiro na memória) e envios na
   casa de 1 GB.
6. Testar no app real o que entrou em 19/10 (lista na seção da
   versão 2026.10.19.0), gerar o executável com as dependências
   novas e conferir as licenças do OpenCV (FFmpeg, LGPL) e do
   `emoji`.

## Chamadas de vídeo (27/10/2026)

- **Chamadas de vídeo do WhatsApp (pedido).** A decisão de 21/10 de ficar só em áudio, 1 a 1, veio de achar o vídeo muito caro de fazer; com o caminho quase pronto (o meowcaller da nossa cópia já tem vídeo, e o patch 0008 do WinZapp, GPL-3, aplica limpo no nosso `calls.go`), o responsável mandou implementar. Feito: DLL com `CallDialWith`, `CallVideo`, `CallWriteVideo`, `CallReadVideo` e os eventos `video` e `keyframe`; codec H.264 pelo PyAV (libx264 e decodificador, sem ffmpeg externo, o que o WinZapp precisa), câmera pelo DirectShow do PyAV; janela da chamada com imagem, botão e lista de câmeras. Parâmetros dos que o WinZapp mediu: 10 quadros/s, até 640x360, 400 kb/s, uma thread. Decisões: quem liga por vídeo começa com a câmera ligada; quem atende começa com ela desligada (opção `video_camera_ao_atender` muda); o pedido do outro lado para passar a voz para vídeo é aceito na hora; vídeo em grupo (`CallGroupDial`) fica sem uso. **Não visto numa chamada real**: falta ligar com um par, ver a imagem nos dois sentidos, a latência e o consumo; o pareamento de teste está em `aurora_social-go\teste`.
- **Vídeo no Telegram: feito em 27/10/2026, sem teste numa chamada real** (ver CHANGELOG). O que era a estimativa abaixo virou código. Pontos abertos: formato dos quadros recebidos (I420 ou BGRA; o log registra), upgrade de voz para vídeo trocando as fontes, latência e consumo. (Texto anterior:) **Vídeo no Telegram: possível, não feito.** O py-tgcalls 3.0.3 (NTgCalls) já pede `video=` ao criar a chamada privada, aceita uma câmera (`MediaDevices.camera_devices()`, aqui "HD User Facing") como entrada de um `MediaStream` (com o microfone em `audio_path`) e entrega o vídeo do outro lado como quadros brutos (`RecordStream(camera=True)` e o filtro `stream_frame`, com largura, altura e rotação). Falta: confirmar o formato dos quadros, montar o `MediaStream` com câmera e microfone, mostrar na mesma `VistaVideo`, e testar com uma conta. Estimativa: bem menor que a do WhatsApp (a NTgCalls codifica e decodifica). Não implementado por precisar de uma chamada real para conferir.

- **Queda "abre e fecha sozinho" com varias contas do WhatsApp (27/10/2026, 14:50).** O `falha-nativa.log` com a saida nativa redirecionada (feita por causa do relato do José Gabriel) mostrou `fatal error: concurrent map writes` em `main.Neonize` (main.go:664, `clients[uuid] = client`), com tres contas do WhatsApp abrindo juntas. Causa: o neonize escreve em mapas globais sem trava a cada `Neonize()`, e o Python chama uma por conta, em threads. Corrigido na DLL (`mapasMu`, ver CHANGELOG). Pode ser o mesmo defeito do José Gabriel; confirmar se ele tinha mais de uma conta do WhatsApp. Lição: o redirecionamento da saida de erro do Go valeu a pena; sem ele o log ficaria mudo.

- **Selo "IA" voltou? (relato de 27/10/2026).** Verificado: nenhuma DLL trouxe a marca de volta; ela é código do neonize (`shouldAddBotNode`) e está em todas as DLLs, desligada só por `NEONIZE_BOT_TAG=off`. O que mudou foi apenas onde a variável é definida. Reforçado em três pontos (padrão da DLL desligado, variável ao carregar o módulo, linha no log). **Causa do relato não confirmada**: pode ser alguém com versão anterior à 2026.10.24.2, ou o WinZapp com a ponte neonize antes da correção dele; pedir a versão de quem enviou. Se continuar com a versão nova, o log novo mostra se a variável estava desligada.

## Versão 2026.10.29.0 (29/10/2026): histórico, localização, desligamento e mídias ausentes

- **Baixar as mídias que faltam (pedido do responsável, 29/10/2026).** Botão "Baixar as mídias que faltam..." nos detalhes da conversa (pessoa, grupo e canal; WhatsApp e Telegram): aviso prévio dizendo que algumas mídias podem não estar mais nos servidores, barra com Cancelar e resumo no fim. **Verificado ao vivo pelo responsável (29/10/2026):** "função de download de mídias ausentes aprovada". Ele não detalhou quantas mídias baixaram nem quantas o WhatsApp deu como indisponíveis.
- **WhatsApp Business entrega histórico limitado (29/10/2026).** Com o mesmo iPhone, a conta do WhatsApp comum (+…4175) trouxe tudo (57 mil mensagens numa conversa) e a do Business (+…2883) só 147 mensagens em 4 conversas, a última mensagem das demais e nenhuma resposta aos pedidos de busca; o WhatsApp Web oficial com a conta Business também veio assim. Conclusão: limite do aplicativo Business, não do Aurora Social; documentado no guia. Repetido ao repararear (mesmos pacotes).
- **Corrigido por leitura do log (sem teste ao vivo):** pareamento lento (um pacote de 5000 mensagens levou 413 s por consultas de rede nas menções do histórico), aviso falado em toda busca de mensagens que faltam (inclusive "o celular não respondeu" em 45 s), banco de sessão em WAL com espera de 30 s, gravação de mensagens com novas tentativas, localização com lugar, coordenadas e link do mapa (WhatsApp e Telegram) e três causas de o Aurora Social segurar o desligamento do Windows. Só testes automáticos (1136 passando).
- **Sem tratamento, por decisão (29/10/2026):** mídia de visualização única é tratada como mídia comum; o responsável decide quando pegar um caso real.
- **Busca sozinha ao reconectar (pedido do responsável, 29/10/2026).** Depois de ver que o WhatsApp entrega só o final da fila offline (grupo Aurora Social: 21 de 59 mensagens recebidas pelo Vanderlei com o programa fechado), a varredura para trás passou a rodar sozinha, uma conversa por vez, a partir da mais antiga mensagem entregue na sincronia, só avisando quando acha algo; caixa em Configurações, Mensagens (ligada). Limite conhecido: conversa que perdeu toda a fila não dispara. **Sem teste ao vivo.**

## Versão 2026.10.30.0 (30/10/2026): outros aparelhos param de tocar

- **Relato:** chamada atendida no Aurora Social com o celular continuando a tocar. Investigado: quem manda os outros aparelhos pararem é quem liga, com um `<terminate reason="accepted_elsewhere">` por aparelho; quem atende não avisa os próprios aparelhos (whatsapp-rust, conferido por eles no WhatsApp Web e no APK; issue 39 do meowcaller). Nos logs de 27 e 28/10, as 2 chamadas recebidas e atendidas enviaram o `<accept>` sem erro do servidor.
- **Feito (pedido do responsável):** ao ligar, o Aurora Social agora envia esse aviso aos aparelhos que não atenderam. Só o aceite: a recusa (`rejected_elsewhere`) ficou de fora.
- **Limites:** sem teste ao vivo. Na issue 39, o mesmo aviso não fez o aparelho parar de tocar, com a suspeita de faltar `joinable="1"` e outros campos na oferta. Se quem liga usa o WhatsApp oficial, esta mudança não altera nada, e um celular que siga tocando nesse caso continua sem explicação.

## Verificado ao vivo pelo responsável: versão 2026.10.30.0 (30/10/2026)

O responsável testou muitas das melhorias do dia, sem dar retorno item a item e sem dizer quais. Por isso, nenhum item fica confirmado individualmente além dos já citados, e os "sem teste ao vivo" desta versão querem dizer "sem retorno específico". Decisão dele: problemas que restarem serão tratados quando usuários relatarem.

## Robôs do Telegram e links externos (30/10/2026)

- **Comandos do robô, confirmado pelo responsável em robô real (@AmelieTelegramBot):** o item aparece no menu de contexto, e escolher "ajuda" enviou o comando e trouxe a resposta. Comandos de ponto do robô, como `.resumo`, são só texto: o Telegram não os conhece e eles não entram na lista.
- **Decisão do responsável: aplicativo de robô em janela própria**, não no navegador, porque o Aurora Social não deve depender de aplicativos externos para o que puder fazer. No @wallet, os botões abriram o navegador, que pedia para abrir o Unigram. A causa não foi confirmada: pode ser link `t.me` comum ou o aplicativo recusar o navegador. Os dois caminhos agora passam pela janela própria.
- **Verificado aqui:** janela real no WebView2 com o script oficial `telegram-web-app.js` numa página local: botões principal e voltar nativos, toque chegando à página, plataforma `tdesktop`, abertura de link pela janela. Registro gravado e removido numa chave de teste do HKCU.
- **Não verificado:** robô real pela janela (o servidor pode recusar, e o @wallet pode exigir mais do que a ponte tem), clique real em link `tg://` ou `whatsapp://`, pacote gerado (as DLLs do WebView foram acrescentadas ao `.spec`, sem empacotar).
- **Registro sem tomar o lugar de ninguém:** no computador do responsável, `tg` e `whatsapp` já têm dono (o `whatsapp` marcado pelo WinZapp). O Aurora Social só declara capacidades; a chave do protocolo é criada apenas se não existir. Quem escolhe é a pessoa, em Aplicativos padrão.

- **Pedido do responsável (30/10/2026): implementar o que tinha ficado de fora, antes que peçam.** Feito, com confirmação a cada vez para telefone, localização, área de transferência, login em site e pagamento. Pagamento com cartão: os dados ficam no formulário do provedor; o Aurora Social só repassa o que volta. Dados de cadastro e entrega entraram logo depois, por janela própria preenchida com o que o Telegram guardou. Biometria e localização entraram em seguida (Windows Hello e `Geolocator`), com aviso quando o computador não tiver o dispositivo. Não feito: escolher mais de uma conversa de uma vez. Nenhum pagamento real foi tentado.

- **Relato (30/10/2026): segundo plano voltou a aparecer no Alt+Tab.** O log tinha `ctypes.ArgumentError` em `segundo_plano._adicionar_botao`, 5 vezes no dia. Causa: `ortografia.Corretor` configurava `CoCreateInstance` em `windll`, compartilhado com o programa todo, então só falhava depois de usar a ortografia. Teste novo reproduz o erro. Janela real testada: sai e volta depois da ortografia. Falta o responsável confirmar no app.

- **Relato (30/10/2026): salvar os logs deixou "janela indisponível".** Reproduzido com janelas reais: seletor de arquivo com a principal como dona, aberto de dentro de uma janela modal, ao fechar ativa a principal desabilitada e o foco some. Com a modal como dona, o foco volta certo. Regra: janela aberta de dentro de outra janela modal tem essa outra como dona. Corrigido em Exportar logs e no texto da IA. Falta o responsável confirmar no app.

- **Resumo com as mídias (pedido do responsável, 30/10/2026).** Proposta aceita: perguntar antes, com três botões, em vez de processar sozinho, por causa de custo, tempo e privacidade (em grupo, a mídia é de outras pessoas). Limite de 50 por resumo, as mais novas. Vídeo e PDF ficam de fora por custo. **Sem teste com provedor real.**

## Verificado ao vivo pelo responsável: versão 2026.10.31.0

- **Mensagens fixadas (data do relato não registrada com hora; durante o preparo da 2026.10.31.0):** "funcionou fixar mensagens". Não detalhou o serviço, se foi em grupo, nem se viu o caminho do celular para o Aurora Social, os prazos, o limite de 3 ou o botão nos detalhes; esses pontos seguem sem retorno específico.
- **Silenciar participante (durante o preparo da 2026.10.31.0):** o responsável usou no app real e aprovou ("sensacional! pessoas chatas foram silenciadas"). Não detalhou o serviço, a reversão pelos detalhes nem o reconhecimento por telefone e @lid; esses pontos seguem sem retorno específico.
- **Tirar o silêncio (durante o preparo da 2026.10.31.0):** o responsável removeu pessoas da lista de silenciados no app real e as mensagens reapareceram.
- **Atualização com "Continuar em segundo plano" (correção da 2026.10.24.0; retorno em 31/10/2026):** o problema foi identificado pelo próprio responsável, que o dá como solucionado.
- **Retorno de quem relatou (31/10/2026):** Lucas, Valmir, José Gabriel e Vanderlei disseram ao responsável que suas demandas foram atendidas com as últimas atualizações. Relato de segunda mão, sem a versão nem o detalhe de cada um; as causas que eram hipótese continuam sem prova. O Vanderlei especificou que não sentiu mais falta de mensagens, o que é impressão de uso, não comparação com o celular. O Nuno (Windows ARM) segue sem confirmação.
- **Endereço dos relatos (31/10/2026, pedido do responsável):** novo Worker `aurora_social` (ohackercego.github.io/aurora-social), com o mesmo KV. O aviso passou do ntfy para o bot do Telegram `aurora_social_relatos_bot`: o ntfy grátis respondeu HTTP 429 de cota diária ao Worker, embora aceitasse o mesmo canal a partir do computador. **Verificado pelo responsável (31/10/2026):** o aviso de um relato de teste chegou ao bot. O link do aviso é assinado com a senha do `/admin` e abre só aquele relato e os logs dele, nunca a lista; quem tiver a mensagem do bot lê esse relato enquanto ele existir, e trocar `ADMIN_TOKEN` invalida os links. O responsável abriu o link direto da mensagem do bot e viu o relato (31/10/2026). **Janela de Feedback, verificado ao vivo (31/10/2026):** o responsável enviou pela janela real, rodando o código, um relato com log, que apareceu no `/admin`; o aviso chegou ao bot, o link abriu e os logs vieram com tamanho coerente. Não comentou como ficou com o leitor de tela nem usou "Enviar sem os logs". Foi criado em vez de renomeado porque a senha do `/admin` não estava guardada aqui e o Cloudflare não devolve segredos: `ADMIN_TOKEN` e `SAL` são novos. O `/admin` abriu com a senha e recusou sem ela. Um relato de teste com log falso, enviado por `nucleo/relatos.py`, apareceu na lista (31/10); o envio pela página e a notificação no celular não foram conferidos por mim. O `aurora_social-relatos` fica no ar até `site/relatar.html` chegar à main, e depois deve ser apagado.

## Verificado ao vivo pelo responsável: versão 2026.10.31.1

- **Avisos de membros no Telegram (31/10/2026):** as entradas de membros apareceram no grupo real ao abrir. Não comentou um aviso chegando com o programa aberto nem a opção desligada.

## Verificado ao vivo pelo responsável: código depois da 2026.10.31.1, ainda sem versão

- **Conversas fixadas no Telegram (31/10/2026):** rodando pelo código, Mensagens salvas e o robô de feedback, que estavam em Arquivadas, foram para Fixadas. Não comentou fixar uma conversa realmente arquivada nem o WhatsApp.

## Verificado ao vivo pelo responsável: código depois da 2026.10.31.1, ainda sem versão (continuação)

- **Mídias expiradas pedidas ao celular (01/11/2026):** ao baixar as mídias que faltam, "está indo muito bem", duas por vez. Não detalhou conversa individual ou grupo, quantas vieram ou faltaram, nem se o WhatsApp precisa estar aberto na tela do celular.

## Verificado ao vivo pelo responsável: 2026.11.02.0, ainda sem publicar

- **Tipo da localização nos dados da mensagem (02/11/2026):** uma localização em tempo real recebida passou a dizer "localização em tempo real" em vez de "mensagem sem suporte ainda". Os outros tipos (enquete, contato, convite, evento, produto) não foram comentados.

## Verificado ao vivo pelo responsável: código da 2026.11.03.0, ainda sem publicar

- **Apagar no celular (03/11/2026):** numa limpeza de 100 mensagens de grupo pelo código, minhas e de outras pessoas (remetente LID), o celular apagou, "apesar de demorar alguns segundos". Isso descarta a forma do índice como causa do relato do Valderi; o que pesou foi a demora e o 429 que parava a rodada. Não houve exclusão feita no celular no mesmo teste, então a forma que o celular manda continua sem registro.
- **Mencionar todos (03/11/2026):** enviado com "@all" pelo código, no celular a menção chegou clicável e aparece como "@todos". No Aurora Social aparecia "@all" cru: agora aparece "@todos" nos grupos do WhatsApp, e "@todos" digitado também vale. O aviso aos membros e a regra dos 32 membros não foram vistos.
- **Mencionar todos, aviso aos membros (03/11/2026):** os membros do grupo confirmaram ao responsável que receberam a menção. A regra dos 32 membros (só administradores) e o "@todos" aparecendo no Aurora Social não foram comentados.
- **Releitura da mensagem em foco (03/11/2026):** rodando pelo código, "não ocorreu mais"; para o responsável, parece resolvido. Não disse quantas mensagens a conversa tinha.
- **Modo visual (03/11/2026):** instalador de teste enviado a uma pessoa que enxerga; sem retorno ainda.

## Retorno de usuária: backup e restauração

- **Duda Ferreira (03/11/2026), repassado pelo responsável:** fez o backup e "deu certo". Não disse a versão, se usou senha ou partes, nem se chegou a restaurar; vale como primeira confirmação de alguém além do responsável de que o backup funciona.

## Chamadas recebidas sem som e o que o WinZapp tem (07/11/2026)

- **O que o WinZapp (Gabriel) já resolveu com a mesma base** (neonize + meowcaller, lido em `upstream/main` e nas issues #689 e #654 dele): saída individual, voz nos dois sentidos numa recebida segundo um usuário, ordenação autenticada e codec negociado, vídeo, grupo e histórico de chamadas. **Não resolveu** a recebida sem som de quem liga (meowcaller#40 e #37): só pôs diagnóstico dos relays. Eles próprios escrevem que não há prova de paridade nem aceitação ao vivo.
- **Logs de um usuário do WinZapp (07/11, `Backup/_logs_chamada_winzapp_0711`):** das chamadas recebidas e atendidas, quase todas com 0 quadros do outro lado (a de 16:16 teve 3), e o microfone de quem atendeu não foi ouvido pelo Android; oferta com dois relays, nenhum `is_fna` e nenhum relay próprio. O mesmo contato Android, 43 s depois, recebeu uma ligação do WinZapp e ouviu normalmente. O mesmo padrão do Luis (relato nosso).
- **Hipótese do responsável, ainda não provada:** o problema é de Android ligando para um aplicativo com Neonize. O que sustenta: o caso do mesmo contato, as ofertas do Luis com `device_class` de um cliente Android e o iPhone atendido bem em 21/10. O que falta: a plataforma de quem liga nas ofertas que falham (o nosso log registra, o do WinZapp não) e um teste Android e iPhone para a mesma conta.
- **Nossa correção do `is_fna` (`relayDoChamadorSemFNA`) talvez não dispare** em ofertas assim, porque nenhum relay tem `auth_token_id` (exige `auth == 0` e `c2r_rtt`). Hipótese a testar: preferir o relay `token=1`. Decisão do responsável: só oferecer a correção ao Gabriel e ao meowcaller depois de confirmada ao vivo.
- **Patches trazidos:** ver o item de chamadas, DLL, no CHANGELOG ("Próxima versão"). Crédito do 0005 a Muhammet Enes Senovali.

## Verificado ao vivo pelo responsável: código de 07 e 08/11/2026, ainda sem publicar

- **Esc limpa a busca (08/11/2026):** funcionou. A troca de filtro limpando a busca não foi comentada à parte.
- **Enter numa conversa com não lidas (08/11/2026):** não percebeu mais a fala extra do leitor de tela ao entrar (a lista de conversas só é refeita depois que o foco passa para as mensagens).
- **Envio de vários arquivos (08/11/2026):** funcionou, mas os arquivos chegaram **fora de ordem**. Causa provável: cada arquivo sobe em uma thread própria (`enviar_arquivo` do WhatsApp), então chega primeiro quem sobe mais rápido. Ele já vê isso em outros aplicativos e não estranhou; correção (enviar em fila, um depois do outro) não pedida. Falhas de leitura (atalhos `.gdoc`, `.gsheet`, `.gslides` do Google Drive, de 193 bytes) são recusadas com aviso; não foi dito se o aviso apareceu.
- **Tom de chamada feita (08/11/2026):** o responsável ouviu e aprovou ("ficou bom"). O tom antigo era um sino, não um tom de telefone. Agora são dois tons gerados, numa caixa combinada "Tom de chamada feita" na aba Sons (não é mais um evento da lista de sons): **Europa** (425 Hz, 1 s de tom e 3 s de silêncio) é o padrão e **EUA** (440 e 480 Hz, 2 s de tom e 4 s de silêncio) é opcional. O tom toca ao escolher na caixa. Consequência aceita: não dá mais para desligar esse tom por pacote; uma escolha "Sem tom" só se alguém pedir.
- **Telefone com e sem o 9 (08/11/2026):** o aplicativo tenta o número brasileiro com e sem o 9 depois do DDD e só avisa "não está registrado no WhatsApp" se nenhuma das formas existir. Falta ele confirmar ao vivo com um número real.
- **Janela de atalhos, Shift F1 (08/11/2026):** o responsável testou e aprovou ("ficou bom"). A lista mostra os atalhos em uso agora (de fábrica e os que ele mudou), Enter ou Espaço numa função a executa e o botão "Personalizar atalhos" abre Configurações, Atalhos. Código ainda sem publicar.
- **Redefinir aos padrões de fábrica, Configurações, Avançado (08/11/2026):** o responsável testou e aprovou. Fez o backup das configurações, redefiniu, conferiu que tudo voltou ao padrão e restaurou o backup para voltar ao que era; funcionou nos três passos. Código ainda sem publicar.
- **Falar o ponto do áudio ao avançar ou voltar (08/11/2026):** o responsável testou com a opção desmarcada e confirmou que o áudio avança em silêncio ao usar o comando de avançar. Código ainda sem publicar.
- **Estado da última mensagem na lista de conversas (08/11/2026):** o responsável testou e confirmou que o estado da mensagem enviada por ele já aparece na lista de conversas. Código ainda sem publicar.
- **Testes de chamada com o participante (08/11/2026, DLL da neonize 0.10.0):** um segundo número de teste, pareado como aparelho vinculado e rodando a mesma biblioteca (`neonize-build\participante`), foi a outra ponta. Voz do Aurora Social para ele, vídeo do Aurora Social para ele (a chamada começou como voz e passou a vídeo; 273 quadros decodificados em 640x360, áudio sem perda) e voz dele para o Aurora Social funcionaram, com som nos dois sentidos confirmado pelo responsável (ele ouviu o tom contínuo; o tom veio 1 a 2 s depois de atender). As ofertas do próprio Aurora Social saem sem `is_fna` e a heurística escolheu o relay certo. Dos pacotes do começo da chamada recebida pelo participante, 35 foram recusados por chegarem antes da chave (menos de 1 s), sem efeito depois.
- **Celular segue tocando (08/11/2026):** com o participante ligando para a conta do responsável, o aviso `terminate accepted_elsewhere` foi enviado aos três outros aparelhos e o servidor confirmou cada um, mas o celular continuou tocando, até depois do fim da chamada, nas duas tentativas. Causa não achada: a hipótese é que o oficial faça isso de outro modo. Um teste possível (aparelho vinculado escutando enquanto o WhatsApp oficial liga e outro aparelho atende) não foi feito; o responsável disse que, para ele, está bom assim.
- **Nome de quem liga (08/11/2026):** o Aurora Social fala o nome de quem está chamando com a janela em primeiro plano; em segundo plano (atendendo por atalho global) o responsável não ouviu o nome, e disse que assim está bom.
- **Chamadas recebidas ocultas com o aviso desligado (08/11/2026):** testado com o participante ligando para a conta do responsável, com "Avisar chamadas do WhatsApp" desmarcada e a janela em primeiro plano. O Aurora Social ficou em silêncio total, sem tocar, falar nem abrir janela ("quietinho quietinho"); a chamada tocou 40 s no lado de quem ligava. Ele não relatou se o celular tocou nem se a conversa ganhou alguma linha. Código ainda sem publicar.
- **Chamadas ocultas, complemento (08/11/2026):** o responsável confirmou que nada apareceu no Aurora Social (nem linha na conversa) e que o celular tocou por uns 30 a 40 segundos e parou sozinho, como esperado: o Aurora Social não recusa a chamada. Aprovado.
- **Limpar conversa no celular (08/11/2026):** com o Aurora Social aberto, o responsável limpou uma conversa no celular e confirmou que as mensagens saíram daqui e a prévia da conversa sumiu da lista (evento 54 da DLL). Limpar com o Aurora Social fechado também funcionou: ao abrir, veio o aviso de conversa limpa no celular e também aqui. Apagar a última mensagem no celular também funcionou: a prévia mudou sozinha. Ainda não visto: o F5 conferindo as prévias.


## Bot do Telegram para descrever (08/11/2026)

A Meta AI quase nunca respondia e as vezes transcrevia a linha errada (resposta de outro pedido). Decisao: manter a Meta, so aceitando a resposta que cita o pedido atual (ou nenhum) e que nao seja anterior ao pedido. Alem disso, opcao nova "Tentar primeiro por um bot do Telegram" com o @nome do bot (padrao @AmelieTelegramBot, indicado por ele: responde sozinho a foto, figurinha, audio e video). Vem antes da Meta; sem resposta a tempo vale a ordem dos provedores. Falta teste ao vivo.

Opcoes e menu por conta (08/11/2026): opcao/item de um servico so aparece com conta dele (Meta AI e Conversa com a Meta AI = WhatsApp; bot do Telegram e barra dos comandos do robo = Telegram; "Avisar chamadas recebidas" = qualquer um dos dois). A opcao de avisar chamadas passou a valer tambem para o Telegram (desmarcada, ignora sem recusar). A chave interna segue avisar_chamadas_whatsapp. Sem teste ao vivo.

Conversa silenciada e aberta (08/11/2026): mensagem nova nao toca som; a fala continua pela opcao de falar novas. Sem teste ao vivo.

Contas desativadas em Gerenciar contas tambem escondem as opcoes e o item de menu do servico (08/11/2026); ele nao tinha excluido conta para ver. Sem teste ao vivo.

Bot do Telegram para descrever (08/11/2026): CONFIRMADO ao vivo pelo usuario: "muito bom o uso do bot para descricao. funcionou bem."
Obs: o teste ao vivo do bot foi so com FOTO; figurinha, audio e video ainda sem teste real.
Opcoes e menu por conta (08/11/2026): CONFIRMADO ao vivo pelo usuario: "funcoes e opcoes sumiram e reapareceram conforme eu esperava" (desativando/ativando contas).
Conversa silenciada e aberta (08/11/2026): CONFIRMADO ao vivo pelo usuario ("silencio confirmado"), com 3 mensagens do participante virtual (novo comando "mensagem" + mensagem.bat em neonize-build\participante).
Reativar o som da conversa aberta (08/11/2026): CONFIRMADO ao vivo ("confirmado. funcao aprovada"): silenciada = sem som; reativada = toca. Funcao aprovada.
Nova chamada de video no menu Novo (08/11/2026): CONFIRMADO ao vivo: ele iniciou pelo menu Novo e o participante virtual recebeu som (voz ~300 Hz) e video (305 quadros 640x360 decodificados), 40 s, fim normal; 15 quadros recusados de 398 enviados. Relatorio em C:\logs\participante20261108-213443.
Chamada de video RECEBIDA (08/11/2026): participante virtual ligou com video, usuario atendeu; 40 s, fim normal; o participante recebeu som (~280 Hz, pico 0,03) e 305 quadros 640x360; 388 enviados, 15 recusados. Relatorio em C:\logs\participante20261108-220436. Falta o relato dele sobre o que ouviu/viu do lado do Aurora Social.
Chamada de video recebida: usuario CONFIRMA que ouviu o som do participante (08/11/2026). Video do participante no lado dele nao verificado por ele (cego); da pra conferir nos logs do Aurora Social.

PR do evento ChatClear (54) aberto no neonize oficial (08/11/2026): krypton-byte/neonize#247, base dev, branch feat/chat-clear-event do fork reffehcsoibaf/neonize (worktree C:\github
eonize-build
eonize-clear). Aberto a pedido dele, depois de ele confirmar a limpeza ao vivo. Diff limpo (327 linhas, geradas incluidas), sem o CRLF que sujava o commit 0d32d2d. Quando o PR for aceito e sair neonize novo, a DLL nossa pode dispensar o evento 54.

Busca global no Telegram (09/11/2026): Menu > Conversas > "Busca global no Telegram..." usa messages.searchGlobal (Telethon iter_messages(None, search=...)), ate 50 resultados, em janela propria (interface/busca_global.py), fora da thread da janela. Resultado de conversa/mensagem nao guardada e salvo ao abrir. Sem filtros (data, tipo, so canais) ainda. Sem teste ao vivo.

Busca global no Telegram, versao completa (09/11/2026): pessoas/bots/grupos/canais (contacts.SearchRequest: da conta e publicos), mensagens (searchGlobal, com filtro fotos/videos/arquivos/musicas/voz/links/gifs, texto opcional so nesse caso) e posts publicos (channels.SearchPostsRequest, com limite diario do Telegram; em "Tudo" a falha e silenciosa, em "Só posts" avisa). Janela unica com Procurar em, tipo de conteudo, Abrir e Entrar (JoinChannelRequest, com confirmacao). Resultado de conversa nao guardada vira conversa na lista ao abrir (provedor adota a conversa so entao). Sem teste ao vivo.

Foco ao abrir uma conversa (09/11/2026): opcao nova foco_ao_abrir_conversa (Mensagens): lista de mensagens (padrao) ou caixa de digitar; conversa somente leitura sempre vai para a lista. Pedido dele sem detalhar as escolhas; so duas. Sem teste ao vivo.
Busca global no Telegram (09/11/2026): APROVADA ao vivo pelo usuario ("busca global do Telegram aprovada").

Canal aberto pela busca global (09/11/2026): o usuario viu "Deixar de seguir" nos detalhes e achou que seguiu sozinho. Causa: o botao aparecia em qualquer canal e o papel dizia "seguidor" sempre; abrir nunca entrou no canal (so o botao Entrar). Corrigido: detalhes_do_canal informa participa (ent.left), papel "voce nao segue este canal" e botao Seguir o canal. Pendente: ele ainda nao disse se quer canais abertos so pela busca como temporarios na lista.
Canal aberto pela busca global (09/11/2026): DECIDIDO deixar como esta. Ele some da lista na proxima atualizacao porque a lista e refeita com o que o Telegram diz (_juntar_conversas descarta o que nao veio, menos a aberta); as mensagens lidas ficam no banco. Ele confirmou que o canal sumiu sozinho e disse "esta bom assim"; sem limpeza imediata.

Formatacao do texto das mensagens (09/11/2026): opcao formatacao_das_mensagens (Mensagens): original (padrao, escolhido por ele), anunciar ("negrito: x", italico, tachado, codigo, titulo, item) ou tirar. Logica em nucleo/formatacao.py aplicada em modelos.texto_visivel (so o que se le/ouve; copia usa o original). Asterisco simples = negrito (convencao do WhatsApp; no Markdown seria italico). Sem teste ao vivo.
Formatacao do texto das mensagens (09/11/2026): CONFIRMADO ao vivo pelo usuario ("esta falando ja as formatacoes") no modo Anunciar, com o leitor de tela dele. Aprovacao final nao dita; sem relato de erro.
Foco ao abrir uma conversa (09/11/2026): CONFIRMADO ao vivo pelo usuario ("o foco ao abrir mensagens se comportou como o esperado").
Formatacao das mensagens (09/11/2026): a duvida dele no teste 14 ("2*3*4 = 24" deveria dizer vezes) virou regra: no modo Anunciar, asterisco entre numeros (com ou sem espacos) e lido como "vezes". Outros operadores (/, +, -, =) ficam como vem: o leitor ja os diz e a barra aparece em datas. Sem teste ao vivo.

Sons por servico (09/11/2026): sugestao de uma usuaria. Escolhas dele: todos os eventos que se diferenciem (mensagens dentro/fora da conversa, toques, reacoes) e padrao SEM mudanca (so se a pessoa escolher). Feito: variantes evento_whatsapp/evento_telegram (nova_aberta, nova_pessoal/grupo/canal/comunidade, mencao_ou_resposta, reacao_recebida, voto_enquete, toque, desligada) herdam o evento comum (fala.HERDA) ate ganharem arquivo; bipe(..., servico=); sem som novo de fabrica. Eventos da conta (conectado/desconectada) ficaram de fora. Sem teste ao vivo.

Mensagem pessoal -> individual (09/11/2026): pedido dele, "em todas as partes do app". Trocados os textos: evento "mensagem individual recebida" (e as variantes por servico), filtro de tipo de conversa "Individuais" (menu Ir para e atalhos), guia, novidades, LEIAME dos sons e CHANGELOG da proxima versao. Chaves internas mantidas (nova_pessoal, "pessoais") para nao perder o que ja esta guardado nem os arquivos nova_pessoal.ogg dos pacotes de som. Sem teste ao vivo.

Copiar (09/11/2026): pedido dele. "Copiar texto" passou de Ctrl+Shift+C para Ctrl+C (seguro: a tabela de atalhos ja larga as teclas de edicao num campo de texto) e Ctrl+Shift+C virou "Copiar a midia ou escolher o que copiar...": um conteudo so copia direto, varios abrem uma lista (conteudos_copiaveis). Quem personalizou o atalho antigo mantem o seu. Sem teste ao vivo.

Chamadas recebidas sem som: varias pessoas afetadas confirmaram ao usuario (09/11/2026) que as chamadas que falham partem de aparelhos Android 17. Reforca a hipotese de Android ligando para um aplicativo com neonize (ver "Chamadas recebidas sem som e o que o WinZapp tem"). Ainda sem prova nos logs: faltam logs com a versao atual (linha "relays da oferta e o escolhido para a midia", que traz fna e RTT) de uma chamada de Android 17. Nossa correcao por menor RTT pode nao disparar em oferta de Android sem c2r_rtt; plano B = alocar em mais de um relay (maior mudanca, sem Android para testar).

Plano B das chamadas recebidas sem som (09/11/2026): ideia dele: tentar varios relays mesmo que demore um pouco. Feito na DLL (mc-whatsmeow engine_tentativas_aurora_social.go + engine_media.go/engine.go; diff em docs/neonize/mc-whatsmeow-tentativas-de-relay.diff): em chamada 1:1 recebida com 2+ relays, se em 5 s nao chega SRTCP nem audio autenticado do outro lado, derruba a midia e tenta o proximo (candidatosDeRelay: o de sempre, depois nao proprio e menor c2r_rtt, sem rtt por ultimo); o ultimo nao tem prazo; saida e grupo intactas. Gancho de teste AURORA_SOCIAL_FORCAR_TENTATIVA=1 (1a tentativa num endereco que nao responde). DLL 19865474eb8d… em saida .10-chamadas; anterior (fbfe34a0…) em Backup
eonize-0.10.0-chamadas-antes-das-tentativas-de-relay. Testes Go ok. FALTA instalar no venv (Aurora Social fechado) e testar ao vivo com o participante (cmd abrir-com-tentativa-forcada.cmd) e, de verdade, com chamadas de Android 17.

DLL do plano B INSTALADA no venv (09/11/2026, Aurora Social fechado): 19865474eb8d (anterior fbfe34a0 guardada). Falta ele abrir com abrir-com-tentativa-forcada.cmd e o participante ligar.

Plano B, 1o teste ao vivo (09/11/2026, tentativa forcada): o log do Aurora Social mostrou o mecanismo funcionando (1a tentativa no endereco falso do relay certo, "nada do outro lado neste relay; tentando o proximo" em 5 s, 2a tentativa no outro relay), mas a chamada ficou sem som, porque o teste forcou justamente o relay CERTO a falhar e a lista nao dava a volta: o outro relay nao e o do participante, e o Aurora Social fez a chamada de volta automatica. Tambem: o prazo contava do comeco da midia (antes do usuario atender). Corrigido: o prazo conta do atendimento (engineCall.aceitoEm) e a lista e percorrida em 2 voltas (rodadasDeRelays); so a ultima tentativa fica sem prazo. DLL 774e849a7e84 em saida .10-chamadas. Falta instalar (Aurora Social fechado) e repetir o teste.
DLL 774e849a7e84 instalada no venv (09/11/2026, Aurora Social fechado). Falta repetir o teste forcado com o participante.

Plano B, 2o teste ao vivo (09/11/2026, 15:24): prazo contado do atendimento OK (1a tentativa expirou 5 s depois do accept; 2a idem), mas a 3a tentativa nao veio: o laco de recebimento (ch.Recv) bloqueia e nao olha o contexto, entao cancelar nao devolvia o controle ao ciclo (a 1a funcionou porque travava ainda no connect). Corrigido: runMedia fecha o canal quando o contexto e cancelado (sync.Once). DLL nova a instalar; Aurora Social deve estar fechado.
Plano B, 2o teste: usuario confirmou "escutei nada e o retorno automatico entrou em acao" (bate com o log de 15:24). DLL b41f6916421b (fecha o canal ao cancelar) compilada, ainda NAO instalada: o Aurora Social segue aberto (log escrito as 15:27).
DLL b41f6916421b instalada no venv (09/11/2026, Aurora Social fechado). Falta repetir o teste forcado.
Plano B, 3o teste ao vivo (09/11 15:29): FUNCIONOU de ponta a ponta com a tentativa forcada. Log do Aurora Social: tentativa 1 (endereco falso do poa1c01) expirou 5 s depois do atendimento; tentativa 2 no gru2c01 expirou 5 s depois; tentativa 3 de volta no poa1c01 -> "first RTP decoded" e "first authenticated peer SRTCP" na hora, ~10 s depois de atender. Participante: ready 9,9 s apos o accept, 667 blocos de audio recebidos, 307 com som; a chamada seguiu 40 s sem a chamada de volta automatica. Falta o relato dele de ter ouvido o tom, e ainda NAO ha prova com um Android 17 de verdade.
Plano B (09/11/2026): CONFIRMADO ao vivo pelo usuario: "dessa ultima tentativa escutei o tom alguns segundos depois" (3o teste, tentativa forcada). Funcao ainda sem prova com Android 17 real; DLL b41f6916421b instalada no venv, nada publicado.
Atalhos de copiar (09/11/2026): CONFIRMADO ao vivo pelo usuario: "o novo copiar esta funcionando" (Ctrl+C copia o texto; Ctrl+Shift+C copia a midia ou abre a lista). Nao disse quais casos testou.
Botao "Seguir o canal" nos detalhes (09/11/2026): CONFIRMADO ao vivo pelo usuario: num canal aberto pela busca global que ele nao seguia, o botao Seguir passou a segui-lo.
Confirmacoes ao vivo (09/11/2026): (1) canal seguido pelo botao Seguir continua na lista depois de fechar e abrir o Aurora Social varias vezes; (2) novo copiar se comportou como esperado em mensagem de conteudo unico (copia direto) e de conteudo multiplo (abriu a lista para escolher). Seguir o canal e novo copiar APROVADOS.

Chamadas recebidas sem som (09/11/2026): outro relato, agora de Android 16 com o mesmo comportamento; hipotese dele: nao e uma versao unica de Android, mas a partir de certa versao (do Android ou, mais provavel, do WhatsApp). O log da oferta recebida ("Aurora Social: oferta recebida, stanza e filhos") traz platform e version do aplicativo de quem liga: comparar entre chamadas que funcionam e as que falham para achar a versao de corte. O plano B nao depende da versao.

Voz que parava no meio (09/11/2026): mensagem de voz de Pedro Dias (conversa de desenvolvedores e testers do WinZapp), Ogg/Opus "WhatsApp", 17,9 s, 41 KB. O arquivo e valido (12 paginas Ogg, 152 pacotes Opus de 120 ms, 6 quadros VBR, SILK WB e hibrido SWB; o PyAV/FFmpeg decodifica os 17,93 s inteiros), mas a libsndfile do soundfile abre o cabecalho e falha em ~3,6 s com "file is malformed" (log: aurora_social.reprodutor "erro no audio"); o Reprodutor so usava o PyAV quando a ABERTURA falhava, entao parava no meio. Corrigido: abrir_conferido decodifica Ogg/Opus ate o fim antes de tocar (ate 30 MB) e, se falhar, usa o PyAV. Testado com o arquivo real (toca 18 s ate o fim). Nao reproduzi a falha em arquivo sintetico. Sem teste dele ainda.
Voz que parava no meio (09/11/2026): CONFIRMADO ao vivo pelo usuario: "agora o audio tocou inteiro"; ele notou ruidos em algumas partes ("audio meio defeituoso mesmo"). Analise do sinal decodificado: pico 1,168 (acima de 0 dBFS), 486 amostras acima de 0,99 (saturacao na gravacao), sem energia estranha acima de 8 kHz e so 1 de 148 emendas de 120 ms com degrau; ou seja, o ruido parece ser saturacao do proprio audio, nao defeito do Aurora Social. Oferta nao feita ainda: normalizar para nao saturar.

Relato com logs de um usuario (versao 2026.11.08.0, logs de 08 e 09/11/2026): (1) WhatsApp, chamadas recebidas de Android: nas 11 chamadas atendidas ou nao do dia, 2 funcionaram (07.0, 10:51 e 15:09) e ao menos 7 falharam (so ~2 pacotes/s do relay, nenhum SRTCP; entre elas 1 de smba 2.26.42.74 e 1 de Android 2.26.40.76; as demais Android 2.26.43.76). A MESMA versao do chamador funciona numa chamada e falha na outra, o que enfraquece a hipotese de "a partir de certa versao". Ofertas sempre com 3 relays (bsb1c01 rtt 33, gru* rtt 18, gig4c0x rtt 23; ou 2 em uma), nenhum fna, nenhum auth; o escolhido (gru*, menor rtt) foi o mesmo nas que funcionaram e nas que falharam; token e nome do sufixo variam sem padrao. Ele diz que a pessoa o ouve mas ele nao a ouve: ou seja, o relay escolhido leva o NOSSO audio ao chamador (o downlink do chamador esta nele) mas o uplink do chamador nao chega: risco de o plano B achar o relay do uplink e perder o do downlink (ficar mao unica ao contrario). As ligacoes de volta (saida) funcionam sempre. 08.0 NAO tem o plano B. (2) Telegram: chamadas "so ouco uma voz muito robotizada"; o log nao registra nada do audio do Telegram (so "tocando/conectando/em chamada" em 15:48 e 17:26), sem erros; falta saber o dispositivo (Bluetooth?) e o lado afetado. falha-nativa.log so tem 0x8001010d (excecao COM conhecida, nao queda).

## 2026.11.09.0 (preparada em 09/11/2026, a pedido dele: "o que nao foi testado vai para os usuarios testarem")

Incluida tudo o que esta no CHANGELOG da secao 2026.11.09.0. Confirmado ao vivo por ele antes: limpar conversa no celular, bot de descricao (so com foto), opcoes por conta, chamada de video no menu Novo, silencio da conversa aberta, busca global, Seguir o canal, foco ao abrir, formatacao (parcial), copiar, voz que parava no meio e o plano B com a tentativa forcada. SEM teste ao vivo: Avisar chamadas recebidas desmarcada com chamada do Telegram, bot com figurinha/audio/video, sons por servico, plano B com um Android real, mensagem individual (texto), Meta AI sem mistura. DLL b41f6916421b (plano B + evento 54) no venv; conferir que a do zip e igual.

**Publicada:** 2026.11.09.0 saiu como Release FINAL (Latest, 09/11 20:12 UTC) via PR #69, a pedido dele ("o que nao foi testado vai para os usuarios testarem"). DLL do zip = venv b41f6916421b; SHA-256 do zip 29cdaf1c7e8c…, instalador e518715e…; consulta.txt do latest devolve 2026.11.09.0. Notas do GitHub reescritas com crases nos exemplos de formatacao (o publicar.py regenera o notas.md, entao o ajuste precisa vir depois). Fumaca do programa empacotado NAO feita (o Aurora Social dele estava aberto; evitei abrir uma segunda copia). Conferido no zip: novidades com a secao 09.0 e DLL. Aguardar feedback: Avisar chamadas recebidas desmarcada com Telegram, bot com figurinha/audio/video, sons por servico, plano B com Android real (linha "Aurora Social: midia no relay"), Telegram robotizado do Paulo.

**Retorno de usuários sobre o plano B (09/11/2026, noite):** (1) um usuário com chamadas de áudio recebidas de Android 17 sem som relatou que, com a 2026.11.09.0, tudo passou a funcionar: primeira confirmação com Android real (log em mãos). (2) Em outra sessão (Android 16), as chamadas recebidas (áudio, áudio que virou vídeo e vídeo direto) tiveram áudio de saída e de entrada já na 1ª tentativa; o plano B vale também para vídeo recebido (não filtra por vídeo). (3) As chamadas feitas pelo Aurora Social (áudio e vídeo) não receberam nada do relay escolhido, e o Aurora Social encerrou em 20 s por falta de som do outro lado. O plano B só roda em chamada recebida, 1:1, com 2+ relays; estendê-lo à saída é uma opção ainda não decidida (exige mudar a DLL).

### Plano B nas chamadas de saída e registro das chamadas do Telegram (09/11/2026, noite)

- Chamada de saída para Android que fica "atendida, mas sem som do outro lado" voltou a aparecer em logs de usuários (a segunda tentativa, por outro relay, funcionou). O plano B de relays passa a valer também para chamadas de saída 1:1 (o prazo conta do `<accept>` do outro lado). Sem teste ao vivo ainda.
- Relato de voz robotizada e baixa em chamadas do Telegram (lado de quem recebe o som, fone USB com fio): o log não tinha nada sobre áudio. As chamadas do Telegram agora registram dispositivos listados, microfone/saída pedidos e usados, estados com tempo e quem encerrou. Aguardar novo log.

### Apagar que trava na 2026.11.09.0 (10/11/2026)

- Relato com logs: ao apagar (Detalhes da conversa, Limpar, Apagar; e uma vez com Delete numa mensagem) o programa ficava parado na pergunta de confirmação e só fechava à força. Nada era apagado. Intermitente: no mesmo caminho funcionou em outra sessão. Causa não confirmada.
- Corrigido o que estava errado no caminho: a janela de limpeza aberta pelos Detalhes passa a ter os Detalhes como dono, e o aviso de abrir o WhatsApp no celular passa a ter a janela de limpeza como dona (antes ambos eram da janela principal, com diálogos modais por cima).
- O log agora registra quando cada pergunta de apagar abre e o que foi respondido. Sem teste ao vivo; aguardar retorno de quem relatou.
- Retorno (10/11): depois de reiniciar o computador, apagar voltou ao normal. Nos logs, só naquela ligada do Windows a fala direta pelo leitor de tela aparecia desligada em todas as aberturas (nos dias anteriores, ligada). Conclusão: estado ruim do ambiente naquela sessão, não regressão da versão. A correção das donas das caixas e o registro novo ficam.
- Segundo retorno (10/11): o travamento também ocorria ao apagar de dentro da conversa, sem diálogos aninhados. Reforça que era o ambiente daquela sessão do Windows; depois de reiniciar, normal. Caso encerrado.

### Aviso de fim do F5 e botão Confirmações (10/11/2026)

- Sugestão recebida pelo Feedback: saber quando a atualização das conversas (F5) termina. Decisão do responsável: fala e som. Fala "Conversas atualizadas." e toca o som de tarefa pronta (reusado, sem arquivo novo); falha ou 30 s sem resposta avisam com o som de erro.
- Pedido do responsável: botão Confirmações na categoria Interface, com caixas para ligar e desligar as perguntas de confirmação. Entraram sete (apagar mensagens, apagar conversas, limpeza, aviso do celular, entrar ou sair de grupos e canais, bloqueio, remover pessoas), todas ligadas por padrão. Sem a pergunta, vale a escolha que menos apaga (mensagens só para mim, conversas só neste computador). As perguntas que protegem a conta e os dados (excluir conta, restaurar, desinstalar, padrões de fábrica, envio a IA, permissões de robôs) continuam sempre. Sem teste ao vivo.

## Calar avisos de mensagens enquanto grava voz (10/11/2026)

Sugestão de usuário: a fala do leitor e os sons de aviso entram no microfone durante a gravação de voz. Decisão: opção `calar_avisos_ao_gravar` (Mídias, grupo Gravação, padrão ligada). Enquanto há captura ativa (`gravador.gravando_agora()`, pausa inclusa) não tocam nem falam: mensagem nova, sincronia, reação, voto de enquete, mensagem editada ou apagada. Aprovado: os avisos que chegam nesse tempo são descartados, não acumulados nem resumidos depois (a lista de conversas já mostra o que chegou). Ficam de fora: chamadas, o retorno da própria gravação (bipes de início, pausa e fim, "Gravação pausada") e a barra de status. Sem teste ao vivo.

## Legenda em voz e áudio no Telegram (10/11/2026)

Relato: voz colada com texto escrito na caixa saiu em duas mensagens (texto e mídia), o texto antes. Causa: a janela nunca punha legenda em voz e áudio, regra certa para o WhatsApp mas não para o Telegram, cujo `send_file` aceita `caption` em qualquer tipo. Correção: `_aceita_legenda(tipo)`; voz e áudio levam legenda quando o destino é Telegram. WhatsApp inalterado (texto depois da mídia). Sem teste ao vivo.

## Transcrição que sumia e retorno à busca global (10/11/2026)

Relato: a transcrição de uma nota de voz, já feita, desapareceu da mensagem. Causa provável (não vista no banco real): `salvar_mensagens` usa `INSERT OR REPLACE`, e a transcrição fica só nos extras locais (`ia`); qualquer regravação vinda do serviço (histórico, edição, recibo) trazia a mensagem sem eles. Correção em duas camadas: `Banco._manter_ia` no banco e a mesma regra em `_mesclar` na lista em memória. Ficou só `ia` de propósito: outras chaves locais (favorita, ouvida) podem ser tiradas de propósito e voltariam sozinhas. Se acontecer de novo, o log mostra "transcrição/descrição da IA mantida" quando a proteção agiu; sem essa linha, a causa é outra.

Sugestão: depois de abrir um canal pela busca global, Esc deveria voltar aos resultados, não à lista de conversas. Feito: a janela guarda o estado (conta, texto, modo, filtro, lista, item) e a reabre ao fechar a conversa aberta por ela; outro Esc fecha. Abrir outra conversa limpa o retorno. Sem teste ao vivo.

## Som de limite de lista (10/11/2026)

Pedido: som ao chegar no começo ou no fim de uma lista e continuar apertando seta para cima ou para baixo. Ele pediu que valha para todas as listas. Feito por um filtro de eventos do wx (`interface/limite_de_lista.py`, instalado em `__main__`), que vê a tecla antes do controle em qualquer janela e toca sem consumir a tecla; reconhece ListBox, CheckListBox, ListCtrl, a lista visual, Choice e RadioBox, e deixa árvores de fora (as setas mudam de nível). Como evento de som `limite_da_lista` (toque curto e grave, um arquivo por pacote da casa; mexível em Sons). Só seta pura: Shift, Ctrl e Alt não tocam, nem lista vazia. Segurar a seta no fim repete o som a cada repetição de tecla. Sem teste ao vivo.

### Retorno de teste (10/11/2026): Esc na busca global e som de limite

Confirmado ao vivo: na busca global do Telegram, a janela de resultados não some com um Esc só (volta ao abrir o resultado e fecha no segundo), como pedido; e o som de início e fim de lista toca. Ainda sem teste ao vivo: a transcrição que não some ao regravar a mensagem, o silêncio de avisos ao gravar voz e a legenda de voz no Telegram.

Retorno posterior (10/11/2026): a transcrição não desapareceu desde a correção, mas ainda não houve regravação forçada; seguir observando. Se sumir de novo sem a linha "transcrição/descrição da IA mantida" no log, a causa é outra.

Retorno (10/11/2026): confirmado ao vivo. Com a transcrição já feita, ele fechou e reabriu o Aurora Social e reabriu o chat para chegar à mensagem (o que recarrega o histórico e regrava as mensagens); a transcrição continuou lá. Caso fechado; reabrir só se sumir de novo sem a linha "transcrição/descrição da IA mantida" no log.

## Copiar mídia baixa antes (10/11/2026)

Pedido: o atalho de copiar a mídia deve baixá-la. Antes avisava "ainda não foi baixada, aperte Enter". Agora `_copiar_conteudo` guarda a mensagem em `_copia_pendente`, usa o mesmo caminho do Enter (`_abrir_midia(abrir=False)`: pergunta de tamanho, progresso, Esc cancela) e, quando o evento de download chega, copia sem abrir a mídia. Erro e cancelamento limpam a pendência. Vale também para o item "Copiar" do menu de contexto. Sem teste ao vivo.

## Não lida que ficava no celular: mensagem apagada pelo autor (10/11/2026)

Relato: com a opção de manter as mensagens apagadas pelo autor ligada, a conversa lida no Aurora Social seguia com "1 não lida" no celular. O Aurora Social só mandava o recibo de leitura (`mark_read`); para uma mensagem que o autor apagou, o celular não limpa a marca com esse recibo. Correção cirúrgica: se entre as mensagens lidas há uma `apagada_pelo_autor`, manda também o aviso de estado `markChatAsRead` (coleção regular_low, o mesmo caminho do arquivar). Leitura comum fica como estava, pois funciona. Causa deduzida; sem teste no celular. Se não resolver, o log mostra a linha "conversa lida avisada ao celular pelo estado: aceito/não aceito" e o próximo passo é conferir se a coleção estava fora de sincronia.

## Não lidas no celular que o Aurora Social não tem (10/11/2026)

Relato: uma conversa comercial aparece no celular com duas não lidas e o Aurora Social tem só uma mensagem (de 09/11). O log não tem nenhum evento dessa conversa depois dela (nem guardada, nem sem conteúdo, nem repetida, nem falha de decifragem): nada chegou ao tratamento de mensagens, então nada foi escondido. Duas ideias examinadas e descartadas: (1) a busca de histórico sob demanda só traz mensagens ANTERIORES à âncora (documentação do `request_history_sync`), então não recupera mensagens mais novas que a última guardada; (2) o Aurora Social não conhece a contagem de não lidas do celular para mensagens que nunca recebeu, então não há como disparar a busca por isso. Hipótese aberta: o celular conta como não lida o aviso de mensagem apagada pelo autor, e o Aurora Social só recebeu o aviso de apagar de mensagens que nunca recebeu (o log tem vários "apagada de uma mensagem que não está guardada"). Mudança feita: esse log agora traz id e conversa, para conferir na próxima vez. "contou" no log de sincronia é o total de itens da fila (mensagens, avisos e recibos), não as não lidas.

Correção (10/11/2026): as duas não lidas da conta comercial eram duas fotos que o leitor do iPhone leu como "carrossel, duas fotos", ou seja, mídia de conta comercial, não aviso de apagar. A hipótese da mensagem apagada fica de lado para este caso. O log segue sem nenhum evento dessa conversa: o whatsmeow não entregou nada ao Aurora Social (o Aurora Social trata álbuns e mensagens interativas, e registra o que descarta). Próximo passo: ligar "Registro técnico detalhado do WhatsApp" (Avançado) e esperar nova mensagem de conta comercial para ver se o pacote chega.

## Buscar canais do WhatsApp (10/11/2026)

Pedido: buscar canais do WhatsApp que a conta ainda não segue. O whatsmeow e o neonize não têm a busca (só seguir, ler por convite e listar os seguidos), e a nossa DLL não tinha consulta MEX genérica. Decisão aprovada: portar o `SendMexIQ` do projeto de referência para a nossa DLL. Feito como arquivo novo da variante chamadas (`canais_mex.go`, `NewsletterMex`, JSON de volta, `FreeString`), chamado por ctypes como o pedido de mídia ao celular: assim os `.py` do neonize não mudam. Consultas (ids do WhatsApp Web, lidos por CDP em 04/11): busca 26301059626252132, recomendados 25806748772361516, lista por visão e categoria 26125047313831973. Risco aceito: esses ids podem mudar, e ainda não rodaram numa conta real; se o WhatsApp recusar, a janela mostra o motivo e o log tem "busca de canais: consulta ... falhou". Alternativa se os ids de web não valerem para este tipo de aparelho: testar os ids que o whatsmeow guarda para mobile e desktop. A janela segue o modelo da busca global do Telegram; seguir usa a confirmação já existente de grupos e canais e põe o canal na lista sem esperar a primeira mensagem. Sem teste ao vivo. A DLL é instalada por `Backup/instalar-dll-com-busca-de-canais.cmd` (com o Aurora Social fechado), que guarda a anterior.

### Primeiro teste da busca de canais (10/11/2026): "400 Bad Request"

Os ids do WhatsApp Web (versão mais nova que a que o Aurora Social declara ao WhatsApp) foram recusados com `graphql error: 400 Bad Request (CRITICAL)`. A tabela `argo/name-to-queryids.json` do whatsmeow pinado (da versão que o Aurora Social declara) traz outros ids: NewsletterDirectorySearch 8422355807877290, NewsletterSearch 9006011396096776, NewsletterDirectoryList 8629852843766813, NewsletterRecommended 27256776790637714. Mudança: `pedidos()` devolve uma lista de candidatas (cada id com e sem `fetch_status_metadata`, porque variável que a consulta não conhece também gera 400), o provedor tenta em ordem, passa para a próxima só quando o WhatsApp recusa (timeout e falta de conexão não insistem) e lembra a que deu certo. As variáveis das consultas novas são as do WhatsApp Web; se também falharem, o log mostra cada tentativa e o campo esperado da resposta ("chaves: ..."). Só Python; a DLL não muda. Sem teste ao vivo desta correção.

Retorno (10/11/2026): confirmado ao vivo. Com os ids da tabela do whatsmeow a busca de canais do WhatsApp funcionou: ele achou canais e seguiu um. Os ids do WhatsApp Web ficam só como último recurso.

Retorno (10/11/2026): a busca por texto funcionou (10 resultados, consulta 8422355807877290), mas a consulta própria de recomendados foi recusada com 400 nos três ids e nas duas variantes. Mudança: sem texto, categoria nem visão, a lista do diretório em RECOMMENDED vem primeiro (da mesma família da busca, que funcionou); a consulta de recomendados ficou como reserva, com limite 20 e também sem `country_codes`. As listas por visão e categoria usam só a lista do diretório. Falta teste ao vivo desta mudança.

Retorno (10/11/2026): a lista do diretório em RECOMMENDED também foi recusada (400) em todas as combinações; só a busca por texto funciona. Hipótese: as consultas de lista e de recomendados não aceitam `country_codes` vazio e/ou `start_cursor` nulo (a busca por texto não usa nenhum dos dois). Mudança: as listas passam a tentar o país da conta (derivado do prefixo do telefone: 55 vira BR, 351 vira PT...) e o `start_cursor` ausente, nulo ou vazio, com e sem país; a consulta de recomendados também com o país. O log de cada tentativa recusada agora traz as variáveis enviadas. Falta teste ao vivo. Se ainda falhar: o log deixa ver o que foi tentado; o próximo passo seria uma última alternativa pela busca por texto com a categoria.

Retorno (10/11/2026): confirmado ao vivo. Texto vazio com "Recomendados" funcionou na primeira tentativa (30 canais, consulta 8629852843766813, sem recusas antes): a lista do diretório precisa do país da conta em `country_codes` e do `start_cursor` ausente. O que ficou sem teste: "Em alta", "Populares", "Novos", filtro de categoria e "Copiar o link".

Retorno (10/11/2026, pelo log): às 19:05, 19:06 e 19:06 houve três buscas, todas com 30 resultados na primeira tentativa (consulta 8629852843766813) e nenhuma recusa, inclusive as outras combinações que ele testou. O log não dizia qual lista ou categoria era cada uma; a linha agora traz "com/sem texto, categoria X, lista Y".

## Ver mais nos canais do WhatsApp (10/11/2026)

O limite de 30 por busca era escolha do Aurora Social (o código aceita até 50), e a janela só lia a primeira página. Pedido: botão para ver mais, repetidamente, até o WhatsApp não devolver mais nada. Feito com a paginação do próprio WhatsApp: a lista do diretório responde com `page_info` (`endCursor`/`startCursor`, segundo a tabela de tipos do whatsmeow), e o `endCursor` volta como `start_cursor` do pedido seguinte. O botão guarda o pedido da última busca (conta, texto, categoria, lista), então mudar um campo da janela não muda o que "Ver mais" continua. Acrescenta sem repetir canais já na lista; termina quando a página não traz canal novo, o cursor não muda ou não vem cursor. As páginas seguintes usam direto o formato que valeu na primeira (lembrado com o id, as variáveis sem cursor e a forma de mandar o cursor), em vez de repetir as dezenas de tentativas. Não vi uma resposta real com `page_info`: se a paginação não aparecer, o log da primeira página mostra "próxima página: não (chaves: ...)" e dá para ajustar. Para a busca por texto, não sei se a resposta tem `page_info`; o log também dirá. Sem teste ao vivo.

Retorno (10/11/2026): ele não achou o botão "Ver mais". Dois motivos. (1) O botão ficava desligado sem cursor, e botão desligado sai da ordem do Tab e do leitor de tela. Agora fica ligado depois de qualquer busca e, ao apertar sem cursor, diz "O WhatsApp não informou a próxima página desta lista." (no fim, "Não há mais canais."). (2) O log da lista de recomendados (19:20) mostrou `page_info` e `result` na resposta, mas "próxima página: não": o `page_info` veio sem um cursor que o Aurora Social reconhecesse. O leitor agora aceita qualquer campo com "cursor" e "end" no nome e trata `hasNext...` falso como fim; o log passa a trazer o conteúdo do `page_info` (cursores encurtados). Falta ele repetir a busca para eu ler esse conteúdo.

Retorno (10/11/2026, pelo log): "Ver mais" funciona. Às 19:23, em Esportes com a lista Populares, vieram quatro páginas seguidas de 30 canais (120), com "próxima página: sim" em todas. A lista de recomendados sem categoria devolveu `page_info` sem cursor reconhecível ("próxima página: não", chaves page_info e result): pode ser uma lista de uma página só no WhatsApp, e o novo log do `page_info` dirá. Ele não achou o botão porque os botões ficavam antes da lista na ordem do Tab (só o atalho Alt+M o alcançava): os botões de ação foram para depois da lista. Pendente: confirmar ao vivo a nova ordem e ler o `page_info` dos recomendados.

Retorno (10/11/2026, pelo log): ele avançou algumas páginas mas não "infinitamente". O log mostra: Esportes/Populares deu 4 páginas de 30 com cursor; os recomendados sem categoria voltam com `endCursor=None` (uma página só, limite do WhatsApp, não do Aurora Social); a busca por texto devolveu 0 resultados na primeira página com `endCursor` preenchido, e depois 3 resultados também com cursor. Ou seja: o WhatsApp filtra a busca depois de paginar, e uma página pode vir vazia com cursor para a seguinte. A janela parava em página sem canal novo; agora atravessa até 8 páginas vazias seguidas (`PAGINAS_VAZIAS_SEGUIDAS`), na primeira busca e no "Ver mais". Falta teste ao vivo.

## Ver mais na busca global do Telegram (10/11/2026)

Pedido, depois do "Ver mais" dos canais do WhatsApp: algo do tipo no Telegram. Limites que existiam: 30 pessoas/grupos/canais (`contacts.SearchRequest`, sem paginação no Telegram), 50 mensagens e 50 posts, sem aviso de corte. Feito para mensagens e posts: a janela guarda o pedido (conta, texto, modo, filtro) e o cursor devolvido, e "Ver mais" acrescenta a página seguinte sem repetir resultados; termina quando a página não traz resultado novo ou não há cursor. O cursor é (taxa da resposta, conversa da última mensagem, id da última), como no iterador do Telethon; não há cursor quando a página veio menor que o limite ou a resposta não é uma fatia. As mensagens deixaram de usar `iter_messages` e passaram a usar a requisição direta, para poder continuar de onde parou. Botões de ação depois da lista (mesma razão dos canais: o Tab da lista precisa chegar a eles). Os posts públicos têm limite diário do Telegram e cada página conta como uma busca. Sem teste ao vivo; o log novo da busca global (conversas, mensagens, posts, "mais: ...") ajuda a conferir.

Retorno (10/11/2026): uma busca de canais do WhatsApp por categoria foi até 150 resultados (cinco páginas de 30); ele considerou suficiente. A busca que veio sem resultado, ele entende que realmente não tem resultado. Busca de canais do WhatsApp considerada pronta pelo uso dele; falta só ele testar o "Ver mais" do Telegram.

Retorno (10/11/2026): o "Ver mais" da busca global do Telegram funcionou ao vivo: ele avançou algumas páginas até 109 itens e considerou suficiente ("dificilmente alguém vai navegar tão a fundo"). Aprovado.

Retorno (10/11/2026): copiar mídia baixando antes confirmado ao vivo, inclusive no caso difícil: a mídia já tinha expirado no WhatsApp, o Aurora Social a pediu ao celular, baixou e copiou.

Retorno (10/11/2026): aviso de fim do F5 confirmado ao vivo: fala o início e, ao terminar, avisa a conclusão (o texto no código é "Conversas atualizadas."; ele o resumiu como "atualização concluída"). O som de tarefa pronta e a falha por 30 s ficaram sem relato.

Retorno (10/11/2026): confirmado ao vivo: durante a gravação de voz o Aurora Social fica em silêncio (sem som nem fala de avisos de mensagens).

Retorno (10/11/2026): no teste da legenda de áudio no Telegram, "a legenda nem está ficando". O log mostra dois envios como áudio (20:02 e 20:03) sem mensagem de texto separada, ou seja, a legenda foi junto do arquivo. Achado: `conteudo()` e `conteudos_copiaveis()` escondiam a legenda de qualquer mensagem de voz (regra herdada do WhatsApp, onde voz não tem legenda); corrigido. Não explica um áudio comum sem legenda na linha: falta ele dizer o que vê e onde (no Aurora Social ou no Telegram do celular). Pergunta dele: "mensagem de voz tem legenda?" Resposta dada: no WhatsApp não; no Telegram a API aceita, mas os aplicativos não oferecem escrever legenda ao gravar voz e nem todos a mostram.

Causa achada (10/11/2026): conferindo pelo próprio bot (getUpdates), os dois envios de 20:02 e 20:03 chegaram ao Telegram como mensagem de VOZ com legenda ("legenda de teste", "outro teste"). O Telegram classifica o .ogg colado como voz, mesmo sem o atributo de voz. Logo a legenda existe e foi entregue; o Aurora Social escondia a legenda de toda mensagem de voz (corrigido no `conteudo()` e em `conteudos_copiaveis()`). Resposta à pergunta dele: sim, mensagem de voz do Telegram pode ter legenda; a do WhatsApp não. Falta ele reabrir o Aurora Social e conferir.

Retorno (10/11/2026): confirmado ao vivo: depois de reabrir o Aurora Social, as legendas das mensagens de voz enviadas ao bot do Feedback aparecem na linha. Legenda de voz e áudio no Telegram aprovada.

## Botões que levam a robôs não iniciam a conversa (relato de 10/11/2026, versão 2026.11.09.0)

Relato: numa mensagem com botões que direcionam a robôs do Telegram, não foi possível iniciar a conversa com eles (~21:10). O log do relato (três arquivos) não tem nada do clique: às 21:09 a conversa do canal foi aberta (166 mensagens, "não achei um @usuário mencionado") e depois só há WhatsApp. Sem "conversa aberta" de robô, sem erro "resolver o @ de um link", sem "Não encontrei @..." — ou o clique não chegou ao tratamento de links, ou o botão não é do tipo endereço (retorno de chamada, "mudar para o modo inline", aplicativo web). O Aurora Social entende https://t.me/robô, ?start=, ?startgroup=, tg://resolve e telegram.me; não entende "t.me/robô" sem esquema. Quando abre o robô sem `start`, só abre a conversa vazia, sem enviar /start (pode parecer que não iniciou). Mudança feita: o log passa a registrar cada link aberto (esquema, host, se tem caminho e parâmetros, se o Aurora Social o entende), se não havia conta conectada e o resultado da busca do @usuário (achou ou não, robô, com start ou não). Próximo passo: pedir a ele o que o Aurora Social falou ao apertar o botão e o nome do canal; reler o log depois de nova tentativa.

Retorno (10/11/2026) sobre os botões que levam a robôs: pelo áudio de demonstração do relatante, ao acionar o botão (que chegou pelo Tab) o Aurora Social avisou que não localizou o usuário. Então o clique chegava ao tratamento de links e a busca do @ falhava (`get_entity`); o log do relato não tinha o erro por ter sido gravado antes do teste. No mesmo canal o log mostra duas buscas de @ de menções falhando ao abrir a conversa (ValueError e UsernameInvalidError), o que combina com robôs apagados ou com nome trocado. Mudança: a fala passa a dizer o motivo (nome que não existe, nome inválido, espera do Telegram, sem resposta) e o log traz o tipo do erro. Falta saber o @ que ele ouviu: se for um robô que existe, é defeito; se não existir, os botões do canal apontam para robôs que sumiram.

Causa achada (10/11/2026) dos botões que levam a robôs: o Telegram mostra todo link `t.me/nome` de uma mensagem como o botão "Entrar em @nome (grupo ou canal)", e a prévia do "Entrar" recusava quando o nome era de um robô ou de uma pessoa ("Este endereço é de uma pessoa ou de um bot, não de um grupo ou canal") ou dizia "O convite não vale mais" quando o Telegram falhava. Os dois robôs do relato existem (páginas públicas do Telegram). Correção: o botão passa a "Abrir ou entrar em @nome"; se o nome é de pessoa ou robô, abre a conversa pelo caminho dos links de @usuário; num robô sem conversa e sem `start`, pergunta se quer iniciar e envia /start (`StartBotRequest` com parâmetro vazio). A fala "Não encontrei @nome" também ganhou o motivo. Sem teste ao vivo; os botões de dentro do robô (retorno de chamada) responderam no teste do dono do projeto, então não são o problema.

Retorno (10/11/2026): o dono do projeto ficou sem entrar num grupo "dia desses" porque o Aurora Social disse que o convite expirou, e agora entende que podia ser o mesmo defeito dos botões de robô. Em `_previa` (Telegram) qualquer exceção virava "O convite não vale mais ou foi cancelado". Corrigido com `motivo_do_convite`: expirado, link inválido, nome que não existe, grupo privado, espera do Telegram, sem resposta, ou o nome do erro; só `InviteHashExpiredError` diz que expirou. O caso dele não está no log (os logs guardados começam em 07/11). O mesmo texto genérico segue nas prévias do WhatsApp (`_previa_do_grupo`, `_previa_do_canal`); pode ser tratado se aparecer caso.

Retorno (11/11/2026): "Enviar contatos..." (versão 2026.10.30.0, WhatsApp e Telegram) foi testado ao vivo por ele; ele só tinha esquecido de confirmar. A data do teste não é conhecida. Ele não detalhou o que viu (um ou vários, digitar contato, Enter na mensagem enviada), então não se sabe quais desses casos foram vistos. O CHANGELOG da 2026.10.30.0 ainda diz "Sem teste ao vivo" (história da época; não reescrito).

Causa achada (11/11/2026, pelo áudio do Wanderley): os botões que ele aciona com Tab são de menção (@musicaparatodobot e @LibrosParaTodosBot, dois robôs que existem) e a fala é "Não consegui localizar esta pessoa.", que sai de `_abrir_conversa_da_mencao` quando a menção não tem id. O id vem de `get_entity` ao carregar a conversa; no log dele a busca falhou (ValueError e UsernameInvalidError, uma em cada abertura) e a falha fica guardada na sessão. Não era o botão "Abrir ou entrar" (nenhuma linha de prévia no log). Correção: menção sem id mas com @ resolve de novo na hora, pelo caminho dos links (diz o motivo, abre o robô e oferece o /start). O log da falha passa a dizer o tamanho do @, se é só ASCII e se termina em "bot", sem gravar o nome. A causa de o `get_entity` falhar com robôs que existem segue desconhecida. Sem teste ao vivo.

## Quedas curtas do WhatsApp: avisar só depois de 10 s (11/11/2026)

Relatos de várias pessoas. Os logs (dele, de outro relato e do Wanderley, 63 quedas) mostram o servidor fechando a conexão (EOF, às vezes com fim de stream e 503) e a volta em ~1 s; o Wanderley tem também quedas por rede (`read tcp`), algumas de 22 a 158 s. Duas quedas dele coincidiram em até 5 s com as de outras duas pessoas (10/11 19:46:37 e 19:46:39; 09/11 19:56:04 e 19:56:09), o que indica evento do servidor, mas são só 2 casos. Decisão dele: avisar (som e fala) só se a queda passar de 10 segundos, e registrar cada queda no log com duração, causa provável e quanto tempo a conexão tinha ficado no ar. Prazo fixo em `SEGUNDOS_PARA_AVISAR_QUEDA`, sem opção na janela. Vale para WhatsApp e Telegram. Sem teste ao vivo. Para confirmar a hipótese do servidor: pedir logs de um mesmo dia a mais pessoas e comparar as horas das linhas "queda do WhatsApp".

## Ver as publicações de um canal antes de seguir (11/11/2026)

Sugestão do Wanderley (relato de 11/11): na busca de canais do WhatsApp, abrir o canal para ter ideia do conteúdo antes de seguir. O neonize tem `get_newsletter_messages(jid, quantas, antes)`, que o Aurora Social não usava. Feito: botão "Ver publicações" na janela de busca, que lê as 15 últimas, mostra o tipo e o texto ou a legenda numa janela de leitura (sem baixar mídia) e deixa o "Seguir o canal" para depois. Dúvida em aberto: o WhatsApp pode recusar a leitura de canal que a conta não segue; nesse caso a fala traz o motivo e o log o erro, e a ideia cai (alternativa seria seguir, ler e largar, o que avisa o dono do canal). Sem teste ao vivo.

Retorno (11/11/2026): ele viu publicações de canais pelo botão "Ver publicações" (funciona com canais que a conta não segue; o WhatsApp devolveu as publicações). Pedido: ao dar Esc na leitura, voltar para os resultados, como na busca global do Telegram. Feito: ao fechar a leitura, a lista de resultados recebe o foco, no mesmo canal que estava escolhido (antes o foco ficava onde o sistema deixasse, em geral o botão). Sem teste ao vivo desta parte.

## NVDA lendo a linha da voz por cima do áudio (11/11/2026)

Relato dele e de outras pessoas: ao dar Enter numa mensagem de voz, o NVDA fala a linha em foco (quem, ouvida, hora), não a fala do Aurora Social, e ele aperta Control para escutar o áudio. Causa mais provável, lendo o código: na primeira audição `_marcar_ouvida` refazia a lista, e a troca de texto do item em foco (`wx.ListBox.SetString`) faz o NVDA ler o item de novo. Decisão: adiar a troca da linha da mensagem em foco até a seleção sair dela (`_preencher_mensagens(adiar=...)`, `_texto_adiado`, `_ao_selecionar`); a fala do próprio Aurora Social ("Tocando mensagem de voz de...") continua. Se a causa for outra, o sintoma persiste numa voz já ouvida (que não troca texto nenhum): o teste dele distingue as duas. Plano B: `nvdaController_cancelSpeech` pouco depois do Enter. Sem teste ao vivo.

## Mensagens agendadas, primeiro no Telegram (11/11/2026)

Sugestão de usuários (e ideia antiga dele). O Telegram agenda no servidor (`schedule_date`): a mensagem sai na hora marcada com o Aurora Social fechado, e dá para listar, mudar o horário e cancelar. O WhatsApp não tem isso; só o Aurora Social poderia enviar, e só aberto e conectado na hora. Decisão dele: começar só pelo Telegram. Primeira versão só com texto (mídia agendada exigiria guardar o arquivo). Entradas no menu Mensagem: "Agendar a mensagem digitada..." (Ctrl+Shift+P, livre) e "Mensagens agendadas...". Data e hora digitadas em campos de texto (hoje, amanhã, dia/mês/ano; 14:30, 9, 9h15), com mínimo de 1 minuto à frente e máximo de 1 ano. Falta decidir, para o WhatsApp: se a mensagem sai ao abrir o app depois da hora ou só avisa (minha sugestão: avisar e perguntar). Sem teste ao vivo.

Retorno (11/11/2026): mensagens agendadas do Telegram confirmadas ao vivo por ele, com o Aurora Social aberto e com o Aurora Social fechado na hora do envio. Ele não detalhou se testou também ver a lista, mudar o horário e cancelar, nem o aviso do aplicativo do celular; não se sabe, então esses pontos seguem sem confirmação.

## Conversas do Telegram que não ficavam lidas no celular (11/11/2026)

Relato dele: algumas conversas do Telegram não são marcadas como lidas no celular ao abrir no Aurora Social. Sem detalhe de quais. Lendo o código, três lacunas plausíveis: mensagem recebida na conversa aberta com a janela sem foco (a contagem daqui zerava e a conta nunca era avisada), menções/reações não lidas e o ponto de "marcada como não lida" (o `send_read_acknowledge` simples não os limpa) e a abertura só avisar quando a contagem daqui era maior que zero. Corrigidas as três; o log passa a dizer o que foi limpo. Não sei qual delas era o caso dele: se continuar, pedir o nome do tipo de conversa (grupo, canal, fórum, particular) e o log da hora. Grupos com tópicos (fórum) não foram mexidos. Sem teste ao vivo.

### Agendadas no WhatsApp (11/11/2026)

Ele testou agendar no WhatsApp e o programa só falava que o serviço não agenda; a segunda etapa não existia. Feito, com as duas decisões dele: ao abrir depois da hora, **avisar e perguntar** (enviar agora, descartar ou deixar na lista) e **frase na própria janela** de agendar dizendo que o Aurora Social precisa estar aberto e conectado. O banco guarda a mensagem (`agendadas`); uma conferência a cada 15 s envia o que chegou na hora (tolerância de 2 minutos). Limite aceito: sem o programa aberto e conectado, nada sai. Só texto. Sem teste ao vivo.

Retorno (11/11/2026): um canal do Telegram (ele seguidor, 2160 seguidores) continuou não lido no celular mesmo depois de aberto no Aurora Social, já com a correção das três lacunas. O log mostra aberturas de conversas do Telegram com não lidas sem a linha "leitura confirmada ao Telegram" (só uma apareceu na sessão), e uma abertura com 0 não lidas daqui. Hipótese: a contagem daqui pode estar defasada (canal, mensagem que chegou por outro caminho) e a leitura só era confirmada quando a contagem era maior que zero. Mudança: abrir qualquer conversa do Telegram (menos status) sempre confirma a leitura (`precisa_de_leitura`, pedido barato), e o log passa a registrar também o pedido ("pedido de leitura ao Telegram: tipo, N não lidas aqui"), o que mostra se o pedido saiu e qual era a contagem. Não achei por que algumas aberturas com não lidas não registraram a confirmação; se continuar, o log novo (pedido sem confirmação = falha silenciosa) dirá. Sem teste ao vivo.

Retorno (11/11/2026, à tarde): canais e grupos com tópicos. Canais: o Telethon mandava `channels.ReadHistory` com `max_id=0`; agora vai até a última mensagem do servidor, e o log diz como a conversa ficou no servidor ("servidor depois da leitura: N não lidas..."). Tópicos: só eram lidos se houvesse mensagem do tópico guardada aqui; agora `_ler_topicos` lê até a última mensagem de cada tópico no servidor, com menções e reações. Mesmo assim o celular continuou contando: o log mostrou o tópico lido no servidor e o **diálogo do grupo** ainda com 50 não lidas ("tópicos com não lidas: nenhum"). Ler um tópico não zera a contagem do grupo e só gera o aviso de "tópico lido", que clientes de terceiros que mostram o grupo como uma conversa só (no celular ele usa um desses) não entendem. Mudança: com todos os tópicos lidos, o Aurora Social lê também o grupo inteiro até a última mensagem (`_conferir_grupo_de_topicos`); com algum tópico pendente, não lê, para não esconder o que não foi lido.

- **Verificado ao vivo pelo responsável (11/11/2026):** o grupo com tópicos ficou sem não lidas no celular assim que ele abriu no Aurora Social (log: "grupo com tópicos lido como um todo: agora 0 não lidas"). Ele observou também que cada aplicativo (celular, Telegram para Windows) acompanha a leitura no seu tempo; o critério combinado é a linha do log: se o servidor diz 0, a diferença é do aplicativo. **Não verificado:** "Marcar a conversa como lida" no grupo com tópicos pela lista, tópico com menções e reações, e o canal TJR FREE #2 com a correção do `max_id`.

## Fixar e desafixar conversa individual no iPhone (12/11/2026)

- **Sintoma:** fixar pelo Aurora Social refletia no iPhone, mas desafixar não, só em conversas individuais; em grupo funcionava. O log mostrava os dois avisos `pin_v1` aceitos pelo servidor, com endereço `@s.whatsapp.net`.
- **Correção:** o aviso de fixar e desafixar de conversa individual vai também no endereço `@lid` (dois lançamentos no mesmo envio), quando o `@lid` é conhecido. Grupos seguem como antes.
- **Verificado ao vivo pelo responsável (12/11/2026):** fixar e desafixar conversa individual agora refletem no iPhone.
- **Junto:** arquivar uma conversa fixada no WhatsApp agora também a desafixa (celular e Aurora Social), como faz a biblioteca de referência. Sem teste ao vivo.

## Arquivadas individuais: leitura do armazém pelo LID primeiro (12/11/2026)

- **Sintoma:** de 4 conversas individuais arquivadas pelo iPhone, só 2 ficaram arquivadas no Aurora Social. O log mostrava os 4 avisos aplicados e, 8 s depois, "arquivadas conferidas: 2 conversas mudaram de lugar" (a conferência desfazia).
- **Causa:** `_ajustes_no_celular` lia o armazém primeiro pelo número; o iPhone grava sob o `@lid`, e um registro antigo sob o número dizia "não arquivada".
- **Correção:** o `@lid` é consultado primeiro, o número só se não houver `@lid`. Vale também para fixada e silenciada.
- **Verificado ao vivo pelo responsável (12/11/2026):** ao reabrir o Aurora Social com a correção, as conversas que já estavam arquivadas no celular e apareciam fora do lugar no Aurora Social foram para arquivadas sozinhas.
- **Silenciar (12/11/2026):** verificado ao vivo pelo responsável: silenciar e reativar o som de conversa individual refletem no iPhone com o aviso nos dois endereços. Favoritar mensagem, apagar para mim, marcar como lida pelo estado, limpar e apagar conversa foram para os dois endereços sem teste ao vivo.

## Trancar e destrancar pelo Aurora Social, para teste (12/11/2026)

- A decisão de 23/10 (trancar só pelo celular) foi suspensa a pedido do responsável, para testar se o aviso chega ao iPhone. Item "Trancar ou destrancar a conversa (WhatsApp)" no menu Conversa e no menu de contexto; sem atalho e sem seleção em massa.
- Aviso `lock` (`LockChatAction`), coleção `regular_low`, versão 5, índice `["lock", jid]`, enviado nos dois endereços (número e `@lid`). Formato do Baileys, ainda não confirmado no iPhone.
- **Pendente:** teste ao vivo dele. Se o iPhone ignorar, o item sai e vale de novo "só pelo celular".
- **Verificado ao vivo pelo responsável (12/11/2026):** trancar e destrancar pelo Aurora Social refletem no iPhone. A funcionalidade fica; a decisão de 23/10 (só pelo celular) está revogada.
- **Onde fica (12/11/2026, pedido do responsável):** a função de trancar e destrancar fica só na janela de detalhes da conversa (botão); fora do menu Conversa e do menu de contexto.

## Cabeçalho de idiomas do bot tradutor (12/11/2026)

- O @traduciendobot põe uma linha "idioma → idioma" antes da tradução. O Aurora Social a tira (`nucleo/ia/cabecalho_de_bot.py`) só quando é um cabeçalho curto, sem pontuação de frase, e sobra texto depois.
- **Verificado ao vivo pelo responsável (12/11/2026):** a linha deixou de aparecer.

## Erro de conexão por conflito de importação (12/11/2026)

- 13:00:43: `_DeadlockError` ao importar o neonize em threads diferentes na abertura; o erro virou o alerta "Erro na conexão do WhatsApp" e a reconexão automática funcionou 2 s depois.
- `eventos_do_neonize()` importa sob uma trava (`_TRAVA_IMPORTACAO`) com até 3 tentativas. Como há muitas outras importações do neonize fora da trava, `_uma_conexao` também repete em silêncio (até 3 vezes, 0,5 s) quando o erro é de deadlock; só depois das tentativas aparece o alerta. Outros erros mostram o alerta na hora.
- Sem teste ao vivo: procurar no log "conflito de importação ao conectar".
- **Novidades:** por decisão do responsável, isso não entra na janela de novidades (o usuário comum não percebe); fica só aqui.

## Verificado ao vivo pelo responsável: favoritar mensagem (12/11/2026)

- Favoritar e desfavoritar mensagem (aviso de estado `star` nos dois endereços, número e `@lid`) refletem no celular e no Aurora Social.

- **Arquivar conversa fixada (12/11/2026):** o responsável confirma que é o comportamento já conhecido do WhatsApp: ao ser arquivada, a conversa deixa de ser fixada. O Aurora Social faz o mesmo (desafixa no celular e na lista).

- **Marcar como lida pelo estado (12/11/2026):** o responsável vê no dia a dia que ler a conversa no Aurora Social a deixa lida no iPhone; funcionando bem.

- **Pendentes de teste por falta de caso real (12/11/2026):** respostas a convites de evento (`encEventResponseMessage`) e detalhes de pagamento/pedido de empresas dependem de receber uma mensagem assim; o responsável testa quando chegar uma.

- **Limpar no iPhone não limpou no Aurora Social (12/11/2026):** não era falha. O aviso chegou (log "conversa limpa no celular: mantida aqui") e a opção `manter_apagadas_no_celular` estava marcada, que de propósito ignora limpeza e exclusão feitas no celular. Com ela desmarcada vale (confirmado ao vivo em 08/11).

- **Sem teste ao vivo, vão para os usuários (12/11/2026):** apagar só para mim e limpar/apagar conversa individual pelo Aurora Social (dois endereços), além de eventos e pagamentos. O responsável decidiu deixar que os usuários testem e relatem.

- **Lentidão com milhares de conversas (14/11/2026):** medido com 4.060 conversas e 187 mil mensagens (cópia do banco de um usuário). Três causas, todas na thread da janela, que o leitor de tela sente como "pensando": (1) recriar a lista de conversas num `wx.ListCtrl` comum levava 6 a 7 s (cada inserção gera eventos que o NVDA processa) e a troca de filtro, que ajustava a lista uma linha por vez (`Delete`/`Append`, ~1,2 ms cada), 2 a 3 s; (2) `Banco.nome_do_remetente` não tinha índice e varria as mensagens da conta (170 ms por chamada) a cada remetente desconhecido, e `_previas_prontas` fazia dezenas dessas chamadas na abertura (18,6 s). Soluções: `ListaDeTextos` virtual (`LC_VIRTUAL`) com `Atualizar` em bloco (50 ms e 5 a 70 ms) e o índice `mensagens_por_remetente` (0,75 ms por chamada; criado em `_atualizar_esquema`, depois de a coluna existir, para bancos antigos). `seguro` agora registra no log "lento: <tratador> demorou N s" quando passa de 0,2 s: foi assim que a causa (2) apareceu. **Limite descoberto:** o nome que o NVDA recebe de um item de `ListCtrl` (virtual ou comum) é cortado em 255 caracteres (testado pelo `IAccessible`); o `ListBox` entrega o texto inteiro. Por isso a lista de MENSAGENS continua `ListBox` (mensagem longa seria lida cortada) e não pode ser virtual; ela custa ~0,5 ms por mensagem (100 por conversa = 50 ms). A lista de conversas cabe no limite (linha mais longa: 69 caracteres). Para aumentar o limite de mensagens por conversa seria preciso carregar por janelas (só as últimas N no `ListBox`). O `iniciar-aurora_social.bat` deixou de rodar `pip list` a cada abertura (0,6 s): só roda quando os componentes são instalados.

## Versão 2026.11.15.0 (15/11/2026): contas em pastas, filtros, backups, som e tela nas chamadas, trancadas

- **Contas em pastas separadas (PR #79 de tadeujrtec):** revisado e corrigido antes de entrar. A caixa "Guardar os dados de cada conta em uma pasta separada" fica em Gerenciar contas e DESMARCADA por padrão (quem atualiza segue com o banco único, sem migração). A pasta personalizada em Configurações saiu (campo da pasta fica ao lado da caixa; vazio = padrão). Mover no mesmo disco só renomeia; entre discos a migração confere o espaço antes. Agendadas do WhatsApp passam a conta. O responsável vê pouca utilidade (só o autor deve usar); **se der problema ou incomodar, retirar o recurso.** Verificado ao vivo por ele: a migração foi e voltou normalmente. A lista "Todos os sons do pacote escolhido" (som da conversa) não foi confirmada por ele.
- **Filtros personalizados e backups:** botão Filtros em Configurações, Interface; backup completo ou seletivo; backup e restauração por conta. Sem teste ao vivo.
- **Som do computador e tela nas chamadas:** WhatsApp e Telegram. A voz do outro lado fica de fora por captura de loopback por processo (exclui o processo do Aurora Social, sem cancelamento). **Verificado ao vivo pelo responsável:** WhatsApp (testado antes) e Telegram (15/11, chamada real: a pessoa viu a tela, ouviu a voz e o leitor de tela; ele ouviu a pessoa). O log do Telegram conta os quadros aceitos e recusados.
- **Aviso falado ao atender:** "Estabelecendo a comunicação" (e repete duas vezes de 4 em 4 s). Verificado ao vivo. O atraso de ~7 s no WhatsApp vem da escolha do relay (ver abaixo); a DLL não foi alterada.
- **Relays das chamadas por aparelho (levantamento 15/11):** as ofertas reais não trazem relay preferencial (fna); a regra de menor RTT entre os relays acerta quase sempre (Android 17 conectou em ~1 s). Falhou uma vez no Android 44.90. Ideia não feita: tentar 2 ou 3 relays em paralelo. Falta dado de Android 12 e iPhone.
- **Botão Iniciar chamada escondido em grupos e canais.** Foco do leitor de tela fica no botão apertado (janela da chamada e detalhes).
- **Trancadas (falha de privacidade apontada pelo responsável):** Esc na lista/busca das trancadas e troca de filtro personalizado escondem na hora; opções novas "esconder ao sair da janela" (ligada) e "esconder depois de N minutos sem teclado" (5; 0 desliga). Sem teste ao vivo.
- **Fim do programa:** `TerminateProcess` no lugar do `os._exit` (processo ficava vivo depois de "encerrado normalmente", suspeita da DLL em Go). Um fechamento conferido depois da mudança: sem processo sobrando. Causa não confirmada. Fora das novidades por ser interno.

## Em preparo, depois da 2026.11.15.0

- **Trancadas sumiam ao usar caixas nativas (16/11/2026):** a pergunta de ortografia ao enviar ("Corrigir / Enviar assim mesmo", `wx.MessageDialog` com rótulos, que vira TaskDialog nativo) e os seletores de arquivo davam `None` em `wx.GetActiveWindow()`, que só enxerga janelas do wx; o vigia de "esconder ao sair da janela" achava que a pessoa saiu e escondia as trancadas (ciclo: digitar o código, enviar, sumir). `_app_ativo` agora, se o wx não acha janela, compara o processo da janela em primeiro plano (`GetForegroundWindow`) com o do Aurora Social. **Confirmado ao vivo pelo responsável (16/11):** janelas abertas dentro do Aurora Social não escondem mais as trancadas. Sem commit. Correção interna: fora das novidades (ou uma linha curta, se ele quiser).
- **Janela de progresso do envio de arquivos grandes (16/11/2026):** o responsável sentiu falta da janela. O código da janela já existia (`_barra_de_transferencia`, abre depois de 1 s) e o log mostrou o motivo: o avanço do upload ficava em 0 o tempo todo (205 MB em 12 s, "último valor lido 0"). Causa na DLL: `EncryptStream` grava por `WriteAt`, que passava direto ao `*os.File` embutido no contador. Corrigido em `transferencias.go` (`WriteAt` e `WriteTo`), com teste Go; DLL nova compilada, **ainda não instalada nem vista ao vivo**. Só vale para o WhatsApp com 8 MB ou mais (`LIMITE_ENVIO_POR_ARQUIVO`); abaixo disso o envio é de uma vez, sem avanço. Telegram já tinha progresso. O envio não tem botão Cancelar (a DLL tem `TransferCancel`, o lado Python não o usa no envio): pendente, só se ele pedir.
- **Chat de voz de grupo e lives do Telegram: levantamento (16/11/2026, sem código):** o responsável pediu para ver o que falta. O py-tgcalls 3.0 já faz os dois: `play(chat_id, ..., GroupCallConfig(auto_start=False))` entra no chat de voz (id negativo, o mesmo `str(utils.get_peer_id(...))` que o Aurora Social usa em `conversa_id`), `get_participants` e o evento `UpdatedGroupCallParticipant` (entrou, saiu, mudo, mão levantada, volume), `ChatUpdate` (chat de voz fechado/iniciado), e o modo `ConnectionMode.STREAM` baixa os segmentos da live por `upload.getFile(InputGroupCallStream)` (`download_stream`, `get_stream_timestamp`). O que falta é nosso: (1) o provedor recusa `chat < 0` em `_comando_de_chamada`; (2) saber se há chat de voz ativo (`full_chat.call` do `GetFullChannel`/`GetFullChat`, mais `GetGroupCall` para título, `rtmp_stream`, `schedule_date`, `participants_count`) e ouvir `UpdateGroupCall`; (3) eventos e janela de participantes (a `EstadoChamada` é de uma pessoa só); (4) mão levantada, que o py-tgcalls não expõe (`EditGroupCallParticipantRequest(raise_hand=True)` direto pelo Telethon) e quem está falando (`active_date` dos updates, também direto). Não verificado, só ao vivo: a mistura do áudio dos participantes na saída (`record`), os quadros de vídeo no modo STREAM e a entrada só como ouvinte (sem microfone). Teste: live pública de canal (uma conta basta); chat de voz com participantes precisa de segunda conta, porque a mesma conta entrando de dois aparelhos derruba um deles.
- **Chat de voz de grupo e lives do Telegram, implementado como recurso experimental (16/11/2026):** em vez de um experimento separado (dependeria de provocar eventos ao vivo), o recurso entra no app, desligado, numa categoria nova das Configurações, **Recursos experimentais**. Regra do responsável: toda caixa dessa categoria, ao ser marcada, mostra uma janela que só fecha com OK dizendo que é experimental e que pode sair do Aurora Social nas próximas versões se o desempenho não for satisfatório. Escopo da 1ª fase: só áudio, sem criar chat de voz. A 2ª fase (mesmo dia, a pedido) acrescentou, cada uma atrás da sua caixa na mesma categoria: quem está falando, aviso de chat de voz iniciado com marca na lista de conversas e vídeo (câmera e tela). A 3ª fase, também a pedido, incluiu o que tinha ficado fora: iniciar um chat de voz (caixa própria; a janela pergunta sempre, porque avisa os membros) e mandar a nossa câmera, tela e som do computador (mesmas rotinas das chamadas 1 a 1, por adaptador). Não sobrou nada fora do escopo; o que falta é teste ao vivo.
- **Chamadas em grupo do WhatsApp e "adicionar participante" (16/11/2026):** a pedido do responsável, como recurso experimental e olhando o WinZapp, que já faz tudo isso. Resposta à dúvida dele: "Adicionar participantes" existe nos DOIS casos no WinZapp, em chamada de grupo (oferece os membros que ainda não entraram) e em chamada individual (oferece os contatos salvos e a chamada vira multiparte). O WinZapp também descobre chamadas em andamento guardando os convites que chegaram e perguntando ao servidor ("lobby") se ainda duram; não lista chamadas iniciadas com o programa desligado. Regras copiadas dele: limite de 32 participantes para ligar, convite repetido para quem foi chamado e não entrou, vídeo de grupo só entrando com a câmera desligada (aqui o grupo é só voz). Três caixas separadas em Recursos experimentais (ligar para grupo e receber; entrar em andamento; adicionar participantes). Fora do escopo desta fase: vídeo em grupo e a lista de chamadas em andamento fora da conversa. Sem teste ao vivo. Ao entrar vai mudo; live e canal de transmissão só ouvem. Sem teste ao vivo: ver o CHANGELOG. Se o desempenho ou o funcionamento não forem bons, retirar o recurso (a caixa, `provedores/chat_de_voz_telegram.py`, `nucleo/chat_de_voz.py`, `interface/chat_de_voz.py` e os trechos em `janela.py`).

- **Filtros personalizados: Contém, Não contém e Editar filtro (17/11/2026):** até aqui o filtro só somava condições. Agora cada filtro tem o que contém (como antes) e o que não contém (`nao_contas`, `nao_tipos`; a conversa que casa com qualquer item sai). No formulário há os botões Contém e Não contém, que abrem cada um a janela com as listas; o botão Editar filtro reabre o formulário preenchido e mantém id e posição. As chaves novas só são gravadas quando há algo marcado (filtros e backups antigos ficam iguais); "Todas" não entra em Não contém; o mesmo item nos dois lados é recusado. **Aprovada ao vivo pelo responsável em 17/11/2026** (janela nova dos filtros personalizados). Sem commit.
- **Aviso "abra o WhatsApp" do estado do celular (17/11/2026):** opção nova "Falar o aviso para abrir o WhatsApp quando o celular não manda o estado" (Interface, Conteúdo falado, ligada). Desmarcada, o aviso fica só na barra de status e no log; as novas tentativas seguem. Sem teste ao vivo.
- **Segunda chamada com outra em andamento, experimental (17/11/2026):** a pedido do responsável, depois de ver como os apps oficiais tratam (WhatsApp: espera de chamada com Recusar e "Encerrar e aceitar", sem colocar em espera; Telegram: a API só tem "ocupado", sem tela de espera confirmada). Antes, o Aurora Social recusava a segunda chamada em silêncio nos dois serviços. Agora, com a caixa "Aviso de segunda chamada (chamada em espera)" em Recursos experimentais (desligada), o provedor guarda a oferta (um só por vez, sem grupo) e publica `ChamadaEmEspera`; a janela abre `DialogoChamadaEmEspera` (sem bloqueio, foco em Recusar). `recusar_espera` recusa só a nova; `aceitar_espera` encerra a atual, espera ela acabar (até 6 s no WhatsApp) e atende a nova sem passar por "tocando". Se a atual acaba antes da escolha, a segunda vira chamada comum (`_promover_espera`). Com ela tocando, os atalhos globais atender/recusar valem para a nova. No Telegram o comportamento da biblioteca para uma segunda chamada recebida (se ela chega como `entrada` com outra ativa e se o `leave_call` da recusada vira "ocupado" para quem ligou) **nao foi visto ao vivo**. Testes com ponte e motor de mentira; sem teste ao vivo, sem commit.

- **Feedback: relato de problema só com logs (17/11/2026):** depois de relatos de defeito sem log que custaram investigação sem ponto de partida, o responsável decidiu que, na janela de Feedback, "Relatar um problema" exige os logs. Com esse tipo escolhido, "Enviar sem os logs" fica desligado (o Tab passa direto), o leitor de tela fala o motivo ao trocar de tipo e o texto "Sobre os logs" ganha a frase. `relatos.enviar` também recusa problema sem logs e sem arquivos de log, mesmo com descrição, então a regra não depende só da janela. Sugestão e dúvida seguem como antes (sem logs vale, com descrição). Só no aplicativo: o Worker que recebe os relatos não recusa e versões antigas continuam podendo mandar sem logs. Fora das novidades e do CHANGELOG, só doc técnica. Testes em `test_relatos.py`; sem teste ao vivo, sem commit.

### Silêncio e fixação que sumiam ao apagar a conversa no celular (17/11/2026)

Relato de um usuário (com logs, versão 2026.11.16.0): ao limpar ou apagar conversas no celular, os grupos silenciados voltavam sem silêncio no Aurora Social, embora o celular continuasse silenciado. Nos logs só aparecem avisos de apagar conversa (em rajadas), nenhum de limpar.

- Causa: ao apagar, a conversa sai do provedor e do banco; a próxima mensagem a recria sem silêncio e sem fixação. A conferência de 60 s (`_conferir_arquivadas`) só aplica o que mudou em relação ao último valor visto (`_ajustes_vistos`, `_arquivada_vista`), e esses valores não eram esquecidos ao apagar. Como o celular seguia igual ao visto, nada era devolvido.
- Correção: `_ao_apagar_conversa` esquece os valores vistos da conversa, e `_conversa()` (que recria a conversa na mensagem nova) lê na hora o silêncio, a fixação e o arquivamento do celular (`_ler_ajustes`, o mesmo código da conferência de 60 s). Assim a conversa já nasce certa, sem esperar a conferência.
- Teste: `test_conversa_apagada_e_recriada_volta_com_o_silencio_do_celular`. Suíte inteira passou. Sem teste ao vivo, sem commit.
- Não confirmado: se o armazém do whatsmeow mantém o silêncio depois do apagar (os logs não mostram o valor). Se não mantiver, a correção não basta e será preciso guardar o ajuste ao apagar.

### Banco danificado e dados em disco externo: conferência e avisos (17/11/2026)

Relato de um usuário que roda o Aurora Social portátil em disco externo (`E:\Aurora Social`), versão 2026.11.16.0: depois de ouvir áudios, o Enter não voltava à conversa. Nos logs, toda leitura da tabela `midias` falhava com `database disk image is malformed` (23 vezes, a partir de 3 min depois de restaurar um backup); a abertura de conversa consultava a mídia e caía no erro. Causa da corrupção não provada (backup já ruim, troca de caminhos das mídias após restaurar, ou o disco); o mesmo usuário já tinha usado o programa em disco externo, passando os dados por vários discos. Ele descartou o backup e recomeçou, sem responder às perguntas.

- `midias.GerenteMidias.caminho` trata `sqlite3.DatabaseError` de dano (malformed, not a database, corrupt): a conversa abre sem saber das mídias baixadas, e a janela avisa uma vez por sessão. Outros erros do banco continuam subindo.
- Conferência ao abrir (`nucleo/saude_dados.py`, em segundo plano): `PRAGMA quick_check(5)` numa conexão própria (no modo WAL não trava quem usa o banco), um banco por conta ou o banco único (`Bancos.arquivos()`). Dano gera um aviso com o que fazer (não mexer na pasta, verificar o disco, restaurar backup, mandar Feedback com logs). Travado ou ausente é "inconclusivo" e só vai ao log. O tempo e o resultado entram no log.
- Aviso de disco: se a pasta de dados está em disco removível, de rede ou em disco ligado por USB (barramento consultado por `IOCTL_STORAGE_QUERY_PROPERTY`, sem precisar de administrador), mostra os cuidados ao abrir (ejetar com o programa fechado, sem suspensão com ele aberto, backup e restaurar em vez de copiar a pasta). Opção `avisar_disco_externo` (Sistema, ligada).
- Guia: parágrafo na seção de cópia portátil.
- Limites: o programa não repara o banco; a recuperação continua manual. Detecção USB só testada sem disco externo (nesta máquina só há disco interno): o ramo USB não foi visto em disco real. Sem teste ao vivo, sem commit.

## 18/11/2026 — Chamadas por link do WhatsApp (experimental)

Pedido dele: entrar em chamadas a partir de links `call.whatsapp.com/voice/CODIGO` (e criar o link).

- O meowcaller já tinha `PreviewCallLink`, `JoinCallLink` e `CreateCallLink`; faltava expor na DLL. `calls_grupo.go` ganhou `CallLinkPreview`, `CallLinkJoin` e `CallLinkCreate` (JSON como as outras; fonte em `fontes\chamadas-0.10`, cópia em `docs/neonize/chamadas-calls_grupo.go`). DLL recompilada em `saida\0.10-chamadas`; instalar com `Backup\instalar-dll-com-link-de-chamada.cmd` (Aurora Social fechado).
- `links_externos.interpretar` reconhece o endereço (`acao: "chamada"`, `codigo`, `video`). Abrir o link de uma mensagem passa por `_abrir_link_por_dentro`: com a caixa desmarcada ou sem DLL nova, o link segue para o navegador como antes.
- Fluxo: consulta o link (fora da janela), pergunta se entra (avisa se é de vídeo e se o anfitrião precisa aprovar), entra só com voz. A "conversa" da chamada é o id fixo `link:chamada` (só há uma chamada por vez); a chamada é de grupo na janela (lista de quem está nela).
- Sala de espera: novo estado `ESPERANDO` (fase 6 do meowcaller); o som só abre quando chega a fase Connecting/Active. Recusa vira "O anfitrião não deixou você entrar na chamada."
- O código do link não vai ao log (quem o tem entra na chamada).
- Menu Chamadas: "Entrar em chamada por link..." e "Criar link de chamada" (copia o link). Opção `chamada_por_link_whatsapp` em Recursos experimentais.
- Limites: vídeo não (link de vídeo entra só com voz); sala de espera, aprovação e a entrada real nunca vistas ao vivo; o meowcaller pode não ter o mesmo comportamento do WhatsApp oficial. Sem teste ao vivo, sem commit.

### Vídeo nas chamadas por link (18/11/2026, mesma data)

Ele perguntou por que era só voz: não era limite do WhatsApp (o link tem versão `/video/` e o meowcaller tem vídeo em grupo), era escolha minha herdada das chamadas em grupo, que são só de voz. Pediu para implementar tudo, já que é experimental e o feedback dos usuários entra no teste.

- DLL: `CallReadParticipantVideo` + fila `videoPart` por chamada (o sink comum do meowcaller mistura todos os participantes e não serve a um decodificador só). Fonte em `fontes\chamadas-0.10` e cópias em `docs/neonize/chamadas-*.go`; a DLL é a mesma do `instalar-dll-com-link-de-chamada.cmd`.
- Python: um decodificador por participante e `midia.video.Mosaico` (grade de 320x180 por participante; com um só, o quadro como veio; sai da grade quem fica 4 s sem quadro; no máximo ~12 imagens por segundo). A janela de vídeo recebe uma imagem só, como na chamada individual.
- Enviar: câmera e tela entram na chamada por link (`Chamada.por_link`); chamada em grupo comum segue só de voz. A câmera sempre começa desligada (privacidade). Link de voz + ligar a câmera pede a passagem para vídeo (`StartVideo`).
- Menu: "Criar link de chamada de voz" e "de vídeo".
- Limites: o meowcaller diz que o envio de vídeo não foi validado e que o grupo é experimental; nada visto ao vivo (nem receber, nem enviar, nem a grade). Quem usa leitor de tela não ouve o vídeo: o aviso de "mais um participante com vídeo" não existe ainda.

### Experiência completa da chamada por link (18/11/2026, mesma data)

Ele pediu a experiência completa: além do vídeo, tudo o que o link tem.

- DLL (`calls_grupo.go`, `ligarControlesDeGrupo`): eventos `waiting` (sala de espera: admin, aprovação ligada, até 20 pessoas), `reaction`, `hand` e `screen`; funções `CallWaitingAdmit`, `CallWaitingDeny`, `CallApprovalRequired`, `CallReact` e `CallHand`.
- Sala de espera: o anfitrião (quem entrou pelo link com `admin`) ouve "Fulano quer entrar na chamada" e abre Chamadas, Sala de espera (lista com caixas; Sim deixa entrar, Não recusa). O evento da sala chega durante a entrada, antes de a chamada ter id aqui: fica guardado (`_eventos_cedo`) e é repetido depois.
- Menu Chamadas: Sala de espera, Exigir aprovação (liga/desliga), Reagir (8 emojis) e Levantar/baixar a mão. Só valem dentro de uma chamada por link (`link:chamada`).
- Avisos falados: reação, mão levantada, tela compartilhada e "Mais um participante ligou o vídeo" (o vídeo chega por participante sem nome certo). Só em chamada por link.
- Para ser anfitrião: criar o link e entrar nele pelo próprio menu (a chamada só existe quando alguém entra). Se o servidor não der `admin` a quem criou o link, a sala não aparece; é o ponto mais incerto.
- Não feito: lista de participantes com mãos levantadas, reações recebidas no histórico, vídeo de um participante específico (só a grade).
- Sem teste ao vivo; 1982 testes automáticos passam.

### Fechando o que ficou de fora (18/11/2026, mesma data)

Ele estranhou eu ter deixado itens para depois sem motivo técnico; não havia. Feitos em seguida, sem mudar a DLL: lista de quem está com a mão levantada (`lig.maos`, fala pelo menu), histórico da chamada por link (reações, mãos, telas e vídeos, com a hora, até 200 linhas, em lista no menu) e ver o vídeo de uma pessoa só (`lig.foco_video`; "Todos, em grade" volta ao mosaico; quem não tem nome aparece como "Participante N"). 1984 testes passam.

## 18/11/2026 - Enquetes novas do WhatsApp (V4 a V6, quiz, anônima, prazo)

- Causa: no grupo de testes chegaram duas enquetes `pollCreationMessageV6` e o
  Aurora Social só conhecia o básico, V2 e V3 (apareciam como "tipo do WhatsApp").
- Agora: V4 (dentro de envelope), V5 e V6 são lidas; quiz (resposta certa só
  aparece depois de votar ou de a enquete acabar), anônima (não mostra quem
  votou), prazo (`endTime` encerra), opção acrescentada por participante
  (`pollAddOptionMessage`), opções com imagem (só avisa) e o resumo final
  (`pollResultSnapshotMessage`).
- Limite: votar em V5/V6 e em quiz só será confirmado ao vivo; as imagens das
  opções ainda não são mostradas. Sem mudança de DLL.

### Criar enquetes avançadas (experimental)

- Caixa `enquetes_avancadas_whatsapp` (Recursos experimentais). Com ela, a
  janela Nova enquete do WhatsApp ganha: quiz (com a resposta certa), ocultar
  quem votou, permitir opções novas e prazo (1 h a 7 dias).
- A DLL monta a enquete básica; o Python preenche `pollType`, `correctAnswer`,
  `hideParticipantName`, `allowAddOption`, `endTime` e move tudo para
  `pollCreationMessageV6`, o campo que o celular usa (visto no grupo de testes).
  `endTime` vai em segundos (hipótese; a leitura aceita também milissegundos).
- Sem teste ao vivo: não se sabe se o WhatsApp honra os campos nem se votar em
  V6 funciona. Opções com imagem: não implementado (o formato das imagens por
  opção, mensagens associadas, não está documentado; sem como verificar).

## 19/11/2026 - Fala da velocidade do áudio some no JAWS (atalho de menu)

- Sintoma: no JAWS 2027, ao mudar a velocidade do áudio pelo atalho de menu
  (`vel_mais`/`vel_menos`), o JAWS dizia só "selecionado" e não a velocidade.
  A fala direta funcionava (teste fora do app: `FreedomSci.JawsApi.SayString`
  devolve `True` e o JAWS fala).
- Causa: o atalho de menu faz o foco passar por uma janela de menu e voltar. O
  JAWS do usuário tem um script global que descarta a fila de fala
  (`StopSpeech()`) a cada mudança de foco; ele cortava o "Velocidade X" que
  `_aplicar_velocidade` tinha acabado de mandar.
- Correção (`aurora_social/interface/janela.py`, `_aplicar_velocidade`): a fala sai
  150 ms depois, com `wx.CallLater`, já depois do foco voltar. As teclas `+` e
  `-` do player (`visualizadores.py`, `mudar_velocidade`) ficam como estavam: são
  tratadas dentro da janela, sem passar por menu.
- Vale para qualquer fala direta disparada por atalho de menu: com leitor que
  corta a fala ao mudar o foco, falar logo no tratador pode ser cortado; adiar
  um instante resolve. Testado pelo Juan no JAWS 2027: ficou bom.
- O script do JAWS não faz parte do Aurora Social (fica em
  `%appdata%\Freedom Scientific\JAWS\2027\Settings\ptb\Default.jss`, só nesta
  máquina); aqui fica só o efeito sobre o app.

## 19/11/2026 - Informações de uso opcionais

- Pedido: amostra maior para analisar desempenho de recursos. Ele notou que
  deixar a caixa desmarcada em Configurações faz quase ninguém marcar; por isso
  há uma pergunta única depois de abrir (com contas), com "Ver o que seria
  enviado". Sem resposta (Esc, fechar) vale Não, e a pergunta não volta.
- Só números e nomes de recursos; nunca conteúdo, nomes, telefones, ids de
  conversa, textos de erro nem logs. Identificador sorteado, sem ligação com
  contas. No máximo um resumo por dia. O Worker reconstrói os campos por lista.
- Sem teste ao vivo; o Worker precisa de `npx wrangler deploy` antes de valer.

## 19/11/2026 - JAWS repetia a janela ao descer pelas mensagens (resolvido)

- Sintoma: no JAWS, descendo com as setas pela lista de mensagens (nunca na de
  conversas), às vezes falava de novo o nome da janela e a posição do item,
  "não selecionado".
- Causa provável: `_atualizar_botoes` rodava a cada seta com `painel.Layout()`,
  porque a chave incluía o id da mensagem; mostrar/esconder os botões depois
  da lista redimensiona a lista em foco.
- Volta do sintoma (19/11): da mensagem de voz (com botões de mídia) para a
  seguinte (sem botões) o JAWS repetia de novo. Causa: a altura das 4 linhas
  de botões mudava e a lista em foco era redimensionada. Correção: uma linha
  só (`linha_botoes`, mesma ordem de Tab) com um espaçador de altura de um
  botão; medido com o wx real, a lista fica do mesmo tamanho com 0, 2, 3 ou 6
  botões (SetMinSize na linha e no item não seguravam). Falta confirmar no JAWS.
- Ainda voltava depois de ouvir uma voz (19/11, 2ª tentativa): o espaçador não
  bastou. Causa real: ao ouvir, a linha ganha "ouvida" mas o texto fica
  adiado; ao descer com a seta, `_ao_selecionar` aplicava o texto com
  `SetString` na voz que acabou de sair de foco, e no ListBox do Windows isso
  tira e põe o item de volta (o JAWS fala a janela e a posição). Agora, com a
  lista em foco, o texto adiado não é aplicado; entra quando o foco sai da
  lista (`_ao_sair_da_lista`) ou na próxima atualização normal. Custo: o
  "ouvida" só aparece na linha depois disso. Falta confirmar no JAWS.
- Correção: os dados dos botões seguem a mensagem, mas os botões na tela e o
  Layout só mudam quando o conjunto visível muda (chave sem o id). Teste em
  `test_janela.py`. Confirmado pelo Juan no JAWS: resolveu.

- Ajuste (19/11, depois de ele ver a janela): 20 s era tarde, a pessoa já
  estaria nas conversas; a pergunta vem logo ao abrir (só com contas). "Não
  compartilhar" encerra o assunto; Esc ou fechar é "decidir depois" e a
  pergunta volta numa versão nova, no mínimo 7 dias depois (escolha minha: as
  versões saem quase todo dia). Quem ligou a caixa ou respondeu Sim não é mais
  perguntado. O envio segue 20 s depois, sem tela.

- Ampliação (19/11, pedido dele: "coletar o máximo de dados técnicos já logo
  de cara"): entram quedas de conexão por serviço e causa (WhatsApp),
  contagem de avisos/erros do registro por módulo (handler que lê só o nome
  do logger e o nível, nunca a mensagem), conferência do banco ao abrir
  (estado, tempo, faixa de tamanho), tipo do disco, "vez anterior terminou
  sem fechar" e versões do Python/wx/neonize/Telethon. Continua sem
  conteúdo. Corpo máximo do Worker 8000 -> 16000 bytes. Sem teste ao vivo; o
  Worker precisa de `npx wrangler deploy`.
- Chamadas (19/11, pedido dele: dados segmentados, por amostragem, sem identificar
  ninguém): a DLL já escreve no registro a plataforma e a versão do WhatsApp de
  quem liga (`stanza`), `device_class`, codec, relays com RTT, tentativa e
  tempos; o Python lê essas linhas (sem recompilar), junta por id da chamada
  na memória e, no fim, vira um registro de categorias/faixas. Limites: na
  saída a plataforma do outro vem vazia; os valores dos codecs da oferta não
  são registrados (só os nomes dos atributos; precisaria mexer no Go); não há
  versão do Android/iOS nem plataforma por participante de grupo. O módulo
  `whatsmeow.Client.Chamadas` chega ao Python sempre como WARNING (3293 linhas
  num log real), então fica fora do contador de avisos. Amostra: até 10 por
  resumo, falhas na frente (por isso a tela do admin diz que não é taxa de
  falha). Telegram fica para depois. Sem teste ao vivo.
- Falha achada na mesma conversa: as medidas só viviam na memória e o envio
  era uma vez, 20 s depois de abrir; quedas, ações lentas e erros do uso nunca
  chegariam. Agora são gravadas em `uso-pendente.json` (só com a caixa
  marcada) e enviadas na abertura seguinte. A tela "Ver o que seria enviado"
  avisa que logo depois de abrir várias medidas aparecem vazias.

## 19/11/2026 - Provedor de IA personalizado (sugestão de um usuário)

- Pedido (Feedback): poder cadastrar provedores com URL compatível com a API da
  OpenAI, para aumentar a compatibilidade (DeepSeek, Together, Fireworks,
  Ollama, LM Studio...).
- Um provedor só, `personalizado`, com endereço, chave e modelo digitados. Usa
  o dialeto de chat que Groq/OpenRouter/Mistral já usam (`_CHAT`), então o
  pedido e a resposta são os mesmos. Faz texto e imagem (vídeo por quadros);
  não faz voz (precisaria do modelo de transcrição) nem PDF.
- Segurança: só https; http apenas para localhost/127.0.0.1/::1 (Ollama e LM
  Studio), para a chave nunca ir em texto aberto pela rede; sem
  usuário/senha/parâmetros no endereço. Servidor sem chave: o cofre guarda
  `sem-chave`, que só marca o provedor como ligado.
- Modelo obrigatório (não há "automático" sem saber o servidor); sem endereço
  ou sem modelo o erro diz o que falta e o Aurora Social passa ao próximo provedor
  da ordem (códigos `provedor` e `pedido`).
- Limite conhecido: vários provedores personalizados ao mesmo tempo não cabem
  (é um só). Se virar necessidade, o catálogo passa a ser dinâmico.
- Testado com um servidor local de verdade (`test_ia_personalizado.py`) e a
  janela montada com o wx real; falta teste ao vivo com um serviço de verdade.

## 19/11/2026 - Estatísticas a partir dos logs dos relatos

- Ideia dele: cada log completo que chega pelo Feedback é mais uma amostra do
  comportamento do programa. Ele decidiu NÃO mudar o texto da janela de
  Feedback (o comportamento com os dados dos usuários não mudou).
- `ferramentas/analisar_logs.py`: roda só neste computador, offline, lê as
  subpastas de `C:\logs\relatos` (reconhece log pelo conteúdo), tira as linhas
  repetidas entre relatos e usa o mesmo leitor de chamadas do resumo de uso.
  Gera `C:\logs\estatisticas-dos-relatos.md`: chamadas (plataforma/versão do
  WhatsApp de quem liga, classe, codec, relay, tempos, resultado), quedas por
  causa, ações lentas, avisos/erros por módulo, versões. Não guarda registro
  por relato nem ids/nomes; só totais (assim "apagado em 90 dias" continua
  valendo para o conteúdo dos relatos).
- Amostra de suporte: só quem tem problema manda log. Serve para comparar
  grupos e achar padrões, nunca como taxa de falha.
- Correção de medição achada ao rodar nos relatos: o tempo "até o som chegar"
  contava desde o toque, então em chamada recebida incluía o tempo de atender.
  Agora `t_toque_s` (até atender; na chamada recebida é a fase 3, em que
  nós atendemos; na de saída, o "a outra pessoa atendeu") e
  `t_som_apos_atender_s`. Nos relatos: mediana 0,3 s (iPhone) e 0,4 s
  (Android) depois de atender; o pior Android (10,9 s) é a troca de relay.

## Pastas do Telegram como terceira caixa (20/11/2026)
- Aprovada ao vivo pelo responsável. A caixa Pasta vem depois de Tipo de
  conversa e só aparece quando o filtro de contas aponta para uma conta só
  (conta escolhida ou serviço com uma única conta) e ela tem pastas; some com
  os filtros personalizados. Escolha guardada por conta (`filtro_pasta`).
- Listas do WhatsApp (mesma caixa, rótulo "Lista") continuam pendentes: falta
  expor na DLL os eventos de etiqueta e confirmar o formato com listas reais.

## Listas do WhatsApp na terceira caixa (20/11/2026)
- Confirmadas ao vivo: as listas e as conversas de cada uma batem com o
  celular. Vêm do evento de mutação do estado (`label_edit`/`label_jid`,
  coleção `regular`), sem mudar a DLL. Opção experimental
  `listas_do_whatsapp` (desligada por padrão): o download completo pode
  repetir avisos antigos. A conversa vale pelo telefone e pelo endereço
  `@lid` (a lista pode usar o outro). `regular_low` não é baixada (não fecha
  o hash neste celular). Só listas criadas pela pessoa (tipo 5).

## Pôr e tirar conversa de pasta ou lista (20/11/2026)
- Botão Pastas... (Telegram) / Listas... (WhatsApp) nos Detalhes da
  conversa. WhatsApp CONFIRMADO ao vivo: o aviso `label_jid` (coleção
  `regular`, versão 3) refletiu na hora no celular, ao contrário do ajuste
  "manter arquivadas", que o iPhone ignorou. Telegram: edita a pasta
  (`UpdateDialogFilterRequest`); pasta por regra tira por exclusão,
  compartilhada não é editável. A opção `listas_do_whatsapp` segue
  experimental e desligada por padrão.
- Botão Pastas... do Telegram também APROVADO ao vivo (20/11/2026).
- Listas do WhatsApp deixam de ser experimentais (20/11/2026, a pedido do
  responsável após ver funcionando): opção `listas_do_whatsapp` em Interface,
  ligada por padrão. Desmarcada, caixa e botão somem e nada é baixado.

## Aviso de pedidos de entrada em janela (21/11/2026)
- O aviso deixou de ser só fala: abre a janela "Pedidos de entrada
  esperando" (Sim abre a janela de aprovar e recusar de cada grupo; Não
  deixa para depois). Aparece ao vivo e o foco não cai nos botões de aprovar
  ou recusar. Escolha do responsável, mesmo sendo modal.
- O aviso chega até 15 minutos depois do pedido (consulta periódica): a
  whatsmeow não tem evento de pedido novo. Mantido assim por ora, a avaliar
  nos próximos pedidos. Alternativas: evento novo na DLL, ou intervalos de
  1 e 2 minutos consultando só grupos com aprovação.

## Convite de canal do Telegram dava AttributeError (22/11/2026)
- `tg://join?invite=...` de canal que o Telegram deixa espiar sem entrar
  (`ChatInvitePeek`, sem `title`) fazia a prévia falhar com "Não consegui
  consultar o convite (AttributeError)". A leitura da resposta ficou
  tolerante e o log passa a trazer o texto do erro (sem o código do convite).
  CONFIRMADO ao vivo pelo responsável, rodando do código; falta publicar.

## Página do projeto também no Worker (22/11/2026)
- A pasta `site/` sai também pelo Worker `aurora_social` (`[assets]` em
  `relatos/wrangler.toml`): a raiz abre a página; `/relato`, `/uso` e `/admin`
  seguem no `worker.js`. O GitHub Pages continua no ar. Publicado e
  CONFIRMADO ao vivo pelo responsável.

## Código de pareamento sem conexão (23/11/2026)
- O WhatsApp só manda QR Code por uns 2 min e 40 s (60 s o primeiro, 20 s
  cada um dos cinco seguintes) e depois fecha o websocket. Quem pedia o
  código depois disso (leitor de tela, computador lento, como num Windows ARM
  emulado) recebia 15 vezes `PairPhoneError('websocket not connected')` e a
  janela só dizia "PairPhoneError".
- Agora, com a conexão fechada, a janela refaz o pareamento
  (`reiniciar_pareamento`) e pede o código sozinha ao chegar o primeiro QR
  novo (até 2 reconexões); o aviso de erro traz o texto do erro. O número com
  `00` na frente já era normalizado na janela. Sem teste ao vivo; sem commit.
- QR Code que vence (23/11/2026): o provedor marca um prazo depois de cada QR
  (60 s o primeiro, 20 s os seguintes, mais 8 s de margem). Se o próximo não
  vem, o WhatsApp já fechou a conexão: a janela refaz o pareamento e traz um
  QR novo sozinha (até 5 vezes, sem contar como recusa). Com um código já
  gerado não mexe; na tela do número refaz em silêncio. O prazo cai ao
  conectar. Sem teste ao vivo; sem commit.

## Pareamento do WhatsApp no ARM: confirmado (23/11/2026)
- Um usuário com Windows ARM no Parallels (Mac) conectou a conta do WhatsApp
  com a 2026.11.23.0, depois de meses sem conseguir. A causa era o tempo da
  janela de pareamento (o WhatsApp fecha a conexão uns 2 min e 40 s depois do
  primeiro QR) e não o ARM nem a DLL, que já carregava com o desvio de
  arquitetura da 28.0. CONFIRMADO ao vivo pelo usuário.

## Versão 2026.11.23.1 (23/11/2026): chamada presa, avisos em chamada, áudios maiores
- Chamada recebida que não acabava (relato com logs, 23/11): o aviso de fim não chegou e a oferta prendeu a linha por quase 2 h, com 10 chamadas recusadas como "outra aberta". Decidido tratar o sintoma em três camadas (vigia de 90 s na janela, descarte no provedor do WhatsApp e do Telegram); a causa do aviso perdido não foi provada. Sem teste ao vivo.
- Calar avisos em chamada: só os sons do Aurora Social (os de outros mensageiros ficam fora do alcance dele). Desligada por padrão, porque quem usa leitor de tela pode querer ouvir o aviso.
- Limite de áudio da IA por provedor: 14 MB só no Gemini; bots e Meta AI 20 MB; OpenAI, Groq e Mistral 24 MB (os valores da OpenAI e da Groq vêm do que se sabe dos provedores; não conferidos ao vivo).
- Som de limite de lista no pacote Padrão: o arquivo estéreo da casa no lugar do bip mono (pedido dele, ao comparar com o Rebello SantosMail).
- Conversa por telefone no WhatsApp: título com número de 15 dígitos (provável LID tratado como telefone) corrigido em `confirmar_telefone`; ele já tinha visto o mesmo na sexta ou no sábado (20 ou 21/11) e não enviou a mensagem. Sem reprodução.
- Telegram por telefone: `tg://resolve?phone=` abre só quem está nos contatos; não se importa contato para achar a pessoa.

## Versão 2026.11.28.2 (28/11/2026): PRs do Tadeu e rótulo de encaminhada
- Rótulo "Encaminhada" ao encaminhar (opção `rotulo_encaminhada`, ligada de fábrica): CONFIRMADO ao vivo pelo usuário em 28/11.
- PR #107 (volume): CONFIRMADO ao vivo em 28/11 ("vídeos agora mantêm o volume definido no vídeo anterior"). #108 (toque), #109 (caixa Categoria dos atalhos) e #111 (Esc para o áudio) mesclados na main com ajustes e testes; sem teste ao vivo ainda.
- PR #109 (caixa Categoria nos Atalhos): CONFIRMADO ao vivo pelo usuário em 28/11.
- Esc para o áudio (PR #111): ele não gostou do Esc em qualquer parte da janela; a opção `esc_para_audio` virou 3 escolhas (lista, janela, nunca), padrão "só na lista". Sem teste ao vivo.
- `falar_fim_da_busca_sozinha` movida para Interface, Conteúdo falado (pedido dele).
- PR #108 (toque de chamada até o fim): ele não vai testar; vale o teste do Tadeu, o autor do PR.
- Esc para o áudio com 3 escolhas (lista, janela, nunca): CONFIRMADO ao vivo pelo usuário em 28/11. Comentários postados nos PRs #107, #108, #109 e #111 do Tadeu com as ações tomadas; seguem abertos até a publicação.
- Navegador interno, levar senhas e campos com a frase: ele configurou a frase, mas não testa em outro computador agora; muitos usuários da portátil levam o app entre computadores e o retorno virá deles. Sem teste ao vivo em outro computador.

## Em preparo (29/11/2026): total de conversas ao abrir
- O leitor de tela falava um total maior ao abrir (314, depois 276). Causa: o banco guardava conversas do Telegram que o servidor já não lista (grupos de que a pessoa saiu, contatos sem conversa, restos "Sem nome"). A primeira lista as mostrava e a segunda as tirava. No WhatsApp não havia diferença.
- Decisão dele: o que o Telegram não lista não deve voltar. Após cada lista do servidor, o banco apaga a linha da conversa ausente (`esquecer_conversas_fora`); mensagens e agenda ficam. Se a lista vier vazia, não apaga nada. Rejeitada a marcação reversível "fora do servidor". Sem commit; falta ele abrir duas vezes e confirmar um número só.
- CONFIRMADO ao vivo pelo usuário em 29/11: o leitor de tela fala 274 de saída e o número não muda ao carregar (a limpeza apagou 41 conversas do Telegram na primeira abertura). Faltava a ponte em `Bancos` (erro de 13:34, corrigido, com teste). Os logs de diagnóstico saíram: o caso era particular dele, não do desenvolvimento geral.
- Provedores de IA como lista (pedido dele em 29/11, no molde das listas de sons e de atalhos): a categoria Inteligência artificial tem a caixa Tarefa e uma lista com os provedores daquela tarefa. Cada item diz nome, ativado ou desativado, posição, chave guardada e modelo (ou @nome/número do bot); Espaço ou Enter ativa e desativa; Tab chega a Configurar, Subir na ordem e Descer na ordem. Substituiu os botões por tipo de mídia, os botões por provedor e a janela DialogoOrdemIA. Os bots (Telegram, WhatsApp) ficam nas listas de voz, imagem e vídeo; o bot tradutor do Telegram entrou na lista da tarefa própria "Traduzir textos" (pedido dele: o bot só traduz, então não fica junto de redigir, resumir e corrigir; os provedores de texto valem nas duas, e quem já usava ganha a lista copiada do texto) como "Bot tradutor do Telegram (só traduz)" (chave bot:traducao), ativado = tentado antes dos provedores ao traduzir (a posição entre os provedores não conta para ele). A caixa "Traduzir primeiro por um bot do Telegram" saiu das opções (migra para a lista uma vez, flag ia_bot_tradutor_na_lista); o campo do @nome é aberto por Configurar. Conferido em área oculta; sem teste dele.

Meta AI de volta (30/11/2026): ele tirou a Meta AI na 29.0 achando que poucos a usavam; houve muita reclamação. Voltou como mais um provedor no formato novo das listas (chave bot:meta, nas listas de voz, imagem e vídeo; nome "Meta AI (pela conta do WhatsApp)"), sem a caixa "Tentar primeiro pela Meta AI". Ligar = marcar na lista; a posição vale. Sem teste ao vivo; conferido por testes.

## Muse (Meta AI): arquivos e opções (18/12/2026)
- Arquivo do Muse vem em `jarvis_envelope.file_metadata`; com 1 arquivo a mensagem vira documento baixável, com 2 ou mais ganha o botão "Ver arquivos anexados (N)" (uma ficha de download por arquivo, ids `<id>#n`). Opções numeradas de qualquer quantidade (inclusive 1) viram botões, mesmo com o aviso de mídia (pt ou en) no fim.
- O Muse escreve por edições da mesma mensagem; os arquivos chegam na edição final (`edit="last"`), então a edição também atualiza anexos e opções.
- CONFIRMADO ao vivo pelo usuário em 18/12: com dois arquivos, "agora sim" (botão apareceu). Download dos arquivos CONFIRMADO ao vivo também. Sem commit.
