# Relatos pela janela de Feedback

A janela Ajuda, Feedback do programa envia o relato (nome, contato, descrição,
quando aconteceu, versão e os logs) para um Cloudflare Worker, `worker.js`, que
o guarda no KV por 90 dias. Quem lê é só o responsável, em `/admin`.

## Publicar (uma vez)

Precisa do Node e de uma conta Cloudflare (o plano grátis serve; o KV não
exige cartão, ao contrário do R2).

```bash
cd relatos
npx wrangler login
npx wrangler kv namespace create RELATOS
```

1. Copie o `id` que o último comando mostrar para `wrangler.toml`
   (`id = "..."`).
2. Troque `SEU-USUARIO` em `wrangler.toml` e em `aurora_social/nucleo/relatos.py` (a
   constante `ENDERECO`) pelo subdomínio `workers.dev` da sua conta (o
   `wrangler deploy` mostra o endereço completo).
3. Crie os segredos:

```bash
npx wrangler secret put ADMIN_TOKEN     # senha para abrir /admin (longa e aleatória)
npx wrangler secret put SAL             # texto aleatório, usado no limite por pessoa
# opcional, aviso no Telegram a cada relato novo (o ntfy.sh grátis recusava os
# Workers por cota diária):
npx wrangler secret put TG_TOKEN        # token do bot
npx wrangler secret put TG_CHAT         # seu chat id
```

4. Publique: `npx wrangler deploy`.
5. Ler os relatos: `https://<endereço do Worker>/admin?t=<ADMIN_TOKEN>`.

## Informações de uso (`/uso`)

Quem marca "Compartilhar informações de uso" no programa manda no máximo um
resumo por dia (só números e nomes de recursos; veja `aurora_social/nucleo/uso.py`).
O Worker reconstrói cada campo por lista e guarda um resumo por aparelho por
dia no mesmo KV (`u:<dia>:<id>`, 180 dias). Para ler o resumo:
`https://<endereço do Worker>/admin/uso?t=<ADMIN_TOKEN>` (`&dias=30` para mudar
o período). A tela traz também as chamadas (até 10 por aparelho por dia, as com problema na frente; serve para comparar grupos, não como taxa de falha). Depois de mudar o `worker.js`, `npx wrangler deploy` outra vez.

## Página do projeto (`/`)

O Worker também serve a página do projeto: a mesma pasta `../site` que vai
para o GitHub Pages (`wrangler.toml`, seção `[assets]`). A raiz do endereço do
Worker abre a `index.html`; `/relato`, `/uso` e `/admin` seguem no
`worker.js`. Para atualizar a página, edite `site/index.html` e publique de
novo (`publicar-worker.cmd`); o GitHub Pages continua sendo atualizado pelo
fluxo de sempre, ao subir a mudança na branch `main`.

## O que ele faz e não faz

- Só aceita envios vindos de `https://reffehcsoibaf.github.io` e, no máximo,
  8 relatos por dia por endereço de rede (guardado só como um resumo
  irreversível).
- Logs: até 5 MB no total, só com a autorização marcada. Apagados do KV
  depois de 90 dias (`DIAS_GUARDADO`).
- Não há proteção forte contra robôs (só um campo-isca e o limite diário). Se
  chegar lixo, acrescente o Turnstile da Cloudflare.
- O token do `/admin` vai no endereço (`?t=`): não o compartilhe.
