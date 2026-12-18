# Microsoft Teams e Google Meet

Dois provedores novos no mesmo padrão do Discord e do Signal: cada um tem a
própria interface de provedor, entra na árvore de serviços da janela, respeita
o menu reduzido por serviço (`SERVICOS_MENU_REDUZIDO`), com fala e foco do
Aurora. Os dois clientes externos ficam independentes: o Teams é um processo
externo (a CLI oficial) e o Meet fala a API REST do Google.

## Microsoft Teams

**Backend:** [teams-cli](https://github.com/rvben/teams-cli), a CLI Rust oficial
da Microsoft Teams via Graph. O Aurora **não** copia, modifica nem reaproveita
o código dela: executa o executável original com `--output json --quiet` e lê a
saída padrão.

### Instalação

A CLI vem do PyPI (empacotada com `maturin`):

```
uv tool install teams-cli        # ou: pipx install teams-cli
teams --version
```

O Aurora também tenta instalar sozinho (`ProvedorTeams.instalar_cli`) quando
não a encontra no PATH.

### Configuração

```
teams init                 # escolhe conta pessoal ou institucional
teams auth login           # login delegado (navegador ou código de dispositivo)
teams whoami               # confere a identidade
teams auth login --channel-history   # histórico de canais (exige admin consent)
```

As credenciais ficam no cofre do sistema operacional, guardadas pela própria
CLI. O Aurora reusa a sessão salva; para várias contas, um perfil por conta
(`teams --profile <nome> ...`), configurado em Configurações > Contas.

### Funcionalidades integradas

- Identidade e estado da sessão (`auth status`, `whoami`)
- Conversas privadas, em grupo e chats de reunião (`chats list`)
- Equipes e canais (`list`, `channels list`)
- Leitura e envio de mensagens (`messages list`, `messages send`)
- Busca de pessoas (`people search`)

### Limitações (declaradas pelo próprio `teams capabilities`)

- **Chamadas de áudio/vídeo, entrada em reunião, microfone e compartilhamento
  de tela:** não suportadas para cliente de usuário. A nota oficial é
  "Calls require bot/application APIs and are outside this user client". O
  Aurora abre a chamada no navegador (página real do Teams), onde mic, câmera,
  tela, chat, legendas, reações, participantes e mão levantada existem.
- Contas pessoais só pelo backend desktop, não pelo Graph.
- Administração de tenant fora do escopo.

## Google Meet

**Backend:** Google Meet REST API v2 (`https://meet.googleapis.com/v2`).

### O que a API cobre

- `spaces`: criar, consultar, atualizar, encerrar reunião ativa
  (`endActiveConference`)
- `spaces.members`: convites e gerenciamento de participantes
- `conferenceRecords` (+ `participants`, `participantSessions`,
  `recordings`, `transcripts`, `smartNotes`): histórico das reuniões
- Entrada por link ou código (`meet.google.com/abc-defg-hij`)

Ela **não** transmite áudio nem vídeo, e não expõe chat, reações, legendas ou
mão levantada ao vivo. Por isso a chamada é aberta no navegador (o Meet faz
tudo isso nativamente por WebRTC), sob o controle do Aurora.

### Configuração

1. No Google Cloud Console, crie um projeto (grátis, sem faturamento) e ative
   a **Google Meet API**.
2. Configure a tela de consentimento OAuth (externo, em modo de teste ou
   publicado).
3. Crie uma credencial **OAuth client ID > Desktop app**.
4. Informe o id do cliente em Configurações > Contas, ou na variável de
   ambiente `AURORA_MEET_CLIENT_ID`.

No primeiro uso o Aurora abre o navegador na tela do Google: o login, o MFA e
o SSO acontecem lá, na conta do usuário (pessoal, profissional, educacional ou
institucional). O código de autorização volta por um laço local
(`http://127.0.0.1:<porta>`), com PKCE. O token fica em `meet-<conta>.json`
(permissão 0600) e é renovado sozinho.

### Escopos pedidos

- `meetings.space.created`: criar e gerenciar reuniões
- `meetings.space.readonly`: ler o histórico

### Cotas e custo

A Meet API é gratuita e não pede cartão. O módulo conta as chamadas por
minuto (`Cotas`), espera antes de estourar e respeita `Retry-After` num 429.
As leituras têm cache curto. Nenhuma operação gera cobrança.

### Limitações

- Sem mídia pela API (chamada no navegador)
- Criar/agendar exige o projeto Google Cloud acima
- O chat/reações/legendas/mão levantada existem só na página da chamada

## Testes

`testes/test_provedores_teams_meet.py` cobre: descoberta e ausência da CLI,
comandos offline reais (`schema`, `capabilities`), parsing de JSON, listas,
datas, link/código do Meet, entrada no navegador, cotas, pausa no 429 e cache.
A suíte completa do fork roda com o venv do app
(`./venv/Scripts/python.exe -m pytest testes -q`).

Os testes de autenticação e comunicação reais precisam das contas do usuário
(login do Teams e do Google no navegador) e são feitos ao vivo.
