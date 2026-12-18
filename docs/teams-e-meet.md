# Microsoft Teams e Google Meet

Dois provedores novos no mesmo padrão do Discord e do Signal: cada um tem a
própria interface de provedor, entra na árvore de serviços da janela, respeita
o menu reduzido por serviço (`SERVICOS_MENU_REDUZIDO`), com fala e foco do
Aurora. Os dois clientes externos ficam independentes: o Teams é um processo
externo (a CLI oficial) e o Meet fala a API REST do Google.

## Microsoft Teams

**Backend:** [osodevops/ms-teams-cli](https://github.com/osodevops/ms-teams-cli)
v0.14.0 (MIT, Rust), executada como processo externo com `--output json` e o
envelope `{"success", "data", "error"}`. O Aurora **não** copia, modifica nem
reaproveita o código dela. O binário fica em `ferramentas/bin/teams-osodev.exe`.

### Instalação

```
scoop bucket add osodevops https://github.com/osodevops/scoop-bucket
scoop install teams
```

O Aurora também tenta instalar sozinho (`ProvedorTeams.instalar_cli`) quando
não a encontra no PATH.

### Contas

- **Institucional (work/school):** `teams auth login --device-code`. É a conta
  que o Graph aceita.
- **Pessoal (Teams Free):** o Graph/IC3 recusa token de consumidor
  (`AADSTS9002332`). A página real do Teams aceita: Ferramentas > Microsoft
  Teams > Entrar > Não (conta pessoal) abre `teams.live.com` no motor oculto.

### Funcionalidades integradas

- [x] Sessão e identidade (`auth status`, `user me`, `auth doctor`)
- [x] Perfis (`auth list/switch/logout`)
- [x] Equipes e canais (`team list`, `channel list`, `team members list`)
- [x] Conversas (`chat list/create`) e mensagens (`message list/send`)
- [x] Responder (`message reply`/`--quote`), reagir (`message react/unreact`),
      apagar (`message delete`), editar (`update`)
- [x] Reuniões (`meeting list/create/join-url/attendance`) e presença
- [x] Arquivos de canal (`file list/upload/download`) com diálogos de escolha
- [x] Anexos de mensagem (`message attachments list/download/delete`)
- [x] Ações na mensagem selecionada: responder, reagir, editar, apagar, fixar
- [x] Busca de mensagens e de equipes; tags da equipe
- [x] Árvore própria na janela com rádio de filtro (Equipes/Canais ou Conversas)
- [x] Menu do módulo em Ferramentas > Microsoft Teams
- [~] Entrar na conta (precisa do teu login no navegador)
- [ ] Chamada de áudio/vídeo pela CLI (o Teams exige APIs de bot). A chamada
      abre no navegador oculto, controlado por CDP (ver abaixo).

Legenda do acompanhamento: `[x]` feito e validado · `[~]` feito, falta prova ao
vivo (depende de login do usuário) · `[ ]` não suportado pela API/CLI (limitação
documentada).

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

## Motor de chamada no navegador (Meet e Teams)

`aurora_social/nucleo/chamada_navegador.py` (`MotorNavegador`): sobe o Chrome
real com a janela fora da tela e fala com ele pelo websocket do CDP (o
`aiohttp` que o projeto já tem). O Aurora clica os botões da chamada
(microfone, câmera, tela, mão, chat, legendas, participantes) pelo `aria-label`.

- [x] Chrome oculto + conexão CDP (websocket) provada: abriu em 4,6 s, JS
      executado, botão clicado
- [x] Itens de menu: microfone, câmera, tela, mão, chat, legendas,
      participantes, mostrar a janela, encerrar
- [~] Chamada real no Meet/Teams (depende do login)
- [ ] Captura de mídia pelo Aurora: o áudio/vídeo é do Chrome, não passa
      pelo app (o Teams/Meet não expõem mídia fora deles)

## Testes

`testes/test_provedores_teams_meet.py` cobre: descoberta e ausência da CLI,
comandos offline reais (`schema`, `capabilities`), parsing de JSON, listas,
datas, link/código do Meet, entrada no navegador, cotas, pausa no 429 e cache.
A suíte completa do fork roda com o venv do app
(`./venv/Scripts/python.exe -m pytest testes -q`).

Os testes de autenticação e comunicação reais precisam das contas do usuário
(login do Teams e do Google no navegador) e são feitos ao vivo.
