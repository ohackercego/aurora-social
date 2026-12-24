# Registro técnico de mudanças

Para o usuário, veja `aurora_social/ajuda/novidades.html`. Versões no formato
`ano.mês.dia.dígito`. Mais novas primeiro.

Antes de escrever aqui, confira a versão em vigor: `git fetch --tags` e
`gh release list -L 3` (a Latest é a publicada). O que veio depois dela vai em
"Próxima versão (ainda sem número)".

## 2026.12.23.8

- **Linux — gravação de microfone resiliente**: quando o microfone escolhido falha em todas as combinações de taxa/canal (`check_input_settings`), o `FonteMicrofone` cai para o input padrão do PipeWire em vez de lançar `O microfone não aceitou nenhuma taxa de gravação conhecida`. Causa real: reconexão USB transforma o node em `mono-fallback` (1 canal) e a abertura estéreo falha (`Invalid number of channels`); mudar o ganho recria o `Gravador` e expõe o estado novo do node. Prova: FonteMicrofone apontado ao node `mono-fallback` abre 48000 Hz / mono.

## 2026.12.23.7

- **Atualização Linux pelo zip (como no Windows)**: `atualizador.baixar` não tem mais o caminho do `.deb`; no Linux baixa o zip, `extrair` monta a pasta nova e `aplicar` escreve `atualizar-aurora.sh`: espera o app fechar, move a antiga para `aurora-social.antiga`, move a nova para o lugar (só o `mv` é elevado por pkexec/sudo), preserva `MANTER` (dados, instalado.txt...) e reabre. Antes era `pkexec apt install -y <deb>`.
- Testado localmente com o zip real da release: troca feita, `dados/` e `instalado.txt` preservados, sem marca de falha.
- `testes/test_atualizador.py::test_linux_aplicar_gera_script_sh_com_elevacao` atualizado para o modelo novo (`pkexec mv`, sem `apt install`).

## 2026.12.23.6

- **Chamadas do WhatsApp no Linux**: a `neonize-linux-amd64.so` do venv foi rebuildada com os patches do WinZapp (neonize + whatsmeow + meowcaller) usando Go 1.26.12. A `.so` exporta `CallsConfigure`, `CallDial`, `CallAnswer`, `CallHangup`, `CallReadAudio` e `CallWriteAudio`, e `Ponte.disponivel()` retorna True. O cx_Freeze copia a DLL do venv para o `.deb`.
- Receita: `build_neonize.py prepare --force` → `generate` → `build` → `install --venv`.

## 2026.12.23.5

- **Atualização no Linux usa o .deb**: `_atualizar` (janela.py) tentava `baixar_diferencas` antes e, no Linux, caía no zip inteiro quando ela falhava ("sem lista de arquivos"), e então `extrair` podia estourar `BadZipFile` ("O arquivo da atualização está corrompido."). Agora com `plataforma.LINUX and lanc.url_deb` baixa o `.deb` e o `aplicar` instala pelo apt.
- **Download incompleto recusado**: `atualizador.baixar` compara os bytes recebidos com o Content-Length antes de conferir o hash e avisa "A atualização veio incompleta", em vez de deixar o erro aparecer depois como zip corrompido.
- **Prism**: ver 2026.12.23.4 (worker recompilado achando a libprism ao lado do executável).

## 2026.12.23.4

- **Prism no pacote Linux**: o `prism_worker` compilado é o versionado em `provedores/bin/prism_worker` (10 MB, funciona: `INIT_RC 15`). O workflow deixou de compilá-lo: o build cx_Freeze de um script solto gerava um binário quebrado (`ModuleNotFoundError: No module named '__init__prism_worker'`) e o `cp` sobrescrevia o worker versionado. O `| head -2` escondia o erro. Agora o workflow verifica `INIT_RC` e falha se o worker não responder.
- **setup_cxfreeze_linux.py**: sem o `Executable` separado do worker.

## 2026.12.23.3

- **Discord, árvore acessível**: `arvore_discord` passou de `wx.TreeCtrl` (GTK não expõe os itens ao AT-SPI, só "painel") para `wx.ListBox` com lista achatada: indentação + ▶/▼, Direita abre, Esquerda fecha, Enter abre o canal, F10 ou a tecla Aplicativos abre o menu. A guarda `_popular_discord_em` e a seleção preservada por chave/índice evitam o loop de repopulação.
- **Menus, separador**: `_aplicar_menu` guardava o objeto do registro e `Remove()` estourava a assertion do wx; agora guarda o separador que entrou no menu.
- **CI Linux**: o `.deb` sai do `setup_cxfreeze_linux.py` (cx_Freeze) e o `prism_worker` também, sem PyInstaller no Linux.

## 2026.12.23.2

- **Discord, importar token do navegador em Linux e macOS**: `discord_token_navegador._raizes_do_sistema()` resolve as raízes por sistema (LOCALAPPDATA/APPDATA no Windows, `~/.config` no Linux, `~/Library/Application Support` no macOS). Perfis Chromium, Firefox (inclusive snap e Flatpak), e app Discord nos caminhos de cada um. No Windows nada muda.
- **Pareamento do Signal**: o painel do QR usa `INSTRUCOES_QR_SIGNAL` quando o serviço não é WhatsApp (antes mostrava o texto do WhatsApp).

## 2026.12.23.1

- **Detalhes e Enter em voz/áudio**: Ctrl+Shift+Enter passa a chamar `_detalhes_da_selecionada()` (vai direto a `_detalhes()`), em tecla global, caixa e lista de mensagens. `_detalhes_ou_marcador()` continua sendo o caminho do Enter (toca mídia).
- **WhatsApp, envio de mídia**: `_mensagem_de_midia` e o figurinha com áudio preenchem `mediaKeyTimestamp` (fora de canal, que não é cifrado). Sem o campo, o celular não decifrava a mídia.
- **Fala no build congelado (cx_Freeze)**: `_caminho_worker` em `acessibilidade/fala.py` escolhe o binário `prism_worker` quando `sys.frozen`, sem exigir o `.py`.

## 2026.12.21.5

- **Linux, sons do programa mudos (device guardado sem match)**: `_indice_dos_avisos` usava `indice_da_notificacao()` = `indice(nome) or _indice_padrao()` — `indice()` so procurava na hostapi default (ALSA) por `parecem_o_mesmo` e devolvia None p/ `HD-Audio Generic: HDMI 0 (hw:0,3)` (guardado do Windows, sem match aqui), caindo no primeiro/`None` cru. Com hostapi default ALSA, `device=None` vai ao sink ALSA errado (alto-falante interno) e `_SaidaDosAvisos._abrir` falhava sem log util. Agora `indice_da_notificacao()` = `resolver_indice(notificacao(), False)` (normaliza p/ padrao do sistema quando o nome nao casa — mesmo caminho das chamadas) e `_indice_dos_avisos` chama `resolver_indice` direto. Config local: `notificacao_saida`/`chamada_saida` HDMI limpas p/ padrao. Prova: indice 4 = `Default Sink` (PulseAudio/Fuxi), stream abre e roda.

## 2026.12.21.4

- **Linux, nota de voz com duração zerada**: `envio._preparar`/`_segundos_opus`/`_duracao_audio`/`converter_para_opus` usavam `int(round(...))` sem piso — nota <0,5s virava `seconds=0` (e as de ~1s, `seconds=1`) no `AudioMessage` do WhatsApp e no `DocumentAttributeAudio.duration` do Telegram, e o outro aparelho não abria/baixava. Agora todos usam `max(1, ...)` como `_duracao_m4a`. Diagnóstico provado: envio OK nos dois (log `voz enviado`), arquivo íntegro nos dois (servidor devolve byte a byte), download de notas recebidas OK — o defeito era só o metadado de duração.

## 2026.12.21.3

- **Linux, Prism no build congelado (de verdade)**: o pacote passa a embutir o binário `prism_worker` compilado (PyInstaller com o worker como módulo, sem GUI/wx) junto das DLLs do Prism (`libprism.so` + irmãs) em `provedores/bin/`; `_PrismLinux._comando_worker` usa esse binário em congelado (nunca `[sys.executable, worker.py]`, que reabria o Aurora e travava a abertura) e o interpretador em fonte/dev. `prism_worker.py` resolve as libs ao lado do próprio arquivo (sem caminho hardcoded do repo). Build do worker no CI (`build-release-linux.yml`): etapa dedicada com PyInstaller num venv mínimo, copiado p/ `provedores/bin/` antes do pacote grande.
- **Linux, sons de aviso mudos no pacote**: `_SaidaDosAvisos._abrir` cai p/ o player do sistema (`pw-play` → `paplay` → `aplay` → `ffplay` → `gst-play-1.0` → `mpv` → `xdg-open`, com WAV mono→estéreo temporário) quando o PortAudio falha/sem device, em vez de descartar o som em silêncio; `bipe`/`_tocar`/`_tocar_arquivo` logam o fallback. Antes o fluxo abria e qualquer exceção era engolida sem som e sem rastro.

## 2026.12.21.2

- **Linux, travamento em PCs de terceiros (build congelado)**: `_PrismLinux._subir` invocava `[sys.executable, prism_worker.py]`; no PyInstaller `sys.executable` é o próprio Aurora, então o “worker” reabria o app e o `readline()` do `INIT_RC` bloqueava a abertura (janela travada). Agora, congelado, o Prism é marcado indisponível sem bloquear (a fala volta ao leitor/`_leitor_ativo`) e, em fonte/dev, o `INIT_RC` é lido com `select` (timeout 5 s). `pre_inicializar_prism` também é no-op em congelado.
- **Linux, chamadas WhatsApp**: taxa que o device aceita (48000 Hz no ALSA cru do Fuxi; 16000 só no PulseAudio) com remuestragem; saída estéreo duplicada L+R; ganho `lig.volume` ao vivo (botões/Ctrl +/-); `_ligacao_ativa` olha provedor e motor (`_voz.ligacoes`/`_chamadas.chamadas`).
- **Linux, detalhes**: ramo dedicado Ctrl+Shift+Enter no `_char_hook` + tabela de aceleradores; `_tecla_mensagens` aceita qualquer Return sem Alt; Alt sozinho abre o menu e setas (315/317) não são mais tratadas como Alt.

## 2026.12.21.1

- **Linux, autoatualização (`Errno 13` + sudo)**: `pasta_de_espera` devolvia `<programa>.atualizacao` — no Linux o programa vive em `/usr/lib/aurora-social` (root), então baixar o `.deb` novo ali dava `[Errno 13] Permission denied`. Agora, no Linux, a espera fica em `tempfile.gettempdir()/aurora-social.atualizacao` (e o script `atualizar-aurora.sh` é gravado em diretório gravável). O `aplicar()` força `pkexec` no script destacado (pede a senha em janela; um `sudo` ali travaria sem terminal). `instalar_deb()` traduz "requires root privileges" para a mensagem com o comando `sudo apt install -y …` para rodar no terminal. Índice `apt-repo/` regenerado para esta versão (Filename aponta para o asset da release).

## 2026.12.21.0

- **Linux, Alt sozinho (menu)**: com base na documentação oficial do wxPython (`wx.KeyEvent`), no `KEY_DOWN` da própria tecla Alt, `AltDown()` já vem verdadeiro — a condição antiga (`not evt.AltDown()`) nunca abria o menu. Agora a intenção é marcada no `KEY_DOWN` e o menu abre no `EVT_KEY_UP` do Alt (onde o modificador já vem falso), com guarda contra Alt+F4 e combinações Ctrl/Shift. O popup é clonado em profundidade (`_clonar_menu_raiz`, mesmos ids, submenus aninhados preservados); `_aplicar_menu` recoloca itens/submenus com `AppendItem` (objeto já criado) em vez de `Append(item)`, que criava item novo com id `-1`. A âncora ausente em `_ajustar_menu_por_contas` cai para o fim do menu em vez de derrubar a montagem.
- **Linux, áudio**: a ordem de fallback do player do sistema quando o PortAudio falha passa a ser `pw-play` (PipeWire) → `paplay` → `aplay` → `ffplay` → `gst-play-1.0` → `mpv` → `cvlc` → `xdg-open`; `spd-say` saiu da lista (ele sintetiza fala, não toca mídia, e calava a reprodução).
- **Linux, chamadas**: o spec do build agora embute `pytgcalls`, `discord`, `livekit`, `sounddevice` e `soundcard` (`collect_all` + `hiddenimports`) — sem isso `modulos.instalado()` marcava os módulos como ausentes e as chamadas nem apareciam. O som do computador no Linux sai pelo monitor do PipeWire (`.monitor`) via sounddevice em `som_pc._abrir_monitor_pipewire` e `gravador.FonteSomInterno._init_linux` (antes era só o loopback WASAPI/`soundcard` do Windows). A captura do microfone do Discord usa `-f pulse` no Linux em vez de `-f dshow`.
- **Linux, leitor de tela**: a detecção por processo passa a incluir `linda` (o leitor de tela desta máquina) — antes só `orca/nvda/jaws/speakup/yasr`, então o Aurora falava pelo `spd-say` por cima do Linda.

## 2026.12.20.0

- **Linux, atalhos "Ir para"**: o menu mostra Ctrl+1/3/4/5/6 e a tabela de aceleradores registra `ACCEL_CTRL` (era `ACCEL_CTRL | ACCEL_ALT`, porque o gerenciador de janelas captura Alt+número). `janela.py` (`_criar_menus`, `_montar_tabela_de_atalhos`).
- **Linux, Alt+F4**: o tratador do Alt abria o popup do menu com Alt+F4 (só checava Control/Shift). Agora só a tecla Alt sozinha abre, e Alt+F4 segue para o sistema fechar a janela. O popup clonado é destruído no `finally` (depois do uso).
- **Linux, colar texto**: `EVT_TEXT_PASTE` abria a área de transferência no meio da colagem. `colagem.ler(so_texto=True)` checa o formato antes (`_pode_ter_midia`) e só abre o clipboard quando há arquivo/imagem; texto puro segue direto (`evt.Skip`).
- **Linux, leitor de tela único**: `aparencia.leitor_de_tela_ligado` também detecta o leitor pelo processo (`/proc/<pid>/comm`: orca, nvda, jaws, speakup, yasr) além do AT-SPI; `fala._leitor_ativo` e `Fala.falar` devolvem nada no Linux com leitor ativo (sem dupla voz). No Windows não muda.
- **Telegram, sessão única**: `_conectar` chamava `cliente.connect()` sem passar pela sessão salva; o Telethon reenviava `InitConnection` e o Telegram listava a conexão como aparelho novo. Agora `session.set_dc(dc_id, endereço, porta)` antes de conectar (aceita sync ou coroutine).
- **Telegram, sistema real**: `system_version` deixa de ser "Windows" fixo e vem de `SISTEMA_DA_CONTA` (platform/sys).

## 2026.12.19.1

- **Saem do experimental** (`config.OPCOES`, agora ligadas de fábrica; quem já tinha mexido na caixa mantém a escolha): chamada em espera, adicionar participantes à chamada e chamada por link (categoria Mídias), enquetes avançadas do WhatsApp (Mensagens). Sem relato nenhum em semanas e uso real (18% a 23% dos resumos de uso as tinham ligadas). Mensagens de erro e o guia apontam para Configurações, Mídias. As chamadas em grupo e o chat de voz do Telegram seguem experimentais. Também **perderam a caixa e ficaram sempre ligadas**: enquetes avançadas do WhatsApp (`enquetes_avancadas_whatsapp`), pedir ao celular as conversas que o pareamento deixou de fora (`pedir_conversas_ao_celular`), buscar sozinho as mensagens que faltam ao reconectar (`varrer_ao_reconectar`) e listas do WhatsApp como filtro (`listas_do_whatsapp`); a chave que sobrar no config.json é ignorada.
- **Meta AI comum**: só o Muse recebe o texto embrulhado (`wrapBotPlaintext`, DLL); a Meta AI (`867051314767696@bot`) volta a responder a todas as mensagens, não só à primeira. A DLL do release precisa ser a nova.
- **Anexos do Muse**: o arquivo anunciado como documento pode vir cifrado com a chave de outro tipo de mídia (`invalid media hmac`, ex.: miniatura de cartão de link); `variantes_de_documento` e `_baixar_como_outro_tipo` tentam vídeo, áudio e imagem. Sem nome nem tipo, `armazem.extensao_pelo_conteudo` dá a extensão pelos primeiros bytes (png, jpg, gif, webp, pdf, mp4, ogg, mp3...).
- **Navegador interno: modo de leitura** (`interface/modo_leitura.py`, item "Modo de leitura (só o artigo)" no menu do Alt, atalho personalizável `navegador_leitura`): esconde a página e mostra título e texto do artigo; rodar de novo volta a página inteira, sem recarregar. Teste com WebView2 real: `testes/oculto_navegador_leitura.py`.

## 2026.12.19.0

- **Pedido de permissão do Muse**: o `hatchMetadataSync` (`protocolMessage` `AI_METADATA_OPERATION`) traz o evento `hitl.approval_record` (pending/resolved). `modelos.pedido_de_permissao` vira a mensagem com as ações `aprovar_muse` "Permitir"/"Negar"; `_decidir_permissao` envia `hitl.approval.decide` (`allow_once`/`deny`, `approval_id`). Testes em `test_permissao_muse.py`. Sem teste ao vivo (se o Muse aceita a decisão enviada pelo Aurora Social).
- **Muse separado da Meta AI**: `MUSE = "1807055946647697@bot"` ganha o nome "Muse" (`_nome_contato`, `_conversa` e na abertura do provedor; nome dado pela pessoa vence). `endereco_meta_ai` e `_resposta_da_meta_ai` ignoram o Muse. Novo item "Conversa com o Muse" no menu Novo (`ITENS_POR_SERVICO`, só com conta do WhatsApp).
- **Nome dos arquivos salvos**: mídias sem nome próprio saem como `image_aaaa-mm-dd_hh-mm-ss`, `video_…` e `audio_…` (`visualizadores.nome_para_salvar`), em vez do ID da mensagem.
- **OpenAI**: modelo padrão `gpt-6-luna`, transcrição `gpt-transcribe` e migração do modelo aposentado guardado na configuração (PRs #136 a #138). Nomes não confirmados com chave real.

## 2026.12.18.1

- **Arquivos do Muse (Meta AI)**: o arquivo vem em `passthrough_payload.jarvis_envelope.file_metadata` (`encrypted_media` com `direct_path`, chaves e hashes). Um arquivo vira DOCUMENTO baixável (`ficha_de`); dois ou mais ganham a ação `anexos` ("Ver arquivos anexados (N)"), com fichas derivadas `<id>#n` e diálogo de escolha na janela (`_ver_anexos`). Os arquivos chegam na edição final (`edit="last"`), tratada no tratador de edição. Confirmado ao vivo.
- **Opções do Muse**: `opcoes_da_meta_ai` aceita qualquer quantidade (inclusive 1) e ignora o aviso de mídia (pt/en) depois delas.
- **Ritmo do encaminhamento no WhatsApp** (`ritmo_de_envio.py`): `WA_RAPIDOS=50` mensagens por conversa e `WA_CONVERSAS_RAPIDAS=5` conversas por mensagem saem sem pausa; o resto vai para a fila lenta (~4 por minuto). Sem teste ao vivo.

## 2026.12.18.0

- **Opções do Muse (Meta AI) viram ações**: o Muse não manda botões, só texto com linhas "1. …", "2. …". `opcoes_da_meta_ai` (`whatsapp.py`) lê essas linhas no fim do texto de uma `richResponseMessage` (mínimo 2, numeração 1..N) e as expõe como ações `opcao_texto`; escolher uma envia o texto da opção (`responder_acao`). O Muse escreve a resposta por edições (`protocolMessage` tipo 14), então o tratador de edição recalcula as opções, e conversas `@bot` deixam de ser marcadas como "editada". Confirmado ao vivo.
- **Navegador interno**: item "Navegador interno" no menu Ir para; no menu Alt do navegador, "Ir para o endereço…" (campo de URL) e "Copiar o link da página atual". Os três têm slot de atalho personalizável, sem atalho padrão (os dois últimos na categoria "Navegador interno"). Confirmado ao vivo.
- **Botão da mídia Pausar/Continuar**: com o foco no áudio que está tocando, o botão de mídia vira "Pausar" e, pausado, "Continuar" (`janela.py`). Confirmado ao vivo.

## 2026.12.17.0

- **Contas juntas do mesmo contato**: opção `juntar_contas_do_mesmo_contato` (Mensagens, padrão desligada). `nucleo/contas_juntas.py` junta, na lista, as conversas individuais do WhatsApp cujo telefone é o mesmo em contas diferentes (soma das não lidas, mensagens das duas contas em ordem de hora); responder sai pela conta da mensagem e mensagem nova pergunta a conta. Fora da junção: busca ligada, arquivadas e trancadas. Sem teste ao vivo.
- **Threads**: a lista de conversas em threads passa a ser ordenada pela última resposta de cada thread, com marcador de não lidas e aviso, e Alt+2 no atalho. `nucleo/threads.py`. Sem teste ao vivo.
- **Volume dos sons**: opção `volume_dos_sons` (Sons, 0 a 100, padrão 100) para todos os avisos, bips e tom de chamada; abaixo de 100 toca pelo fluxo (o Beep do Windows não tem volume) com ganho aplicado a uma cópia; 0 desliga. Ao mudar o número toca um aviso de prova (`bipe(volume=...)`). Entra no backup das configurações. Sem teste ao vivo.
- **Erros de envio no Telegram**: grupo que proíbe áudio ou mensagem de voz e modo lento (com o tempo que falta, ex.: "1 hora", "1 minuto e 30 segundos") têm explicação clara em `_motivo` e `_tempo_de_espera`.
- **Tipo da conversa na lista**: novo item "Tipo da conversa (grupo, canal, comunidade)" no layout da lista, depois do serviço, desligado de fábrica; fala "grupo", "canal", "comunidade" ou "status" e fica vazio em conversa com pessoa (`lista_conversas.texto_do_tipo`). Layouts antigos o recebem desligado.
- **Membros online no título**: com `status_no_titulo` ligado, o título de um grupo aberto mostra "N online" (ex.: "Aurora Social: Nome (5 online)", "(Ana está digitando, 5 online)"). Telegram: `GetOnlinesRequest` ao abrir e a cada 30 s, só grupos e supergrupos (`_vigiar_online_do_grupo`, evento `OnlineDoGrupo`). WhatsApp: o servidor não dá a contagem; assina a presença de até 300 membros (`LIMITE_ONLINE_DO_GRUPO`, thread com pausa entre pessoas, sem a própria conta) e conta quem responde online, então o número é aproximado. Sem teste ao vivo.

## 2026.12.16.1

- **Conversas em threads** (relato de 16/12, Telegram): opção `conversas_em_threads` (Mensagens, padrão desligada), só em grupos. `nucleo/threads.py` (`raiz_de`, `contar`, `visiveis`, `rotulo`) agrupa pela cadeia `resposta_a` enquanto a original estiver na lista; resposta com original fora da lista fica solta. A lista mostra só as raízes, com "N respostas, Enter abre a thread" no fim da linha; Enter abre a thread (`_abrir_thread`), Esc volta (`_fechar_thread`, depois de cancelar download e filtro), com itens no menu de contexto. Ir a uma resposta escondida (busca, "ir para a respondida", citação) abre a thread certa. Mensagem nova que chega como resposta é avisada com "(em uma thread)". Nada é gravado; contador de não lidas, F5 e busca seguem usando a lista completa. Enter em raiz com respostas abre a thread no lugar da ação de mídia (a mídia fica no menu). Testes: `test_threads.py` e três em `test_janela.py`. Sem teste ao vivo.
- **Adicionar membro a grupo**: o diálogo de "Adicionar participante" fala do serviço certo (WhatsApp: telefone com país e DDD; Telegram: @usuário ou telefone) e ganhou o botão "Adicionar dos contatos...", que abre a lista de contatos com caixas (`DialogoConvidar`) e adiciona os marcados. O Telegram aceita `id:<n>` em `_administrar`. A lista não tira quem já é membro; o serviço devolve o erro. Sem teste ao vivo.
- **Feedback com o contato da conta**: o formulário preenche o número (WhatsApp) ou o @usuário (Telegram) da conta, valida o telefone por país (Brasil, Portugal) e recusa número sem DDD; `/admin` do Worker avisa quando o contato veio sem validação. `worker.js` ainda não publicado.

## 2026.12.16.0

- **Contatos duplicados e "sem nome" pelo endereço @lid** (relato do Luiz, 16/12): o pacote de histórico só trocava o `@lid` pelo telefone com o mapa do próprio pacote; a conversa ficava gravada como `NNN@lid`, "Contato sem nome", ao lado da conversa pelo telefone. (1) `_normalizar_id` pergunta ao WhatsApp (`get_pn_from_lid`) quando o pacote não traz o par. (2) `_unir_conversas_lid` (ao conectar e a cada pacote) passa as conversas individuais `@lid` já gravadas para o telefone e junta à do telefone se existir (`Banco.unir_conversa`: mensagens, recibos, fichas, mídias, posições, agendadas; a mensagem que existe nas duas fica a do telefone). (3) A mesma rotina dá o nome de perfil às conversas ainda "sem nome" ou só com o telefone. Sem par conhecido no WhatsApp, a conversa continua `@lid`.
- **Aviso ao fixar a quarta conversa do WhatsApp** (relato de 14/12): o limite de 3 fixadas é do WhatsApp, que desafixa a mais antiga. Fixar (uma ou várias) além de 3 numa conta WhatsApp pergunta antes ("Quer fixar mesmo assim?", padrão Não). `_confirmar_limite_de_fixadas` em `janela.py`.
- **Conversas para todos os grupos da conta** (conversa de comunidade que não aparecia, 14/12): `_atualizar_nomes_de_grupos` cria a conversa (vazia, data 0) de cada grupo/subgrupo de `get_joined_groups` que ainda não existe, exceto o contêiner `IsParent`, como o WinZapp faz. Opção `conversas_dos_grupos_da_conta` (Mensagens, padrão ligada). O log traz "N conversas criadas".
- **Pedido das conversas que o pareamento omitiu** (experimental, mesma causa): o iPhone corta o INITIAL_BOOTSTRAP em ~399 conversas. Com ≥390 no pacote, `_pedir_conversas_restantes` espera 90 s e manda ao celular `RECENT_CONVERSATIONS_ON_DEMAND_REQUEST` (tipo 15) em até 4 variantes, 75 s entre elas, parando ao chegar um bloco de tipo 9. O neonize 0.10 não conhece o tipo 15 (campo 13) nem o syncType 9: `conversas_recentes.py` monta o pedido em bytes e lê o tipo 9 dos campos desconhecidos. Opção `pedir_conversas_ao_celular` (Mensagens, padrão ligada). Só vale no pareamento; sem teste com celular real (no WinZapp nenhum respondeu). O tratamento do lote `OmittedConversationMetadata` (campos 25/28) não foi feito: exige recompilar a DLL e parear de novo.

- **Grupo de avisos da comunidade: lista e nome** (14-15/12): (1) em "Grupos da comunidade" o grupo de avisos (subgrupo padrão) faltava, porque `get_sub_groups` não o devolve; `detalhes_do_grupo` o completa com os grupos da conta ligados à mesma comunidade. (2) No servidor o grupo de avisos tem o nome da comunidade ("BETCLUB"), mas o celular o mostra como "Avisos"; `nome_do_grupo` passa a chamá-lo "Avisos - BETCLUB" (subgrupo padrão com comunidade-pai). (3) O aviso de estado `markChatAsRead` leva agora, na faixa, a chave da última mensagem (`messageRange.messages`), como o WhatsApp Web; hipótese para o iPhone que ignorava o aviso sem ela, sem teste ao vivo.
- **Comunidades do WhatsApp agrupadas, como os tópicos do Telegram** (15/12): a conversa ganhou `comunidade_pai` e `comunidade_nome` (colunas novas em `conversas`, gravadas por `_atualizar_nomes_de_grupos` e `_ao_entrou_no_grupo`; o nome vem do grupo `IsParent` de `get_joined_groups`). Com a opção `agrupar_comunidades` (Mensagens, padrão ligada), `_agrupar_comunidades` em `janela.py` esconde da lista os grupos da mesma comunidade (ao menos dois, fora arquivados e trancados, e sem busca) e põe no lugar um item só na memória, com a soma das não lidas. Abrir o item pergunta o grupo (o de avisos primeiro, que ali aparece só como "Avisos"); Esc no grupo volta a essa pergunta; "Marcar como lida" no item lê todos. Ids e históricos dos grupos não mudam. Sem teste com o celular.

- **Registro da forma das respostas da Meta AI e documento do Muse** (14-16/12): o WhatsApp Web mostra `mapeamento-inicial.md` dentro da resposta do Muse; o Aurora Social só mostra o texto "Document: nome" e o aviso "Media in this message can be viewed in WhatsApp on a device that supports it". O registro passou a guardar, sem textos, a forma de `richResponseMessage` (`resposta rica da Meta AI`), as chaves e os tipos das primitivas (`resposta da Meta AI`; lê `primitive` e `primitives`) e a forma das partes que não são texto comum (`parte da Meta AI <tipo>`). Conclusão do teste de 16/12: a resposta só traz partes `GenAIMarkdownTextUXPrimitive`, nenhum evento de documento e nenhuma parte desconhecida; o servidor não entrega o arquivo a clientes não oficiais. Fica sem suporte.
- **Botões de marcar em listas refeitas** (`encaminhar.py`, `enquete.py`, `contatos.py`): o aviso de marcar item com índice que já não existe (lista refeita por busca ou ocultação de duplicados) é ignorado, em vez de dar `IsChecked` fora do intervalo.

## 2026.12.14.0

- **Texto para a Meta AI/Muse (`@bot`)** (relato de 14/12): o Muse ignorava o texto do Aurora Social. O WhatsApp Web não manda o texto em claro ao agente: manda `secretEncryptedMessage` (AES-GCM com chave derivada do segredo da mensagem-âncora da conversa, o `botResponseTargetId` das respostas do Muse), mais os nós `meta` (origin `chat_list`) e `bot` (`direct_chat`) nessa ordem. A DLL passa a fazer o mesmo (`muse_envio.go`, `botsecret.go`, ajustes em `send.go` e `message.go` do whatsmeow); a âncora é aprendida das respostas e guardada em `muse_ancora.json` na pasta de dados. `_marcar_para_robo` manda messageSecret, fuso, as 26 capacidades e limitSharingV2. Sem âncora/segredo o envio sai sem embrulho (o Muse ignora). Confirmado ao vivo.
- **Respostas ricas da Meta AI (cartão de conector)**: o Muse responde com `richResponseMessage`; partes de tipo desconhecido com "Connector", "ActionCard" ou "Card" no nome (ex.: `GenAIMuseConnectorActionCardPrimitive`, a oferta de conectar o GitHub) não viravam texto e a mensagem aparecia como "sem suporte". `_texto_de_primitivo` agora junta os textos soltos do cartão (`_textos_soltos`: title, subtitle, text, body, label etc.) e registra a forma no log ("parte da Meta AI desconhecida"). Teste: `test_parte_desconhecida_da_meta_ai_mostra_os_textos`. O cartão de conectar (`action: CONNECT`, com `title`, `subtitle` e `action_url`, visto no log em 14/12) ganhou texto próprio ("A Meta AI oferece conectar GitHub." + descrição) e o link vira botão "Conectar GitHub" (`_botoes_da_meta_ai`, só `http`/`https`), igual aos botões de link de empresa. Teste: `test_cartao_de_conectar_da_meta_ai_vira_texto_e_botao`. Botões que começam com "Conectar" abrem sempre no navegador externo (o escolhido ou o padrão do Windows, `abrir_link(url, externo=True)`), porque a autorização pede login na Meta e não avança no navegador interno.

## 2026.12.12.0

- **Be My Eyes**: item "Descrever com o Be My Eyes" no menu de contexto de foto e figurinha, só quando o app da Microsoft Store está instalado (`nucleo/be_my_eyes.py`: acha a classe `AppX*` no registro e abre uma cópia temporária da imagem com ShellExecuteEx, caminho absoluto). A resposta é lida por UI Automation (script PowerShell, saída JSON só ASCII, aceita só resposta nova e espera 3 s sem mudança) e gravada em `_ia_resultado` com provedor "Be My Eyes". Opções `be_my_eyes_capturar` (ligada) e `be_my_eyes_fechar` (desligada), em Configurações. Como o Be My Eyes já fala o texto pelo leitor de tela, o Aurora Social só diz "Descrição na mensagem." (`_ia_resultado`). Testes: `test_be_my_eyes.py` e `test_janela.py`.
- **Dispositivos de som nas Configurações**: botão "Dispositivos de som (saída e microfone)..." na categoria Mídias (não aparece na busca); abre a janela de dispositivos com a de Configurações como dona (`_escolher_dispositivos(dona=...)`) e devolve o foco ao botão. Teste: `test_botao_de_dispositivos_abre_a_janela_por_cima_das_configuracoes`.
- **Chamada recebida que fica "tocando" na conversa**: quem desliga ou recusa aqui não recebe o aviso de fim do servidor, então a linha ficava "recebida, tocando". `chamadas_whatsapp` avisa o fim (`encerrada_aqui`) e `_fechar_registro_da_chamada` troca a linha pelo resultado; só a primeira chamada por id tem efeito. Testes em `test_provedor_whatsapp.py`.
- **Lista de opções (PR #125)**: `fechar_chamada_ao_encerrar` entra no grupo de Chamadas de voz e vídeo em `nucleo/configuracoes.py` (`test_grupos_de_opcoes.py`).

## 2026.12.11.2

- **Fechar a janela da chamada ao terminar** (PR #125, de Tadeu): opção `fechar_chamada_ao_encerrar` (Configurações, Mídias, Chamadas de voz e vídeo; desligada) e caixa na janela da chamada; `_atualizar_dialogo_chamada` fecha a janela quando a chamada acaba e `DialogoChamada.fechar` ignora segunda chamada. Teste: `test_fechar_a_janela_ao_encerrar_so_com_a_opcao`; a janela real foi conferida em área oculta (caixa depois de Ocultar e antes da lista).
- **Avisos de online calados ao gravar** (relato de 11/12): "ficou online" e "saiu do online" (`_registrar_online`, `interface/janela.py`) não passavam por `_avisos_calados()`; agora ficam em silêncio com "Calar os avisos ao gravar voz" (e em chamada, se a opção estiver ligada). Sem teste ao vivo.

## 2026.12.11.1

- **Abrir conversa grande mais rápido** (relato de 09/12, item 7): `formatar` (`nucleo/modelos.py`) chamava `extras_de` (json.loads e ~24 campos) umas 15 vezes por mensagem; agora `formatar` lê os extras uma vez e `extras_de` reaproveita enquanto a mesma mensagem e os mesmos `extras` estão em uso (`threading.local`, só dentro de `formatar`). 3000 mensagens: 0,302 s para 0,140 s. Não foi medido o caminho completo de abrir a conversa.
- **Bot de descrição do Telegram sem resposta**: o erro agora diz que o bot pode estar fora do ar, quantos segundos se esperou e sugere outro provedor; o log registra o tempo (`_conversar_com_o_bot`). Relato do bot Amélie parado desde 06/12.
- **Saída de membro só para admin** (relato de 09/12, item 6): o aviso "X saiu do grupo" (quem sai por conta própria) só é guardado se esta conta é administradora do grupo (`_sou_admin_do_grupo`; na dúvida, avisa), como o WhatsApp faz desde 2022. "Você saiu" e remoções por um admin seguem avisando.
- **Diagnóstico do nome de contato**: `_ao_mutacao_de_contato` registra "mutação de contato do celular: completa=..., apagado=..." para saber se o aviso chega (relato de contato renomeado no celular que não mudou no Aurora Social, 11/12).

## 2026.12.11.0

- **Presença do WhatsApp voltou a funcionar** (relato de todos, 10/12 ~21h): o servidor da Meta passou a ignorar em silêncio (sem ack nem erro) as assinaturas de presença feitas pelo número; só responde às feitas pelo endereço LID. A DLL (`whatsmeow` `presence.go`, `SubscribePresence`) agora assina pelo LID quando o conhecido (`AURORA_SOCIAL_PRESENCA_LID=0` volta ao número), e leva `id` no nó e sessão unificada síncrona (PR whatsmeow#1325). `_ficar_disponivel` ficou simples. Confirmado ao vivo: 33 de 40 respostas (antes 0 de 200). Diagnóstico de pacotes (`AURORA_SOCIAL_PACOTES`) agora registra também o que se envia. Cópias em `docs/neonize`.
- **Atualização por etapas faladas**: "Etapa 1 de 4: verificando o que mudou", 2 baixando, 3 preparando, 4 fechando e atualizando, ditas pela voz; o tamanho do download deixou de ser mostrado (era o do pacote inteiro, enganoso com a atualização por diferenças).
- **Feedback pelo Telegram só com @usuário**: número de telefone não é mais aceito (`relatos.contato_de`), porque só se responde no Telegram a quem está nos contatos.

## 2026.12.9.0

- **Trecho da lista de conversas do Telegram desatualizado** (relato de 09/12, dois exemplos): o Telegram manda, com cada conversa, a última mensagem dela, mas com o Aurora Social fechado (ou sem aviso ao vivo) o contador e a data mudavam sem a mensagem ser guardada, e a lista mostrava a anterior. `telegram._guardar_ultimas` grava só as que faltam (regravar apagaria o que só existe aqui, como a transcrição; fóruns ficam de fora). `Janela._conferir_previas_velhas` relê os trechos quando a conversa chega com data mais nova que o trecho (no máximo a cada 30 s).

- **Mensagem apagada para todos mantinha o trecho e a IA** (`modelos`: o trecho e os itens da IA ignoram mensagem `apagada`; o aviso REVOKE do WhatsApp zera `previa` e `ia`).

- **Status visto no celular ficava não lido** (relato de 09/12: "Status de Comida Caseira" com 1 não lida): o celular manda recibo `RECIBO_LIDO_POR_MIM` pelo chat `status@broadcast`, que não casava com a conversa `status:<autor>`. `whatsapp._status_visto_em_outro_aparelho` acha as mensagens pelos ids (`banco.mensagens_por_id`), baixa `nao_lidas` (nunca abaixo de zero), tira os ids de `_nao_lidas` e publica a lista. Se o recibo não traz ids guardados, só registra no log. Com o Aurora Social fechado o recibo pode não chegar.

- **Chamada atendida pelo Aurora Social ficava "perdida" na conversa** (relato de 09/12, Rodrigo Paiva, 6 min de chamada): o servidor só manda o aviso de "atendida" aos outros aparelhos, então `dados["atendida"]` ficava vazio e o fim virava "perdida". `ChamadasWhatsApp.atendida_aqui` (chamado em `_ao_conectar`) avisa `whatsapp._chamada_atendida_aqui`; a linha passa a "Chamada de voz atendida, durou …" (`chamadas.texto_na_conversa`, fase `atendida_aqui`).

- **Registros novos**: conversa apagada no celular (id e motivo de ignorar ou manter); no diagnóstico do alto-falante da chamada, lacunas sem quadro e a maior (`_DiagnosticoDoAltoFalante.sem_quadro`).

## 2026.12.8.0

- **Segundo endereço oficial da página do projeto**: `ohackercego.github.io/aurora-social` passa a constar, ao lado de `reffehcsoibaf.github.io/Aurora Social`, no aviso de cópia não oficial (`copia_oficial.ENDERECO_OFICIAL`), no README, na seção Verificar um arquivo da página e nas notas da Release (`publicar.py`).

- **Tecla Espaço nas mídias** (pedido de 07/12): opções `espaco_audio`, `espaco_imagem`, `espaco_video` e `espaco_pdf`, no botão "Espaço nas mídias" (Configurações, Mídias), paralelas às do Enter. Escolhas: nada (padrão), abrir, baixar, descrever com IA e, em imagem, vídeo e PDF, "legenda" (`Janela._mostrar_legenda`: abre a janela de texto com a legenda, ou avisa que não há). `_char_hook` trata o Espaço na lista de mensagens depois do modo de seleção (que marca) e `_enter_na_midia` passou a aceitar a ação. Teste em `test_janela.py`.

- **Limite de texto do Telegram** (4096 caracteres por mensagem, para todas as contas): a caixa de escrever para no limite (`SetMaxLength`, `EVT_TEXT_MAXLEN`), com bipe e fala. Nova opção `telegram_texto_longo` (Configurações, Mensagens; só com conta do Telegram): "limitar" (padrão) ou "dividir", que libera a caixa e, ao enviar, parte o texto (`janela.dividir_texto`: quebra de linha, fim de frase, espaço, corte seco) em quantas mensagens forem precisas, como o Unigram; só a primeira cita a resposta e as menções só valem sem divisão. Legenda de arquivo no Telegram: acima de 1024 caracteres não envia e avisa (`_legenda_longa_demais`; a conta Premium aceitaria 2048, o app não distingue).

- **Mensagem de erro do modo lento** (relato com logs de 07/12: áudio não enviado em grupo com modo lento): `telegram._motivo` reconhece `SlowModeWaitError` e diz o tempo de espera; o log de falha de envio de arquivo passa a registrar o nome e o texto do erro (o `ForbiddenError` genérico não dizia a causa).

- **Gravar chamadas dentro de "Chamadas de voz e vídeo"**: as quatro opções `chamada_gravar_*` saíram do botão próprio "Gravar chamadas" e entraram no grupo "Chamadas de voz e vídeo" (só mudou o grupo; guia atualizado).

## 2026.12.7.0

- **Atualizar baixando só os arquivos que mudaram** (pedido de 07/12; o zip tem 162 MB e quase sempre só o `Aurora Social.exe`, 19 MB, muda): `publicar.py` agora gera `arquivos.json` (caminho, SHA-256, tamanho, tamanho comprimido e a Release onde está a cópia) e sobe, como `<sha256>.gz`, só os arquivos diferentes dos da Release anterior (os iguais mantêm a Release de origem). `atualizador.baixar_diferencas` monta a pasta nova copiando o que já é igual na pasta em uso (conferido por SHA-256), baixando e conferindo o resto e pulando os módulos não instalados. Cai no zip inteiro (`UsarZip`) se a Release não tem `arquivos.json` (a primeira com ele, sempre), se falta cópia, se algo não confere ou se quase tudo mudou (80% do zip). O `arquivos.json` sobe por último na Release. Cancelar continua cancelando. Módulos não instalados não são baixados (a lista de módulos é a mesma da atualização pelo zip), e o `publicar.py` recusa publicar se o `arquivos.json` não bater com `Aurora Social.conferencia.txt`, para o validador de cópia oficial nunca acusar uma pasta montada assim. Testes em `test_atualizador.py`; sem teste ao vivo (só vale a partir da segunda Release publicada com o novo `publicar.py`).

- **Aviso de silêncio na chamada de voz do WhatsApp** (relato de 06/12, logs: chamada de 2 h em que o áudio do outro lado parou às 17:57 e o servidor só fechou a conexão às 18:01, sem aviso de encerramento): `nucleo/chamadas.VigiaDeSilencio` conta o tempo desde o último quadro de som recebido (`chamadas_whatsapp._receber`). Aos 20 s sem som, avisa (fala, botão **Permanecer na chamada** com o foco, `EstadoChamada.silencio`); se em 60 s a pessoa não tocar no botão, o Aurora Social desliga com a explicação. Se o som volta, diz "O áudio voltou." e zera a contagem; Permanecer só volta a avisar depois que o som voltar e sumir de novo. Só chamada de voz de um a um, só WhatsApp; opção `chamada_avisar_silencio` (ligada por padrão; desligada não avisa nem encerra). Testes em `test_chamadas.py`; sem teste ao vivo.

- **Comando para descartar a gravação em andamento** (pedido de 07/12): opção `gravar_comando_descartar` no botão Gravação, em Mídias: **Esc** (como sempre foi, padrão) ou **Shift mais Esc**. Com Shift Esc, o Esc sozinho não faz nada durante a gravação por atalho (nem fecha a conversa, o que descartaria sem querer). Testes em `test_janela.py`; sem teste ao vivo.

- **Salvar o contato também na agenda do celular** (pedido de 07/12): as janelas Adicionar, Editar e Salvar contato ganham a caixa "Salvar também na agenda do celular" (desmarcada por padrão; só onde a conta aceita, o WhatsApp). Marcada, o aviso `contact` vai com `saveOnPrimaryAddressbook` ligado, como na caixa do WhatsApp Web, e o celular decide se grava na agenda (precisa da permissão de Contatos). Sem teste no celular.

- **Limite de tamanho dos arquivos da IA pela documentação de cada provedor** (06/12; ver `docs/decisoes.md`): `ia/limites.py` guarda o limite por tipo de mídia com fonte e data; recusa real do provedor vira o limite aprendido da conta por 30 dias (`ia_limites_aprendidos`, fora do backup). Gemini acima de 14 MB usa a API de arquivos (`ia/gemini_arquivos.py`, até 2 GB). Sem teste ao vivo.

- **Navegador interno: pasta dos downloads** (opção `navegador_pasta_downloads`, com botão Escolher a pasta; `sites_navegador.definir_pasta_de_downloads` grava no perfil do WebView2, vale na próxima abertura do navegador). Vazio: a pasta Downloads do Windows. Sem teste ao vivo.

- **Tirar uma pessoa do rastreio de Contatos online** (opção interna `online_ignorados`, botão "Não rastrear em Contatos online" nos detalhes da conversa; não mexe no status de presença do título).

## 2026.12.5.1

- **Status de presença no título com Contatos online** (relato de 05/12, logs: 100% das respostas de presença chegavam como "endereço não reconhecido"): o servidor responde pelo endereço LID e a assinatura era só pelo telefone, então a resposta não casava com a conversa. `_formas_da_pessoa` registra telefone e LID em `_observadas`/`_varridas`; as primeiras 3 respostas sem par vão ao log. Segunda causa (log local do projeto: varreduras repetidas com a conta já disponível voltavam com 0 respostas): o servidor só responde de novo quando algo muda, então ao abrir a conversa de uma pessoa já assinada pela verificação o título ficava sem status. `online.Registro.lembrar/ultimo` guarda a última resposta de cada pessoa (validade de 30 min, limpa ao desconectar) e `Janela` parte dela ao abrir a conversa; novidades chegam como antes. Sem alterar a disponibilidade da conta (o celular não passa a tocar). Sem custo de tamanho; uma resposta em memória por pessoa verificada.

## 2026.12.5.0

- **Filtrar por participante** (menu da mensagem, em grupos): `Janela._filtro_autor` faz `_mensagens_atuais` deixar só as mensagens da pessoa (por `remetente` e `formas_do_endereco`, como o silenciar); Esc (`_limpar_filtro_autor`) ou "Mostrar todas as mensagens" desfaz; abrir outra conversa zera. Vale para as mensagens já em memória. Sem custo de tamanho ou consumo.
- **Pessoas das conversas trancadas em Contatos online** (opção `online_trancadas`, Privacidade, Conversas trancadas; desligada de fábrica): com ela, `Janela._trancadas_no_online()` faz a verificação de presença e o tipo Contatos online incluírem as conversas trancadas mesmo escondidas. Abrir a conversa (`_abrir_conversa`) ou o menu dela (`_menu_conversa`) passa por `_liberar_para_conversa`, que pede o código secreto; certo, as trancadas ficam liberadas (vigia e esconder ao sair valem) sem trocar de tipo.
- **Treinamento do teclado** (Control+F1, menu Ajuda; `nucleo/treinamento.py`, `Janela._treinamento_do_teclado` e `_tecla_do_treinamento`): ligado, cada combinação apertada na janela principal é falada com o que faz (função de menu pelo atalho em uso, teclas fixas por foco: conversas, mensagens, caixa) e nada é executado; Control+F1 ou Esc sai. Enquanto liga, a tabela de aceleração fica vazia para o Windows não executar a função antes do `EVT_CHAR_HOOK`. Só vale na janela principal (diálogos seguem normais). Alt sozinho ainda pode abrir o menu ao soltar a tecla.
- **Tipo "Contatos online" desligado de fábrica** (opção `online_lista`, `modelos.tipos_visiveis(trancadas, online)`): sem a caixa ligada em Configurações, Interface, Contatos online, o tipo some da caixa e do menu de tipos e nenhuma verificação de presença é feita. Ao fim de cada verificação a conversa aberta é assinada de novo (`_reassinar_conversa_aberta`), para o "visto por último" não se perder.
- **Tamanho da mensagem citada ao responder** (`nucleo/modelos.py::citacao`, opção `citacao_tamanho`): o corte fixo de 80 caracteres virou opção (80, 150, 300, 600 ou inteira; padrão 150), aplicada ao renderizar a lista (`definir_limite_citacao`).
- **Aviso de "ficou online" desligado de fábrica** (`nucleo/online.py::AVISO_PADRAO` = "nao"; antes "todas"): usuários reclamaram do recurso novo (no WhatsApp ele mantém a conta online enquanto a janela está em uso, e o celular deixa de tocar). Quem já escolheu um valor mantém; quem nunca mexeu passa a ficar sem o aviso. A lista "Contatos online" só verifica quando a pessoa entra nesse tipo de conversa.
- **Favoritas mantidas ao limpar no celular** (`provedores/whatsapp.py::limpar_conversa(manter_favoritas)`, `LIMPA_MANTENDO_FAVORITAS`, `Janela._limpar_no_celular`): com a opção de manter favoritas, o `clearChat` vai com o índice `"0"` (em vez de `"1"`, que apaga também as favoritas), para o celular não perdê-las (relato de usuário). Sem teste no celular.
- **Status de grupo V2** (`provedores/whatsapp.py::EMBRULHOS`): `groupStatusMessageV2` tratado como envelope da V1, em vez de "mensagem sem suporte". Sem exemplo real para confirmar.

## 2026.12.4.0

- **Conferência de autenticidade com módulos tirados** (`nucleo/copia_oficial.py::diferencas`): a conferência comparava a pasta com a lista completa da Release, então uma cópia instalada ou portátil sem algum módulo (só WhatsApp, só Telegram) aparecia como "Cópia não oficial do Aurora Social" e deixava de buscar atualizações (relato de usuário que gerou uma portátil de cada). Agora os arquivos dos módulos fora de `modulos-instalados.txt` (pelo `modulos.json`) saem da lista esperada. Módulo marcado que perdeu arquivo, ou arquivo a mais, continua sendo alerta.
- **Mensagem oculta dos aparelhos conectados** (`provedores/whatsapp.py::conteudo_de`): o `placeholderMessage` do WhatsApp (tipo `MASK_LINKED_DEVICES`, relato do Wanderley com a conversa "Yahoo") aparecia como "mensagem sem suporte ainda". Era um código de verificação do Yahoo: o WhatsApp esconde esse tipo de mensagem dos aparelhos conectados e só entrega o conteúdo ao celular, por segurança. A mensagem agora diz isso e manda ver no celular. O registro passa a anotar o tipo exato do marcador.
- **Contatos online e aviso "ficou online"** (`nucleo/online.py`, `nucleo/modelos.py::FILTROS_TIPO/passa_filtro`, `nucleo/eventos.py::ProgressoPresenca`, `provedores/whatsapp.py`, `provedores/base.py`, `interface/janela.py`, `config.py`): novo tipo de conversa "Contatos online", que lista, em ordem alfabética, quem está conectado agora. O WhatsApp só informa a conexão de quem se assina, então o provedor faz `verificar_presenca(ids)` numa thread própria: `subscribe_presence` pessoa por pessoa, com pausa de 0,15 s, mais 3 s no fim para as últimas respostas; cada resposta sai como `ev.Presenca` (o id vem de `_varridas`, além de `_observadas`) e o andamento como `ev.ProgressoPresenca` (a janela fala 25, 50 e 75 por cento e "Lista atualizada: N contatos online"). Quem verificar vem de `online_origem` (conversas iniciadas; só contatos salvos, pela agenda; só pessoas dos grupos; tudo) e `online_quantidade` (30 a 500 ou todas, das mais recentes; as fixadas entram sempre). As conversas arquivadas também são verificadas; as trancadas só quando estiverem à vista (sem código exigido, ou código já digitado), para não revelar quem está trancado (`com_trancadas`). A resposta com endereço LID é ligada de volta ao número assinado, e cada verificação registra no log quantas respostas chegaram. Pessoas de grupo sem conversa viram `Conversa` transitória em `_online_extras` ("Nome (do grupo X)"); Enter cria a conversa (`_adotar_conversa_do_servidor`). A conta fica disponível por `_precisa_disponivel()` (conversa aberta, verificação em andamento ou janela em uso com o aviso ligado); sair da janela volta ao normal em 20 s, para o celular tocar. Aviso "Fulano ficou online" (`online_avisar`: não avisar, só da conversa aberta, ou das 40 pessoas mais recentes, padrão) não fala de quem já estava online na verificação. O tipo não volta ao reabrir o programa e não entra nos filtros personalizados. As três opções ficam no botão "Contatos online" de Configurações, Interface (`grupo="Contatos online"`). Sem teste no WhatsApp de verdade. Telegram: `provedores/telegram.py::verificar_presenca` pede `users.GetUsersRequest` em lotes de 100 (pausa de 0,5 s), publica `ev.Presenca` online/offline pelo `status` de cada usuário (bots, a própria conta e quem esconde o status ficam de fora) e guarda as pessoas em `_varridas`; `_ao_usuario` passa a publicar online/offline ao vivo dessas pessoas mesmo sem a conversa aberta, o que alimenta o aviso "ficou online"; `nucleo/online.py::_pessoa_verificavel` aceita id numérico do Telegram; as três opções passam a `servico="whatsapp,telegram"`. Pessoas de grupos continuam só no WhatsApp.

- **Aviso "saiu do online"** (`nucleo/online.py::deve_avisar_saida`, `texto_aviso_saida`, `interface/janela.py::_registrar_online`, `config.py`): nova caixa `online_avisar_saida` (padrão desligada, `grupo="Contatos online"`, WhatsApp e Telegram). Fala "Fulano saiu do online." só de quem estava online e para as mesmas pessoas do aviso de "ficou online" (`online_avisar`; em "não avisar" fica calada). Também: `testes/test_provedor_whatsapp.py` trocava `time.sleep` do módulo sem `monkeypatch` e fazia `test_esperas_aninhadas...` falhar só na suíte inteira.

- **Gravar a chamada (WhatsApp)** (`midia/gravacao_chamada.py`, `provedores/chamadas_whatsapp.py::gravar/gravar_ao_conectar/_terminar_gravacao`, `nucleo/chamadas.py`, `nucleo/eventos.py::EstadoChamada.suporta_gravar/gravando` e `GravacaoDeChamada`, `interface/chamada.py`, `interface/janela.py`, `config.py`, `acessibilidade/fala.py`, `ferramentas/gerar_sons.py`): os quadros que já passam por `_enviar` (a voz da pessoa, depois do eco e do som do computador) e `_receber` (a da outra pessoa, depois do tira-retorno) são copiados para um WAV temporário em disco (PCM 16 bits, 16 kHz); o ritmo vem do microfone e a outra voz espera numa fila de no máximo 20 quadros. Ao parar, vira M4A (`converter_m4a`, 64 kbps estéreo ou 48 mono) ou WAV, estéreo (esquerda: a pessoa; direita: a outra) ou mono, numa thread à parte. Três jeitos: botão e item de menu `chamada_gravar` (Ctrl+Shift+Y), `ligar_gravar` e `chamada_atender_gravar` (botão Atender e gravar), que marcam `gravar_ao_conectar` antes de ligar ou atender. Desligar salva sozinho; erro de gravação para só a gravação, não a chamada. Quatro opções em `grupo="Gravar chamadas"` (`chamada_gravar_canais`, `chamada_gravar_formato`, `chamada_gravar_pasta`, `chamada_gravar_bipes`; pasta vazia = `pasta_salvar` ou `gravacoes_de_chamadas` nos dados) e dois eventos de som novos (`chamada_gravando`, `chamada_gravada`, três bipes subindo e descendo; só tocam com a caixa dos bipes), com um arquivo em cada pacote da casa (cerca de 100 KB no total). Telegram fica de fora: o áudio da outra pessoa vai direto ao dispositivo pelo `RecordStream`, sem quadros no Python. Sem teste ao vivo. Atalho global `atender_gravar_global` (sem tecla de fábrica, em Configurações, Atalhos): atende e já grava; entra em `ATALHOS_GLOBAIS` de `janela.py`, vale também na fala de toque sem janela e, com segunda chamada tocando, só troca de chamada.

## 2026.12.3.0

- **Instalador por módulos** (`nucleo/modulos.py`, `nucleo/pacote_de_modulos.py`, `nucleo/instalacao.py`, `interface/instalacao.py`, `ferramentas/modulos_do_pacote.py`, `ferramentas/empacotar/Aurora Social.spec`, `ferramentas/publicar.py`): módulos oficiais `whatsapp`, `chamadas_whatsapp`, `telegram`, `chamadas_telegram` (as chamadas dependem do serviço) e `imagem_video` (só o OpenCV; `av` fica no núcleo, pois o áudio depende dele; aviso de que é compartilhado). O PyInstaller roda com `noarchive=True` para classificar os arquivos por módulo; o zip leva `modulos.json`. O diálogo ganhou a caixa "Tipo de instalação" (completa, padrão, sem as caixas; ou por módulos). Só há `modulos-instalados.txt` quando falta módulo (sem ele a cópia tem tudo). Reinstalar com menos módulos troca a pasta sem os arquivos dos removidos e pergunta se apaga os dados (`modulos-apagar-dados.txt`, cumprido ao abrir via `contas.remover_dados`; padrão manter). `criar_portatil` aceita `modulos_marcados`. `atualizador.extrair(..., programa=)` poda a pasta nova pela lista; `MANTER` inclui a lista e o pedido. `modulos.instalado()` usa `find_spec`; imports preguiçosos; contas de módulo ausente ficam salvas e não conectam; menus, Chamadas, chat de voz, Meta AI, busca de canais, busca e escolha de serviço escondem o que depende de módulo ausente (`ITENS_POR_MODULO`). "Atalho na área de trabalho" vem marcado. Verificações no app empacotado em `ferramentas/medicao/` (combinações, instalador real, atualização, menus, repouso, diálogo). Aprovado por ele na instalação e desinstalação com adicionar/remover módulos; modo portátil sem teste dele.

- **Conversa lida avisa o celular também em conta comercial** (`provedores/whatsapp.py`, envio de `_conversa_lida_no_estado`): a conversa lida vai sempre também como aviso de estado, não só quando há mensagem apagada pelo autor; o recibo sozinho não tira a marca de não lida do celular quando a conta comercial fala por outro endereço (LID). Sem teste no celular.

- **Mensagem agendada nativa do WhatsApp** (`provedores/whatsapp.py`, `interface/agendadas.py`, `interface/janela.py`): recebe o pacote cifrado (`conditionalRevealMessage`), guarda em `<conta>-agendadas.json` e abre na revelação (evento 58 da DLL). No envio, `agendar_texto` e `agendar_arquivo` usam `SendScheduledMessage` (AES-256-GCM, meta `scheduled_message`) quando `agenda_nativa(quando)` (10 min a 14 dias, conectado, DLL nova, não canal nem status); a mídia sobe na hora e fica uma cópia em `agendadas`. Lista em `<conta>-agendadas-minhas.json` (id `n:<id>`); cancelar = `MESSAGE_UNSCHEDULE` (`edit=7`); mudar horário reagenda a mesma mensagem; `_fechar_nativas` registra na hora marcada; apagar em outro aparelho descarta a ficha. Fora da janela, continua a agenda local.

- **IA: "falharam antes"** (`nucleo/ia/servico.py`): `Resultado.falhas` guarda "Provedor: motivo" dos que falharam antes do que respondeu, e o log registra.

## 2026.12.1.0

- **Modelo de empresa com PDF, foto ou vídeo no cabeçalho vira mídia** (`provedores/whatsapp.py::cabecalho_de_modelo`, `conteudo_de`, `ficha_de`): o `templateMessage.hydratedTemplate` com `documentMessage`/`imageMessage`/`videoMessage` era lido só como texto, sem anexo nem botões de salvar/baixar. Agora a mensagem tem o tipo da mídia, o texto e os botões do modelo ficam como legenda e a ficha guarda o anexo para baixar. Relato do Feedback de 01/12 (com log).

- **Busca por critérios acha pelo telefone** (`nucleo/busca.py::_digitos_de_telefone`, `_telefone_casa`): "Conversa com … no nome" e "De quem tem … no nome" também casam com o telefone do endereço do WhatsApp (`…@s.whatsapp.net`) quando o texto digitado parece um telefone (só dígitos, `+`, espaços, parênteses, traços; 4 dígitos ou mais), com ou sem o código do país. Conversas por `@lid` e do Telegram seguem só pelo nome.

- **Encaminhar figurinha para o WhatsApp sai como figurinha, com o som** (`midia/envio.py::como_figurinha`, `dados_do_webp`; `provedores/whatsapp.py::_mensagem_de_midia`; `nucleo/encaminhar.py`; `interface/janela.py::_encaminhar`, `_enviar_um_item`): antes qualquer figurinha encaminhada saía como foto. Agora vai como `stickerMessage` (tamanho e animação lidos do WebP), e a figurinha com som leva o áudio embutido (`stickerMessage.audioMessage`, enviado a parte com chave própria); o áudio é baixado antes de escolher o destino, e se não puder, vai só a imagem (com aviso). Para canal do WhatsApp e para o Telegram segue como foto, como antes. Criar figurinha com som continua fora. Sem teste ao vivo: não se sabe ainda se o WhatsApp mostra o som na figurinha enviada.

## 2026.11.30.0

- **Meta AI volta, como provedor das listas** (`nucleo/ia/externos.py`, `bot:meta`; `interface/janela.py::_meta_ai_para`; `interface/configuracoes.py`): item "Meta AI (pela conta do WhatsApp)" nas listas de voz e áudio, imagens e figurinhas e vídeos, na posição escolhida entre os provedores e os bots; marcado, é tentado nessa vez. Sem @nome nem número (usa a conta do WhatsApp conectada); Configurar só diz isso e a privacidade. Se falhar ou pedir os termos pelo celular, segue a ordem da lista. A caixa antiga `ia_meta_primeiro` não volta; `externos.migrar` já a trata (quem a tinha marcada em versão anterior à 29.0 entra com a Meta na frente). Pedido do usuário depois de muitas reclamações pela retirada na 29.0.

- **O que se copia continua na área de transferência depois de fechar o Aurora Social** (`wx.TheClipboard.Flush()` logo após cada `SetData`, em `janela.py`, `busca.py`, `busca_canais.py`, `enquete.py` e `detalhes.py`): no Windows o wxPython copia por OLE, que guarda só uma referência ao programa, e ao fechar o texto sumia. Só copiar logs e o botão de Colaborar já chamavam o Flush. Relato de um programador que teve o mesmo problema em outro programa; sem teste ao vivo.

- **Descrição da IA como legenda ao encaminhar** (`config.py` `ia_ao_encaminhar`, desligada por padrão; `nucleo/encaminhar.py::legenda_da_ia`, `Item.legenda_ia`; `interface/janela.py::_enviar_um_item`): foto ou vídeo sem legenda que já foi descrito pela IA leva "Descrição: ..." de legenda (até 1000 letras). Com legenda, nada muda. Voz, áudio, figurinha, PDF e status ficam de fora (sem legenda ou limite curto). No Telegram, mesma conta, com o rótulo ligado, a mídia com descrição sai como mensagem nova (o encaminhamento original não aceita texto).

## 2026.11.29.0

- **Provedores de IA em lista por tarefa** (`interface/configuracoes.py`, `nucleo/ia`): caixa Tarefa (voz, imagem, vídeo, PDF, texto, tradução) e lista no molde de sons/atalhos, com ativar, Configurar, Subir e Descer; substitui os botões por mídia/provedor e `DialogoOrdemIA`. Bots do Telegram e do WhatsApp (`externos.py`, `bot:telegram`, `bot:whatsapp`) entram nas listas de voz, imagem e vídeo.
- **Tradução como tarefa própria** (`catalogo.TAREFAS` ganha `TRADUCAO`, `ia_ordem["traducao"]`): o bot tradutor (`bot:traducao`) fica nessa lista; migração copia a ordem do texto (flags `ia_traducao_na_lista`, `ia_bot_tradutor_na_lista`). Removidas as caixas `ia_bot_primeiro`, `ia_bot_traduzir` e `ia_meta_primeiro` (Meta AI sai).
- **Gemini sobrecarregado** (500, 502, 503 e afins) em `ia/servico.py`: tenta outro modelo do mesmo provedor antes de seguir ao próximo da lista.
- **Ordem da lista** (rádio) em Nova mensagem e Encaminhar (`nova_mensagem.py`, `encaminhar.py`).
- **Rótulo "Escreva para <nome>"** na caixa de digitar (`janela._rotular_caixa`, rótulo criado antes do campo).
- **Aviso de membros sem autor** (`lista_conversas.autor_da_mensagem` devolve "" para `AVISO_MEMBROS`).
- **Total de conversas ao abrir (Telegram):** `banco.esquecer_conversas_fora`, chamada em `telegram._atualizar_conversas` e ponte em `Bancos`; apaga só a linha da conversa ausente da lista do servidor, nunca com lista vazia. Logs de diagnóstico removidos.
- Testes: `test_ia.py`, `test_configuracoes.py`, `test_janela.py`, `test_banco.py`, `test_bancos.py`, `test_lista_conversas.py`, `test_nucleo.py`.

## 2026.11.28.2

- **Navegador interno num botão próprio** (Configurações, Interface): `config.OPCOES` com `abrir_links_em` e `navegador_lembrar_sites` em `grupo="Navegador interno"`. A janela do grupo (`DialogoGrupoOpcoes`) ganhou o botão da frase; as perguntas de apagar e as janelas da frase abrem com o diálogo aberto como dono. Na busca de Configurações, desmarcar "lembrar" também pergunta se apaga o que já estava guardado.
- **Extensão dos arquivos recebidos** (`armazem.extensao`): vem do nome do arquivo, de qualquer tamanho (antes só até 8 caracteres); sem extensão no nome, usa o MIME, ignorando `application/octet-stream`. `EXTENSAO_PADRAO` de documento ficou vazia e `guardar_enviada` não cai mais em ".bin".
- **Encaminhar pelo Aurora Social leva o rótulo "Encaminhada"** (opção `rotulo_encaminhada`, Configurações, Mensagens, ligada de fábrica): `enviar_texto` e `enviar_arquivo` ganharam `encaminhada=False`. WhatsApp: `_como_encaminhada` põe `ContextInfo.isForwarded` e `forwardingScore = 1` (texto simples vira `extendedTextMessage`); nas mídias o mesmo contexto entra por `_contexto_da_midia`/`_com_contexto`; canais ficam de fora. Telegram: com a mesma conta de origem, `PODE_ENCAMINHAR_ORIGINAL` e `encaminhar_original` usam `forward_messages` (aparece "Encaminhada de"); `Item.origem` guarda (conta, conversa, id) e vem de `preparar`; outra conta, tópico/comentário ou vindo do WhatsApp reenvia sem rótulo. A mensagem enviada ganha `extras.encaminhada`. Com a opção desmarcada tudo é reenviado como mensagem nova, como antes. Testes: `test_provedor_whatsapp.py`, `test_janela.py`. O teste de espera aninhada em `test_uso.py` ficou determinístico (comparava com tempo fixo e falhava sob carga).
- **Medida de fluidez no resumo de uso** (`nucleo/uso.py`, `interface/janela.py`): (1) `seguro` agora mede só o trabalho do tratador, descontando o tempo em que um `PopupMenu` ou uma janela modal (`ShowModal`, `MessageBox` e as caixas de entrada do wx) ficou aberta esperando a pessoa (`uso.esperando`, que não soma esperas aninhadas duas vezes; o wx é envolvido uma vez por `_contar_espera_da_pessoa`); (2) `RelogioDePulso` (wx.Timer de 100 ms na thread da janela, ligado com `wx.CallAfter`) mede o atraso de cada batida (`uso.Pulso`) e registra o que passa de 0,2 s como `_janela_travada` na lista de lentos, ignorando atrasos de mais de 120 s (suspensão do computador). Entra no mesmo resumo, no mesmo arquivo pendente e no texto de "ver o que é enviado"; o Worker aceita o nome e a página `/admin/uso` o rotula.
- **Volume do player e das mensagens de voz** (PR #107, relato de 28/11): `visualizadores._MotorMediaCtrl._aplicar_volume` reaplica o volume depois de `MediaCtrl.Load` e no `EVT_MEDIA_LOADED`, porque o controle do Windows volta a 100% ao carregar. Itens `volume_mais` e `volume_menos` em Mídias, sem tecla de fábrica, chamam `janela._mudar_volume` (5 em 5%, 0 a 100); `janela._volume` trata 0 como mudo e `_tocar_sem_janela` passa o volume guardado ao `Reprodutor`.
- **Toque de chamada espera o som terminar** (PR #108, relato de 28/11): `fala.duracao_do_som` (arquivo limitado a 15 s ou soma das notas do bip) e `janela._repetir_toque` usa `max(intervalo de fábrica, duração + 40 ms)` e cancela o `CallLater` anterior, para não haver duas cadeias de toque.
- **Filtro por categoria nos atalhos** (PR #109, pedido de 28/11): `Registro.categorias`, `ModeloConfiguracoes.atalhos_categorias` e a caixa "Categoria" em Configurações, Atalhos, combinada com a busca.
- **Esc para o áudio** (PR #111, relato de 28/11): opção `esc_para_audio` (Mídias, Reprodução de áudio), agora com três escolhas: `lista` (padrão: na lista de mensagens e nos botões depois dela, como antes), `janela` (qualquer ponto da janela, o que o PR fazia) e `nunca`; o primeiro Esc para o áudio e o seguinte faz o que fazia. Valores antigos True/False valem como janela/nunca. Removido o `_parar_audio()` do bloco antigo da lista.
- Testes dos PRs ajustados: `test_grupos_de_opcoes.py` (chave nova) e o teste do toque de chamada feita (duração do som fixa).
- Testes: `test_midias.py`, `test_configuracoes.py`, `test_grupos_de_opcoes.py` e `test_uso.py`.

## 2026.11.28.1

- **Novo pacote de sons "Padrão":** o Aurora Social agora vem com um pacote de sons próprio, o Padrão, que é o primeiro da lista e fica escolhido até a pessoa escolher outro (Configurações, Sons, Pacote de sons). Tem sons para mensagem nova, conectado, enviada, menção ou resposta, reação, grupo, canal, comunidade, download e tarefa prontos e toque de chamada; os eventos que ele não tem tocam o bip do sistema. Os bips que eram o padrão continuam como o pacote "Bips do sistema", e quem tinha escolhido esse pacote continua com ele.
- **Som de limite de lista, um para cada ponta:** o toque de "início ou fim de uma lista" pendia levemente para o canal esquerdo. Agora, ao bater no começo da lista (seta para cima no primeiro item), o som da casa toca espelhado e pende para a direita; no fim da lista (seta para baixo no último) continua como era, pendendo para a esquerda. Sons escolhidos por você tocam como sempre, sem espelhar.
- **Status do WhatsApp** (relato de usuária: mídias de status apareciam baixadas sem ela abrir): (1) `Midias._ao_evento` não baixa mais status sozinho, nem com "Automaticamente ao receber" (conversa `status:` ou tipo status); só baixa quando a pessoa abre. (2) `_limpar_status_antigos` passou a usar `limpeza.apagar_mensagens` e `armazem.apagar_conversa`: antes só o banco era limpo e os arquivos baixados ficavam órfãos no disco depois das 25 h. Mídias órfãs de status de antes da correção não são recolhidas (o registro delas já foi apagado e a pasta é um hash do id da conversa, sem como saber qual é de status). Testes em `test_midias.py` e `test_provedor_whatsapp.py`.

- Novo: Configurações, Interface, botão Navegador interno, "Levar senhas e campos do navegador comigo
  (frase)". Com uma frase de 8 caracteres ou mais, o que o navegador interno
  guarda (senhas e campos) passa a ser cifrado com uma chave tirada da frase
  (PBKDF2 + AES-GCM, em `navegador_sites.json`), e não mais só com o DPAPI. Ao
  ligar, tudo o que já estava guardado é convertido ali mesmo (o arquivo antigo
  fica em `navegador_sites.json.antes-da-frase`; o que o DPAPI não abre é
  descartado). Neste computador a chave do DPAPI abre sozinha; em outro, o
  navegador pede a frase uma vez por execução. Sem a frase, abre os sites sem
  preencher e não grava. A sessão (cookies do WebView2) não viaja.
- Mudado: o botão "Aviso falado de mensagem nova" saiu de Interface e agora fica
  dentro da janela "Conteúdo falado". Nele, os tipos de conversa (individuais,
  grupos e canais) viraram três botões, e cada um abre a janela com a lista e o
  modelo do seu tipo.
- Prévia da lista de conversas (interno, não entra nas novidades): no empate de hora (o Telegram usa segundos inteiros) a prévia agora fica com a mensagem de número maior, e cada mensagem nova registra no log se a prévia trocou. Não explica o relato de prévia parada por horas (Fernando 13:42Z x Patricia 17:07Z); causa ainda desconhecida, aguarda log.
- Corrigido: a sequência de áudios tocava a mensagem de um participante
  silenciado (a lista a escondia, mas a sequência lia todas). Agora pula o
  silenciado, sem cortar a sequência de "só os seguidos".
- Nova opção em Privacidade, desligada por padrão: "Ao silenciar um
  participante, apagar as mensagens dele também". Ao silenciar, o Aurora Social
  pergunta (Silenciar e apagar / Só silenciar / Cancelar); apaga as mensagens
  de agora e as que chegarem depois, em silêncio. No WhatsApp saem também do
  celular, como "apagar para mim" (pela fila com pausas das exclusões); no
  Telegram só do Aurora Social. Não dá para desfazer.
- Teste de extras da mensagem atualizado para o campo `encaminhada`.

## 2026.11.28.0

Por onde abrir os links (pedido de 28/11): opção `abrir_links_em` (Configurações, Interface, botão Navegador interno, "Ao abrir um link": navegador interno, padrão do Windows, perguntar, ou um navegador escolhido) e `abrir_links_navegador` (oculta, guarda o programa). `dialogos.abrir_link` despacha pelo modo; `_perguntar_destino` é a janela "Abrir link" com a caixa "Lembrar desta escolha". `nucleo/navegadores.py` lê os navegadores do registro (`SOFTWARE\Clients\StartMenuInternet`, HKLM e HKCU). Navegador escolhido que sumiu cai no padrão do Windows. Testes em `test_abrir_links_em.py`.

Sincronia inicial do WhatsApp sem rajada de sons (relato de 28/11): o silêncio dura até o `OfflineSyncCompletedEv`; com fila chegando, o vigia só encerra após `TEMPO_OCIOSO_COM_FILA` (600 s) sem mensagem ou `TETO_SINCRONIA` (1800 s); sem mensagens continua em 45 s. Ao fim, um só bipe + a fala de resumo. Telegram sem alteração. Testes em `test_sincronia_longa.py`.

Marca "(encaminhada)" nas mensagens recebidas encaminhadas (só na exibição; não altera o texto guardado). Testes em `test_encaminhada.py`.

Caixas de contatos saíram de Configurações, Interface e ficam só na janela Contatos.

Colaborar financeiramente (pedido dele, 27/11): `interface/colaborar.py` mostra a chave Pix (celular, nome e banco) num texto somente leitura, com o botão "Copiar a chave Pix" (a fala confirma). Entradas: Ajuda, "Colaborar financeiramente..."; botão na janela de versão nova, entre o texto das novidades e o Sim (`DialogoAtualizacao` ganhou o parâmetro `fala`); seção no `site/index.html` com botão de copiar. Testes em `test_colaborar.py`. **Sem teste dele no app real; novidades ainda sem texto aprovado.**

## 2026.11.27.1

Instalador sem numpy (relato de 27/11, 27.0): `import numpy` no topo de `acessibilidade/fala.py` (commit 3ba7e88) quebrava o instalador, que exclui numpy, telethon, neonize, cv2, soundfile, sounddevice, PIL e emoji, porque o `config` importa a fala ao carregar. O import saiu do topo (`outdata.clip`), e `test_instalador_sem_pacotes_pesados.py` importa os módulos do instalador com esses pacotes bloqueados.

Postar em canal do WhatsApp (pedido de usuário administrador de canal): a caixa de escrever fica liberada nos canais em que a conta é administradora; texto, link e mídia vão por `NewsletterSendMessage` da DLL (`canais_envio` no neonize-build). **Sem teste ao vivo.**

Voto em enquete de canal: a enquete guarda o `servidor_id` (id dado pelo servidor, `modelos`) e o voto vai por `canais_voto.go` na DLL. Só vale para enquetes novas (as antigas não têm o id). **Sem teste ao vivo.**

Comunidades (relato da Elaine, 27/11): `adotar_conversa` registra a conversa aberta por "Grupos da comunidade"; `_conferir_escrita` não marca mais "não participo" por não achar a conta na lista de participantes (só o erro 403 torna a conversa só leitura) e o rótulo "(você não participa)" saiu. Novo item "Entrar neste grupo da comunidade" para os grupos da lista de que a conta não faz parte (`entrar_no_grupo_da_comunidade`, DLL `comunidade_entrar.go`). **Sem teste ao vivo** (precisa de outra conta numa comunidade).

Navegador interno (pedido dele, caso do Uber "tamanho de tela incompatível"): item "Exibição de celular" no menu do Alt (agente de usuário Android e janela de 430 px, recarrega), lembrado por domínio. `nucleo/sites_navegador.SitesDoNavegador` guarda em `navegador_sites.json`, cifrado com o DPAPI, os campos marcados e preenchidos (por endereço e página; fora senha, cartão, código e CPF) e a senha (por endereço exato; só quando a página tem exatamente um campo de senha; pergunta Guardar, Agora não ou Nunca neste site). O script da página (`SCRIPT_DOS_SITES`) só aceita eventos confiáveis. "Esquecer os dados salvos deste site" apaga tudo do endereço. Nova caixa `navegador_lembrar_sites` (Interface, ligada): desligada, nada é guardado nem preenchido, e a janela pergunta se apaga o que já existe. Testes em `test_sites_navegador.py` e `testes/oculto_navegador_sites.py` (WebView2 de verdade, área oculta). **Sem teste com o Uber real.**

Volume nas janelas de reprodução: o `wx.Slider` nativo tratava cima e baixo ao contrário; `visualizadores._reproducao` passou a tratar as setas (cima aumenta, baixo diminui, passo do controle).

## 2026.11.27.0

Vídeo nas chamadas em grupo do WhatsApp (experimental, pedido dele, 27/11): nova caixa `chamada_grupo_video_whatsapp` em Recursos experimentais (desligada), que precisa das caixas das chamadas em grupo e de entrar em chamadas em andamento. Com ela, "Ligar com vídeo" numa conversa de grupo e o convite de chamada de vídeo em grupo levam a câmera, e o vídeo de cada pessoa chega numa imagem só, em grade (`ChamadasWhatsApp`, `Janela._ligar_para_grupo`, `suporta_video_em_grupo`). Sem a caixa, pedir vídeo em grupo só avisa e não liga. Veio do branch `video-em-grupo`, mesclado em 27/11 com a main dentro; os dois testes de janela que falhavam eram do teste (provedor falso sem o parâmetro `camera`; teste do tempo do "grupo só voz") e foram corrigidos. A DLL atual pode recusar vídeo em grupo (431 do servidor). **Sem teste ao vivo.**

Contatos apagados voltavam (relato do Valderi, 27/11, versão 23.1, com log; o log só tinha a rede, mas a causa está no código): "Obter os contatos das contas ao abrir" vem ligada e, a cada conexão, `trazer_contatos.salvar` copiava de novo para a agenda todo contato da conta que não estava nela, inclusive os que a pessoa removera em Contatos. Nova tabela `contatos_removidos` (conta, id): `Banco.remover_contato` anota o contato, `salvar_contato` (a pessoa adicionou de novo) tira a anotação, e `salvar` pula os anotados. Testes em `test_banco.py` e `test_nucleo.py`. Quem já apagou antes desta versão precisa apagar uma vez mais.

Grupos de comunidade que não aparecem (relato de 26/11, sem log): os detalhes de um grupo que pertence a uma comunidade agora têm o botão "Grupos da comunidade" com os grupos irmãos (`detalhes_do_grupo` pede `get_sub_groups` ao grupo-pai que `GroupLinkedParent` informa e tira o próprio grupo da lista); antes o botão só existia nos detalhes do grupo-pai, que nunca vira conversa. Cada um abre mesmo sem conversa guardada, pela mesma lista dos "Grupos em comum". Os grupos sem mensagem recebida já apareciam em Nova mensagem e Encaminhar (`grupos_da_conta`). Falta o log dela para saber se há outra causa.

Enviar a número que não está salvo (relato do Wanderley, 27/11, versão 23.1, com log): o envio falhava com `SendMessageError: no LID found for <telefone>@s.whatsapp.net`. A consulta `is_on_whatsapp` devolve o endereço interno (LID), que a correção de 23/11 descartava para não abrir conversa "+<LID>". Agora `confirmar_telefone` guarda o LID consultado (`_lids_consultados`, por telefone) e `_jid` o usa como destino do envio; o id da conversa continua sendo o telefone. Teste em `test_provedor_whatsapp.py`. **Sem teste ao vivo.**

Nome do arquivo ao encaminhar (relato do PR #96): o arquivo guardado leva o código da mensagem na frente (`<id>_nome`) e o encaminhamento mandava esse nome. `encaminhar.Item.nome_arquivo` traz o nome limpo (`armazem.nome_para_copiar`), `envio.preparar(..., nome=)` o usa mantendo a extensão real do arquivo, e `janela._enviar_um_item` e o recompartilhar status o repassam. Testes em `test_nucleo.py` e `test_envio.py`.

Formulários que consultam a empresa a cada tela (Grupo Guanabara, 24/11): quem fala com a empresa é a própria página da Meta, criptografando os pedidos com a chave pública dela; o WhatsApp Web avisa o aplicativo depois (`WAExtensionsDataChannelExchange`, respondido com nulo). A chave real só vem pela consulta MEX `xwa_extensions_get_flow_data` com o token do aplicativo do WhatsApp Web (a DLL recusa a mesma consulta sem ele, com 400). Obter esse token exigiria acessar o WhatsApp Web — e evitar justamente isso é o motivo de existir do Aurora Social, então essa troca não será resolvida assim (decisão de 25/11; chegou a existir uma opção `whatsapp_formularios_token` para colar um token obtido por fora, removida pelo mesmo motivo). Por ora, esses formulários avisam que o Aurora Social ainda não dá suporte a esse conteúdo e pedem para continuar pelo celular ou pelo WhatsApp Web (`ProvedorWhatsApp.buscar_formulario`, `ponte_flows.formulario_consulta_a_empresa`); os estáticos (Sicoob, 24/11: a consulta de CPF chegou à empresa e respondeu) seguem abrindo com a chave de reserva. Testes em `test_flows_whatsapp.py`.

Formulários das empresas do WhatsApp (Flow): capacidade de reconhecer esse tipo de conteúdo, sem caixa para ligar/desligar (decisão de 25/11: é pouca coisa a mais na funcionalidade, e algo raro de acontecer, não precisa de opção nem de rótulo "experimental"). O botão `formulario` abre `interface/formulario_whatsapp.JanelaFormulario`, um WebView2 que carrega a página da Meta `flows.whatsapp.net/flows-v2/wa-web/` (a mesma que o WhatsApp Web põe num quadro; ela só aceita quadro do domínio do WhatsApp, então no Aurora Social abre sozinha e `nucleo/ponte_flows.SCRIPT_DA_PONTE`, injetado no início, troca `window.postMessage` e entrega as respostas como eventos `message` vindos de `https://web.whatsapp.com`). `ponte_flows.Ponte` responde `WAExtensionsGetFlowData` (`dados_do_formulario`: JSON do formulário baixado de `web.whatsapp.com/flows/json/<flow_id>`, que é público, mais `public_key` da consulta MEX `xwa_extensions_get_flow_data`, id `40083220921276114`, variáveis `{request: {extensions: {biz_jid, flow_id}}}`, pela `NewsletterMex` da DLL; os demais campos vêm dos parâmetros do botão: `flow_token`, `flow_action`, `flow_action_payload` em base64, `www_proxy_secret`; valores fixos como no WhatsApp Web: `response_viewer` CONSUMER, `biz_platform` 4), `WAExtensionsGetClientAbProps` (o padrão de cada uma), `ConfigureNavBar` (título da janela), `Complete` (`resposta_final` vira o `paramsJSON` de um `nativeFlowResponseMessage` `galaxy_message` enviado por `responder_formulario`), `Close` e links; o resto responde nulo. O registro só guarda nomes de eventos e o formato dos dados (`ponte_flows.formato`), nunca o que foi preenchido. Testes em `test_flows_whatsapp.py` e `test_janela.py`. **Falta ver ao vivo**: na área de trabalho oculta a página carregou, pediu os dados e recebeu a resposta, mas o WebView2 fica lento ali e não deu para ver o formulário desenhado; formulários que dependem da empresa a cada tela (`data_api_protocol`) ainda não trocam dados com ela (`DataChannelExchange` responde nulo). Pesquisa em `docs/flows-whatsapp-pesquisa.md`.

Botão de formulário do WhatsApp (Flow, relato de 24/11, versão 23.1; confirmado no WhatsApp Web com o Grupo Guanabara: o botão "CLIQUE AQUI" abre um painel de formulário dentro do WhatsApp, e o do Sicoob Judiciário, "Iniciar atendimento", é do mesmo tipo): o botão `galaxy_message` não tem `display_text` (o rótulo vem em `flow_cta`), então o Aurora Social não o mostrava. `acoes_do_whatsapp` passa a criar a ação `formulario` (rótulo de `flow_cta`, id `flow_id`), `botoes` também lê `flow_cta`, e `_texto_interativo` chama a ação de "formulário do WhatsApp". Testes em `test_provedor_whatsapp.py` e `test_janela.py`. (No Aurora Social, `Janela._tocar_acao` chama `_abrir_formulario`, que abre de verdade os formulários estáticos e avisa nos que dependem de token, como descrito acima — essa frase genérica era de antes dessa parte existir.)

Modelo editável do aviso falado de mensagem nova (ideia do usuário, 26/11): `aviso_de_nova` passou a guardar um bloco por tipo de conversa (`tipos`: `privada`, `grupo`, `canal`), cada um com `ordem`/`ocultos`/`modelo`, com uma flag por item (`$New`, `$conversation_out`, `$Service`, `$Account`, `$Sender_Name`, `$Time`, `$Content`). `renderizar` troca as flags pelo texto de `janela._texto_do_aviso`; pedaço vazio (ou `conversa` na conversa aberta) sai da frase, com `_limpar` removendo ligações e separadores soltos, e modelo vazio não fala nada (o som segue). `definir_modelo` sincroniza o campo com a lista nos dois sentidos, `alternar` acrescenta/tira a flag e limpa o modelo quando não sobra nenhuma, `mover` continua mudando só a ordem da lista (a da frase é a do modelo) e repetir flag repete o pedaço. Config com um modelo só (ou sem `modelo`) é descartada: os três blocos voltam ao padrão `$New em $conversation_out. $Sender_Name, $Time, $Content`, que reproduz "Nova mensagem em Ana. Ana, 10:00, oi". `janela._texto_do_aviso` escolhe o bloco por `conv.tipo` (`privada`, `grupo`, `canal`); campo vazio cala só aquele tipo. Busca de configuração acha "modelo" e "inserir flag" para cada tipo. `DialogoAvisoNova` mostra um `BlocoAviso` por tipo (lista, `wx.TextCtrl`, mover, restaurar e botão de flag), com o rótulo "Informações" nomeando o bloco em cada um e um botão "Testar notificação" que toca `bipe(EVENTOS_EXEMPLO[tipo], servico=...)` e fala a frase com os dados falsos de `EXEMPLOS` (Juan Rebello, Aurora Social, Canal de atualizações do Aurora Social; WhatsApp/Ana, WhatsApp/Bia e Telegram/Aurora Social; conta "Minha conta", 10:00, "Mensagem de teste"), sem tocar em conversas reais, e `_abrir_aviso_nova` passa a usá-la; `inserir_flag` abre um `wx.Menu` ancorado no botão, com um item por flag; `self.Bind(wx.EVT_MENU, ..., item)` (no Windows o comando do popup vai para a janela, não para o menu) acrescenta a escolhida ao fim do campo com `SetInsertionPointEnd()` + `WriteText()` — `TextCtrl.InsertText` não existe no wxPython 4.3.2 e estourava `AttributeError` — e devolve o foco ao campo. `backup.opcoes_validas` passa a sane `aviso_nova` (antes só entrava em `EXTRAS`). Testes em `test_aviso_de_nova.py`, `test_aviso_modelo_ui.py` e ajustes no `wx_falso` (`Menu.Bind`/`Destroy`, `Window.PopupMenu`, `MenuItem.GetLabel`). Guia e novidades atualizados.

"Transcrever o áudio ou descrever a mídia selecionada" (`transcrever_descrever`) passou a ter slot em Configurações, Atalhos. Como o item depende do tipo da mensagem, ele entrou como item fixo do menu Mensagens (sem tecla de fábrica, como `copiar_ia`) para a tabela de aceleração ter um id estável; a ação usa `Janela._transcrever_descrever`, que mostra o texto da IA quando já existe (`_ia_ver`) e chama `_ia_processar` quando não existe. `_enter_na_midia` passou a usar o mesmo método. Avisa quando não há mensagem selecionada ou quando a mensagem não é mídia processável. Teste em `testes/test_janela.py`. **Sem teste ao vivo.**

Fila para seleção múltipla: `Janela._transcrever_marcadas` (chamada por `_transcrever_descrever` só quando o atalho veio sem mensagem explícita, no modo de seleção com o foco na lista) tira uma cópia de `_marcadas_msg()`, separa as que já têm texto, as sem mídia e as sem provedor, e põe as restantes em `FilaDeIA`, classe nova que guarda a mensagem atual e só entrega a próxima depois de `acabou`. As marcas são limpas antes de começar com `_sair_selecao(falar=False)`, porque cada conclusão redesenha a lista. `_consentir_midias_do_resumo` virou um adaptador de `_consentir_midias(msgs)`, que pede a autorização uma vez para o conjunto (inclui os provedores de voz quando há vídeo) e manteve o nome antigo para os testes existentes. O avanço acontece no `finally` de `_ia_pronto` (extraído da lógica antiga para `_ia_resultado`), então vale para sucesso, erro e PDF; `_ev_midia_baixada` também chama `_fila_acabou` nos caminhos de download cancelado ou com erro. `_iniciar_fila_ia` conta como falha a mensagem recusada na hora (mídia limpa, por exemplo) e segue; a fala de cada etapa deixou de interromper a anterior quando a mensagem pertence à fila, e o fim traz o total de sucessos e falhas. A ação também apareceu em `_opcoes_em_massa_msg`. Três testes novos cobrem ordem sequencial, descarte das que já têm texto/sem mídia e avanço após erro de download. **Sem teste ao vivo.**

Ajuste pedido na revisão da PR: a fila não abre mais `wx.MessageBox` por item que falha — nem em `_ia_resultado`, nem no erro de download em `_ev_midia_baixada` — para não exigir um clique por falha. O `fim(falhas)` passou a falar e a mostrar uma única janela com "N de M processadas; X falharam" (com "1 falhou" no singular). PDF na fila fala o texto em vez de abrir `_ia_ver`, pela mesma razão. Testes cobrem duas falhas seguidas sem janela no meio e só o resumo final, e o erro de download seguido de sucesso. **Sem teste ao vivo.**

Navegador interno (pedido dele): link de mensagem que não é um atalho do WhatsApp/Telegram (`wa.me`, `t.me`...) abre numa janela própria do Aurora Social pelo WebView2 (Edge), em vez do navegador padrão do Windows — `interface/navegador.JanelaNavegador`, sem barra de endereço (a pessoa só chega lá por um link, nunca digita um endereço à mão), com os comandos no menu Navegador, que o Alt abre (Voltar, Avançar, Recarregar, Abrir no navegador externo e Fechar; o Esc também fecha). As teclas Alt e Esc são pegas por um script dentro da página (o foco fica num controle do Edge e elas nem chegavam ao wx: o Esc não fechava e o Alt ficava com o Edge, e o NVDA demorava a responder; relato dele, 27/11), que avisa o Aurora Social pelo `AddScriptMessageHandler`; um link do WhatsApp/Telegram clicado dentro dessa janela volta a abrir pelo Aurora Social, e "abrir numa aba nova" continua na mesma janela. `dialogos.abrir_link` é o ponto único: tenta o navegador interno (`navegador.disponivel()`) antes do navegador externo, que segue valendo sem WebView2. Testes em `test_nucleo.py`. Sem teste ao vivo.

Guia de uso: diz que os avisos falados foram testados com o NVDA e o JAWS (antes só citava o NVDA); o menu Ferramentas na seção de menus passou a listar "Reiniciar o Aurora Social", que faltava; a seção "Gerenciar contas" ganhou o botão "Nova conta" (que faltava) e o parágrafo sobre a caixa "Guardar os dados de cada conta em uma pasta separada" e a pasta das contas (do PR do Tadeu, #79), que não estava documentada; a seção "Escrever e enviar mensagens" deixou de citar a tecla padrão de Responder (Ctrl+Shift+R) como se fosse fixa — agora referencia o item de menu e avisa que a tecla pode ter sido trocada em Atalhos, já que os atalhos são personalizáveis.

Controle de volume nas janelas de reprodução (pedido dele): vídeo e áudio tocado com janela ganham um `wx.Slider` de volume, que recebe o foco ao abrir a janela (setas para cima e para baixo mudam o valor, por ser o comportamento nativo do controle). Fora do controle, as setas continuam com suas funções de sempre (voltar/avançar, início, velocidade), pois o efeito de volume é só do próprio `wx.Slider` focado. `Reprodutor.volume` (0,0 a 1,0) escala as amostras no `_callback` de áudio; `_MotorMediaCtrl.volume` (vídeo e áudio pelo MediaCtrl do Windows) chama `SetVolume`. Valor guardado em `volume_reproducao` (0 a 100, opção nova em Mídias) para a próxima reprodução. Testes em `test_reprodutor.py`. Sem teste ao vivo (depende de ouvir o volume mudando de verdade).

Limpar e apagar a conversa também na conta do Telegram: diferente do WhatsApp, o Telegram guarda o histórico no servidor, então limpar ou apagar ali vale para todos os aparelhos ligados à conta, não só "o celular", e não precisa do celular aberto. `ProvedorTelegram.APAGA_NA_CONTA = True`, com `apagar_conversa`/`limpar_conversa` usando `DeleteHistoryRequest` (`just_clear` decide limpar ou apagar o diálogo; por padrão `revoke=False`, nunca apaga para quem mais está na conversa). As perguntas de "Limpar/Apagar a conversa (também no celular)" passam a dizer "na conta do Telegram" quando a conversa é do Telegram, "no celular" quando é do WhatsApp, ou "na conta" numa seleção com os dois (`Janela._onde_tambem`); o aviso "Abra o WhatsApp no celular..." só aparece quando alguma das conversas envolvidas é do WhatsApp (`_lembrar_celular`, parâmetro `convs`).

Apagar/limpar a conversa do Telegram também para quem mais está nela: além de na própria conta, agora o Aurora Social pergunta (sempre, mesmo com as confirmações desligadas, por não ter volta) se quer apagar também do lado de quem mais está na conversa — em privado quase sempre funciona; em grupo e canal, só com direitos de administrador (o Telegram recusa sem eles, e o Aurora Social tenta de novo só na própria conta). `ProvedorTelegram.APAGA_PARA_TODOS = True`, `apagar_conversa`/`limpar_conversa` com o parâmetro `para_todos` (manda `revoke=True` no `DeleteHistoryRequest`; falhando, repete com `revoke=False`). Pergunta nova em `Janela._perguntar_para_todos`, encaixada em todos os fluxos de apagar/limpar (uma conversa, várias marcadas, e sair do grupo e apagar).

Opção "Manter no computador o que eu apagar no WhatsApp do celular" generalizada para "Manter no computador o que eu apagar no serviço": agora vale também para o Telegram (mensagem própria apagada em outro aparelho ficava sempre removida daqui, sem olhar a opção; corrigido para seguir a mesma regra do WhatsApp, `MANTER["do_celular"]`). Chave da opção (`manter_apagadas_no_celular`) e do dado interno (`MANTER["do_celular"]`) continuam as mesmas, só o texto mudou.

Testes em `test_provedor_telegram.py` e `test_janela.py`. Sem teste ao vivo.

"Ver quem votou" da enquete, um por linha e texto somente leitura (pedido de quem usa): em vez de uma `wx.MessageBox` agrupando por opção ("Sexta (2): Ana, Bia"), a janela "Ver quem votou" abre com `dialogos.mostrar_mensagem` (texto somente leitura, com Copiar texto e Fechar), uma linha por pessoa: "Ana: Sexta", "Bia: Sexta, Domingo" (`modelos.linhas_de_quem_votou`, em ordem alfabética, ignorando quem tirou o voto). Anônimas continuam sem nada (o botão já fica desligado). Testes em `test_enquetes.py`.

Chamada em grupo recusada pelo WhatsApp (relato de 24/11, versão 23.1): o convite de uma chamada em grupo de vídeo tocava como chamada comum quando a caixa das chamadas em grupo está desligada; ao atender, o servidor respondia `server:431` e a pessoa via só "O WhatsApp recusou a chamada". Agora `ChamadasWhatsApp._ao_convite_de_grupo` guarda os convites vistos mesmo sem a caixa (`_vistos_de_grupo`), `_ao_receber` marca `_Ligacao.era_grupo` e, sem a caixa, avisa ao tocar (`TEXTO_GRUPO_SEM_A_CAIXA`); `_ao_terminar` explica a recusa `server:*` de uma chamada que era de grupo (sem a caixa: como ligar as caixas, vídeo em grupo não existe; com a caixa: só entra por voz). Chamada comum continua com a frase de antes. Testes em `test_chamadas_whatsapp.py`.

Manter as favoritas ao limpar ou apagar a conversa, com escolha na hora (relato de 25/11, Jorge: favoritou uma mensagem e ela saiu junto ao limpar pelo menu de contexto): opção nova "Manter as mensagens favoritas ao limpar a conversa" (Privacidade, ligada por padrão). Com mensagem favorita na conversa (ou em alguma das marcadas) e a opção ligada, `Janela._escolher_sobre_favoritas` sempre para para perguntar — mesmo com "Perguntar antes de limpar/apagar" desligada — com três botões: "Manter as favoritas", "Apagar tudo" e "Cancelar" (`Banco.conversas_com_favoritas` decide se há o que perguntar). "Limpar a conversa (aqui e no celular)" usa a escolha como filtro (`_executar_limpeza`/`_executar_limpeza_varias`). "Apagar a conversa" (e "Sair do grupo e apagar") não fica mais travado nem apaga tudo sem avisar: escolhendo "Manter as favoritas" ele faz uma limpeza em vez de apagar a conversa inteira (ela continua na lista, só com as favoritas); escolhendo "Apagar tudo" segue apagando como antes. Sem favoritas na jogada, ou com a opção desligada, nada é perguntado. Testes em `test_janela.py`.

Telefone do Brasil com e sem o 9 quando o WhatsApp responde com endereço LID (24/11, link de resposta da página de relatos: o número digitado tinha 13 dígitos, a conta registrada tinha 12, e o envio foi recusado): em `confirmar_telefone`, a resposta com LID passava a valer o telefone consultado, e a forma digitada vencia sempre. Agora a resposta com LID pergunta ao mapa LID -> telefone do WhatsApp (`_pn_do_lid`) qual telefone está registrado e usa esse; sem mapa, vale o digitado como antes. O log diz quantos dígitos tinha a consulta e o telefone registrado. Testes em `test_provedor_whatsapp.py`. Uma conversa de 13 dígitos que já foi criada antes da correção continua existindo e precisa ser apagada.

Opção para não cortar os sons dos avisos (ideia do usuário, 26/11): `config.sons_sem_cortar` (padrão `False`, na parte "sons" do backup) aparece em Configurações, Sons e chega a `fala.definir_sem_cortar` na inicialização e ao aplicar a opção. `_SaidaDosAvisos` passa a guardar `_misturas` quando a opção está ligada: o callback soma as amostras de todos os avisos ativos (com `np.clip`) em vez de trocar `_dados`, e `limpar_misturas` evita som preso ao trocar de modo ou de dispositivo. Desligada, o comportamento continua o de antes (som novo substitui o anterior). Guia e novidades atualizados.

Registro das ações dos botões de mensagens de empresa: `whatsapp.acoes_interativas` devolve, para cada botão de fluxo (`nativeFlowMessage`) e para a resposta a ele (`nativeFlowResponseMessage`), o nome da ação (`galaxy_message`, `cta_url`...; texto livre vira só o tamanho) e as chaves dos parâmetros, nunca os valores; `converter` e a conversão do histórico gravam "ações da mensagem interativa" no log. Motivo: relato de 24/11 (versão 23.1) em que o botão que abre uma página dentro do WhatsApp (suspeita: `galaxy_message`, formulário do WhatsApp Flows) não aparece no Aurora Social, e o log atual só mostra o tamanho do nome (14). Com os nomes, um teste com um atendimento real mostra qual ação é e se dá para mostrar o botão. Testes em `test_provedor_whatsapp.py`.

Figurinhas com áudio (relato de 25/11, Carolina Croci na Família CrociRebello Santos: "tipo do WhatsApp: audioStickerMessage", mensagem sem suporte): o novo campo `audioStickerMessage` é um envelope (`FutureProofMessage`) com uma mensagem que tem `stickerMessage`, e esse `stickerMessage` agora pode trazer um `AudioMessage` embutido; `whatsapp.EMBRULHOS` abre o envelope e `conteudo_de` reconhece a figurinha normalmente, com a duração do áudio embutido (`x.audioMessage.seconds`) e o tamanho do arquivo da própria figurinha; `modelos.conteudo` fala a duração (como já faz com vídeo e voz). A figurinha (imagem) abre e baixa como qualquer outra: por `EMBRULHOS` abrir o envelope antes de `ficha_de` olhar a mensagem, a ficha (bytes para baixar depois) já sai certa, sem precisar de nada extra. **O áudio embutido ainda não toca**: ele tem a própria mediaKey, separada da da figurinha, e o Aurora Social ainda não o baixa nem oferece para ouvir; falta ver num exemplo real (o relato tinha a mensagem, mas chegou antes desta correção).

25/11, mesmo dia: pelo que vimos até agora (sem confirmar com o exemplo real, que chegou antes desta parte existir), é bem possível que o fallback dentro do `audioStickerMessage` não traga `audioMessage` nenhum — ou seja, o áudio pode estar em outro lugar que a nossa `.proto` nem conhece. Como o `UnknownFields()` do protobuf não funciona com o backend instalado aqui (`upb` dá `NotImplementedError`), criamos `whatsapp.campos_brutos(msg)`: lê o formato bruto (wire format) à mão, achando qualquer campo que a nossa `.proto` não conheça, sem precisar de esquema. `desembrulhar` agora loga esses campos (número, tipo wire, tamanho — nunca o conteúdo) sempre que abre um `audioStickerMessage`, para quando chegar outro exemplo real dar para ver se a Meta manda o áudio num campo que ainda não temos nome. Testes em `test_provedor_whatsapp.py` e `test_nucleo.py`.

25/11, mesmo dia: a reprodução do áudio da figurinha clássica (`stickerMessage.audioMessage`), que ainda faltava. Menu de contexto da mensagem ganha "Tocar o áudio da figurinha" quando há som; `ProvedorWhatsApp.baixar_audio_da_figurinha` baixa só esse áudio (separado da imagem, que segue baixando como sempre) para um arquivo próprio (`armazem.caminho_base_audio`) e `Janela._tocar_audio_da_figurinha` toca com o mesmo reprodutor dos áudios comuns. Só no WhatsApp (o Telegram não tem esse recurso). O áudio do `audioStickerMessage` (acima) continua sem suporte. Testes em `test_provedor_whatsapp.py`. **Sem teste ao vivo**: depende de alguém enviar uma figurinha com som de verdade.

## 2026.11.23.1

Chamada recebida que não acaba (log do Igor, 23/11: uma oferta do WhatsApp Web, `platform=web`, ficou 6823 s tocando sem `terminate`; `_ao_receber` recusa toda chamada nova com `ocupado = bool(self.ligacoes)` e dez ofertas foram recusadas como "outra aberta"). Três camadas: (1) `Janela._vigiar_toque` (a cada 5 s, a partir de `TOCANDO`) recusa a chamada recebida que passa de `nucleo.chamadas.SEGUNDOS_TOCANDO_SEM_INTERACAO` (90 s) sem tecla, Tab ou clique na janela (`DialogoChamada.ao_interagir`; `EVT_CHAR_HOOK`, `EVT_CHILD_FOCUS`, `EVT_LEFT_DOWN`) e, se o provedor não publicar `ENCERRADA` em `ESPERA_DO_FIM_FORCADO_MS` (4 s), encerra a `Chamada` localmente; (2) `ChamadasWhatsapp._descartar_toques_parados` e `ChamadasTelegram._descartar_toques_parados` rodam no início de `_ao_receber`: ligação entrante em `TOCANDO` com 90 s ou mais (`_Ligacao.criada_em`, `Chamada.criada_em`) é recusada na rede (se der) e tirada de `ligacoes`/`chamadas` como `PERDIDA`; (3) `deve_recusar_por_inatividade` é a regra pura, testável. A causa de o aviso de fim não chegar segue sem prova.

Opção `calar_avisos_em_chamada` (Mídias, Chamadas de voz e vídeo, desligada): `Janela._avisos_calados` passa a valer também com `Chamada.estado` em `CONECTANDO` ou `EM_CHAMADA`, no molde de `calar_avisos_ao_gravar`. Só os sons e falas do Aurora Social; o toque e os sons da chamada não passam por `_avisos_calados`.

IA, limite de tamanho por provedor: `catalogo.limite_bytes(genero, provedor)` e `LIMITE_AUDIO_POR_PROVEDOR` (openai, groq e mistral 24 MB; `meta` 20 MB, que vale para os bots do Telegram, cuja API só baixa até 20 MB, e para a Meta AI); o Gemini segue em 14 MB (base64 +33% num pedido de 20 MB). `servico.carregar_midia(..., provedor)`; `executar_meta` usa `"meta"`. Antes `executar_meta` também parava em 14 MB, por isso o bot do Telegram, mesmo em primeiro lugar, recusava áudio de 17 MB. A mensagem de erro cita o provedor.

Som de limite de lista: no pacote Padrão (valor `BIP`), `fala.acao_do_som` devolve o arquivo da casa `aurora_social/sons/limite_da_lista.ogg` (estéreo, o mesmo do Rebello SantosMail) para os eventos de `EVENTOS_COM_SOM_FIXO`; `desligado` e arquivos escolhidos seguem valendo; o arquivo fica na memória depois da primeira vez (`_tocar_arquivo`), fora do pré-carregamento para não criar thread em `definir_sons`.

Conversa aberta por telefone (WhatsApp): `confirmar_telefone` usava `r.JID.User` da resposta de `is_on_whatsapp` e acrescentava `@s.whatsapp.net` sem olhar `r.JID.Server`; uma resposta com LID (15 dígitos) virava a conversa "+<LID>". Agora, com servidor diferente de `s.whatsapp.net`, vale o telefone consultado, e o log registra "a consulta do telefone voltou com endereço interno". Hipótese pelo formato do título; não reproduzido.

Links `tg://resolve?phone=`: `links_externos._telegram_tg` devolve `acao "telefone"` com `servico "telegram"` (`_telefone(numero, q, servico)`); `_abrir_link_de_telefone` fala o aviso do serviço certo. `Provedor.resolver_destinatario` do Telegram só acha quem está nos contatos (`get_entity`).

Desinstalador do Windows com a versão errada: `instalacao._registrar` grava `DisplayVersion` só na instalação, e `atualizador.aplicar` troca os arquivos sem mexer no registro (a 23.0 aparecia como 2026.11.18.0). `instalacao.renovar_registro` (instalado, chave existente) põe `DisplayVersion`, `InstallLocation`, `DisplayIcon` e `UninstallString` em dia; roda em `__main__` depois de mostrar a janela. O registro só muda na primeira abertura depois da atualização.

Relatos (`relatos/worker.js`, já publicado): a página de cada relato ganhou o link do contato (`linkDoContato`: `whatsapp://send?phone=`, `tg://resolve?domain=` ou `phone=`, `mailto:`), só a partir de formatos estritos. Não depende da versão do programa.

## 2026.11.23.0

Aviso de pedidos de entrada em janela (`avisar_pedidos_de_entrada`): `Janela._pedidos_conferidos` deixou de falar e abre `grupo_extras.DialogoAvisoPedidos` (no molde de `atualizacao.DialogoAtualizacao`: texto somente leitura com o foco, Tab para Sim e Não, Esc = Não; foco nunca em botão de aprovar ou recusar). Sim abre `DialogoPedidos` de cada grupo com pedido; Não deixa para Detalhes do grupo. O texto vem de `texto_do_aviso_de_pedidos` (pura, testada). Traz a janela para a frente se estiver minimizada ou escondida e não abre um segundo aviso por cima. O atraso de até 15 min (consulta periódica) foi aceito; a whatsmeow não tem evento de pedido novo.

Pareamento do WhatsApp (relato de 23/11, Windows ARM no Parallels, com leitor de tela): o whatsmeow manda QR Code por 60 s + 5 x 20 s e fecha o websocket sem avisar; quem pedia o código depois disso recebia 15 vezes `PairPhoneError('websocket not connected')` e a janela só mostrava o nome da classe. `_gerar_codigo` agora desiste na 2a tentativa com `sem_conexao` e publica `PareamentoFalhou("sem_conexao")`; `_ev_pareamento_falhou` refaz o pareamento (`reiniciar_pareamento`, até 2 vezes, sem contar como recusa) e `_ev_qr` pede o código de novo, sozinho, no primeiro QR novo (`DialogoPareamento.retomar_codigo`). O erro final traz o texto da biblioteca (`motivo_do_codigo`). Os `00` do número já eram tratados por `normalizar_telefone`.

QR Code que vence: `_ao_qr` arma um prazo (`_armar_prazo_do_qr`: 60 s o primeiro, 20 s os seguintes, mais 8 s de margem; cancelado ao conectar e em `parar`); se o próximo não vem, `_qr_venceu` publica `PareamentoFalhou("qr_expirou")` e a janela refaz o pareamento até 5 vezes. Com código já gerado não mexe; na tela do número refaz em silêncio.

Convite de canal do Telegram (`tg://join?invite=...`): `ProvedorTelegram._previa` lia `r.title` de toda resposta de `CheckChatInviteRequest`, e `ChatInvitePeek` (canal que se espia sem entrar) só traz `chat`: dava "Não consegui consultar o convite (AttributeError)". A leitura ficou tolerante (título, membros, canal) e a falha passa a registrar o texto do erro (sem o código do convite). Testes em `test_provedor_telegram.py`.

Gravar o som do computador (`FonteSomInterno`): se `recorder().__enter__()` falha, tenta outras combinações de canais e de tamanho de bloco (taxa fixa em 48 kHz) e registra o erro de cada tentativa (`RuntimeError` sem texto no relato de 22/11). Sem teste ao vivo.

Página do projeto também no Worker `aurora_social` (`relatos/wrangler.toml`, `[assets]` apontando para `../site`; `/relato`, `/uso` e `/admin` seguem no `worker.js`). Já publicada; não depende da versão do programa.

## 2026.11.20.1

Pedidos de entrada em grupo (WhatsApp) apareciam vazios para o leitor de tela (relato de 20/11): `ng.rotulo_do_pedido` quebrava com `OSError: Invalid argument` em `time.localtime` quando o `TimeAt` vinha fora do intervalo (em milissegundos); o erro estava em `aurora_social.log` e a lista nunca era preenchida. Agora o horário em milissegundos vira segundos e uma data impossível é omitida (a linha sai com nome e telefone). A lista de `DialogoPedidos` passou de `LB_EXTENDED` para `ListBox` simples com `Marcas` (Ctrl+Espaço marca vários, Ctrl+A todos, Esc desfaz), como as outras listas do app.

Aviso de pedidos de entrada pendentes (`avisar_pedidos_de_entrada`, Mensagens, desligada; `pedidos_de_entrada_intervalo`: 5, 15, 30 ou 60 min, padrão 15): `Janela._conferir_pedidos_de_entrada` consulta, 30 s depois de abrir e depois no intervalo, os grupos do WhatsApp em que a conta é administradora (`grupos_que_administro` + `pedidos_de_entrada`, 0,5 s entre grupos, em outra thread). A primeira vez fala quantos esperam e em quais grupos; depois só os pedidos novos (`_pedidos_vistos`, só na memória). Só fala, sem som novo. Sem teste ao vivo.

Pastas do Telegram e listas do WhatsApp como terceira caixa (`nucleo/pastas.py`, `Provedor.pastas()`, `cx_pasta` em `janela.py`): aparece depois de Tipo de conversa só quando o filtro de contas aponta para uma conta (`pastas.conta_unica`: conta escolhida ou serviço com uma só conta) e ela tem pastas ou listas; some com os filtros personalizados. A escolha fica por conta em `filtro_pasta`. Alt+6 (`ir_pasta`, menu Ir para) leva à caixa e, sem ela, fala o motivo (`_motivo_sem_pasta`). Telegram: `GetDialogFiltersRequest` em `_atualizar_conversas` (`_atualizar_pastas`); cada pasta guarda as conversas que a mostram, calculadas por `pastas.membros` (incluídas, excluídas e categorias; as regras de não lidas/silenciadas valem na hora da atualização). WhatsApp: as listas são etiquetas do estado do aplicativo (`label_edit` [id], tipo 5 = lista da pessoa, e `label_jid` [id, jid]) que o evento 57 já entrega; `_ao_mutacao_de_lista`, `ativar_listas` (baixa só a coleção `regular`, uma vez por conta, em `<conta>-listas.json` com `versao: 2`; a `regular_low` deste celular dá `mismatching LTHash`), cada conversa vale pelo telefone e pelo `@lid` (`_com_o_outro_endereco`). Opção `listas_do_whatsapp` (Interface, ligada); desligada, nada é baixado e a caixa some. Botão Pastas.../Listas... nos detalhes da conversa (`interface/pastas.py`, `definir_pasta`): Telegram edita `include_peers`/`exclude_peers` e manda `UpdateDialogFilterRequest` (pasta por regra tira por exclusão; compartilhada não é editável); WhatsApp manda `label_jid` v3 na coleção `regular`, na forma (`@lid` ou número) que as listas já usam para a conversa. Confirmados ao vivo (20/11): caixa e botões nos dois serviços, e a mudança no WhatsApp reflete na hora no iPhone.

Comentários em posts de canal do Telegram: o post com grupo de discussão guarda `comentavel` e `comentarios` nos extras (de `msg.replies`) e a linha diz "(N comentários)". "Ver os comentários do post" (menu de contexto e menu Mensagem) chama `comentarios_de` (`GetDiscussionMessageRequest`) e abre a conversa `<canal>#c<post>`, escondida da lista como as de tópicos (`_topicos_de` ignora ids `#c...`), cuja entidade é o grupo de discussão e `_topo_dos_comentarios[cid]` é o id do post lá: carregar, mais antigas e envio usam esse topo (`_resposta_em` virou método). Esc volta ao canal (`_comentarios_volta`); marcar como lida não faz nada. Sem atualização ao vivo (só ao reabrir). **Sem teste ao vivo.**

Nome do contato ao vivo (WhatsApp): `_ao_mutacao_de_contato` trata a mutação `contact` do evento 57: salvar, renomear ou apagar o contato no celular muda `Conversa.nome` das conversas privadas (telefone e `@lid`), salva e publica, sem esperar a leitura da agenda; o nome dado no Aurora Social (tabela `contatos`) continua valendo mais e o download completo (`FromFullSync`) é ignorado. Recado em branco pelo telefone: `_recado_pelo_lid` pergunta de novo pelo `@lid` e registra "recado do contato pelo LID" (nos logs, 6 de 11 consultas vinham em branco, quase sempre só um espaço). Recado ao vivo (`UserAbout`) só com a neonize 0.12. **Sem teste ao vivo.**

Abertura sem a espera da autenticação: `_INICIO` (etapas do registro) e `uso.INICIO` (`abertura_s` das informações de uso) partiam do início do processo e `verificar_ao_abrir` rodava antes da janela, então o Windows Hello ou o PIN (2 a 3 s nos registros de 20/11, de 3,5 a 4,9 s no total) contava como demora. `_descontar_a_espera` soma o tempo da prova aos dois e grava "a proteção ao entrar levou X s". Os `abertura_s` das versões até a 20.0 incluem a espera.

## 2026.11.20.0

JAWS, descer entre as mensagens: `_atualizar_botoes` rodava a cada seta, com `painel.Layout()` (a chave incluía o id da mensagem), mesmo sem botões; só a lista de mensagens tem isso, a de conversas não. Agora os dados dos botões seguem a mensagem, mas os botões na tela e o Layout só mudam quando o conjunto visível muda (chave sem o id). Confirmado pelo responsável no JAWS: o defeito ("fala de novo o nome da janela e a posição do item, não selecionado" ao descer entre mensagens) sumiu. Depois, da mensagem de voz (com botões) para a seguinte (sem) ainda repetia: as 4 linhas de botões viraram uma só (`linha_botoes`) com um espaçador de altura de um botão, e a lista não muda de tamanho (medido com o wx real).

Administrar grupo do WhatsApp: aprovação de entrada por convite e quem envia o histórico. DLL nova (`grupo_ajustes.go`, em `neonize-build\fontes\chamadas-0.10` e na lista do `build-0.10.ps1`; instalar com `Backup\instalar-dll-com-ajustes-do-grupo.cmd`): `GroupSettings(uuid, jid)` devolve em JSON todos os nós do grupo (menos participantes) e `GroupSetNode(uuid, jid, tag, valor)` manda um nó `<tag>valor</tag>` (IQ set w:g2); o `GroupInfo` do neonize não traz esses campos. A aprovação usa `set_group_join_approval_mode` (já na DLL) e a leitura vem do nó `membership_approval_mode` (`ler_ajustes`). O histórico usa o nó `member_share_group_history_mode` com `admin_share` e `all_member_share`, por analogia com o `member_add_mode`, e o whatsmeow só tem um TODO sobre ele: o nome e os valores NÃO estão confirmados; a leitura acha qualquer nó com "history" no nome e grava no registro ("ajustes do grupo: nós ...") os nós que o grupo realmente traz. Quem pode adicionar membros: `set_group_member_add_mode` do neonize (`admin_add`/`all_member_add`), lido do nó `member_add_mode` que a `GroupSettings` devolve. A janela Administrar grupo ganhou a caixa de aprovação, a lista de quem adiciona e a lista do histórico (só para administradores e só se a DLL lê; "Não informado pelo WhatsApp" se o grupo não traz o nó). Testes em `test_grupo_extras.py` e `test_grupo_extras_janela.py`. **Sem teste ao vivo.**

Links de convite do WhatsApp vindos do navegador (`links_externos`): a página chat.whatsapp.com/CODIGO abre `whatsapp://chat?code=CODIGO`, que `interpretar` não conhecia (só `whatsapp://send`), e o programa dizia que não sabia entrar por esse link. Agora entende `whatsapp://chat?code=`, `whatsapp://channel/CODIGO` (canal) e `api.whatsapp.com/accept?code=`, sempre validando o código; o resto segue para o navegador. Testes em `test_links_externos.py`. **Sem teste ao vivo.**

Opções de lugar novo em Configurações: "Avisar chamadas recebidas" foi de Interface para Mídias, grupo "Chamadas de voz e vídeo" (ao lado de "Abrir a janela da chamada quando alguém me ligar", nova, `chamada_janela_ao_tocar`); "Como me chamar nas mensagens" foi para Mensagens; "Compartilhar informações de uso com o desenvolvedor" foi para Avançado. Os valores já escolhidos não mudam (a chave é a mesma).

JAWS, segunda correção (texto adiado): depois de ouvir uma voz, descer pela lista ainda repetia a janela e a posição porque o texto adiado do item (`_aplicar_texto_adiado`) era trocado com a lista em foco (`SetString` remove e reinsere o item). Agora só é aplicado com a lista fora de foco (`_ao_sair_da_lista`, `EVT_KILL_FOCUS`).

Grupo de suporte: `GRUPO_DE_SUPORTE` aponta para o convite novo. Ferramenta offline `ferramentas/analisar_logs.py`: estatísticas (chamadas por plataforma e versão, quedas por causa, lentidão) a partir dos logs dos relatos em `C:\logs\relatos`, sem guardar nada por relato.

Voz longa sem travar a janela (relato de 20/11: uma gravação rápida de 460 s esperou 2 a 3 s; o log mostrava `lento: <lambda> demorou 4.58 s` com o envio em 0,72 s): `Gravador.parar()` converte o WAV em Ogg/Opus na thread da janela, cerca de 10 ms por segundo gravado. Acima de `LONGA_PARA_CODIFICAR_NA_HORA` (20 s), `parar_em_segundo_plano` faz a conversão numa thread e volta pela `wx.CallAfter`: na gravação do atalho fala "Preparando a gravação de M:SS..." e envia sozinha ao terminar (para a conversa onde foi parada, `_gravacao_rapida_pronta`); na janela de gravação nasce a fase `preparando` (só o Descartar, sem ser o botão padrão; descartar enquanto converte apaga o arquivo que sair). Abaixo de 20 s nada muda. Testado com o wx de verdade (Parar voltou em 0,04 s com uma conversão de 1,5 s). Testes em `test_janela.py` e `test_gravador.py`.

Movimentação dos membros do grupo: `DialogoLista` ganhou `botoes` (extras antes do Fechar); a lista de membros dos detalhes (`ControleDetalhes.membros`) traz o botão "Movimentação dos últimos 60 dias" (`movimentacao`, `DIAS_DA_MOVIMENTACAO`), que lista os `AVISO_MEMBROS` da conversa (`Banco.avisos_de_membros`, também em `Bancos`) do mais novo para o mais antigo, com data e hora; vazio, avisa. No WhatsApp há o que chegou ao vivo e, agora, o que o celular manda no histórico: `converter_historico` descartava as mensagens de sistema do grupo; `_aviso_do_historico` lê o `messageStubType` (27 adicionou, 28 removeu, 31 convite, 32 saiu, 140 pedido aprovado; `messageStubParameters` como endereço ou JSON com `pn`/`lid`) em `guardar_historico` e em `_guardar_sob_demanda` (sem contar entre as mensagens novas), com o mesmo id dos avisos ao vivo (`aviso-<hora>-<e|s>-<pessoas>`), então não duplica. O log do pacote ganhou "avisos de sistema nos grupos do pacote" (tipo=vezes, só números) para ver o que o celular manda. Testes em `test_banco.py`, `test_grupo_extras_janela.py` e `test_provedor_whatsapp.py`. Busca dedicada (`buscar_movimentacao`, `RODADAS_MOVIMENTACAO`): a busca comum ("mensagens que faltam") para ao cobrir o que já existe e não traz avisos mais velhos, e no teste ao vivo a lista de 60 dias continuou sem eventos anteriores. Agora a lista de movimentação tem os botões "Buscar no celular" (varredura do histórico do grupo, da mensagem mais nova para trás, até 60 dias, 80 rodadas; os avisos servem de âncora quando há trechos só deles; o fim vem como `ev.Aviso`) e "Atualizar a lista"; a lista abre mesmo vazia. Teste ao vivo (20/11): o celular manda os avisos (tipos 27, 31, 32; o 39 é o aviso de criptografia do início da conversa e o 1 é mensagem apagada) e a busca trouxe a última semana, mas parou em "fim do histórico" (18 rodadas, 824 mensagens) com o último pacote só com o tipo 39, em 13/11, enquanto o banco tinha mensagens do grupo desde 26/10. Por isso, ao parar antes do prazo, `_saltar_na_movimentacao` recomeça de uma mensagem guardada mais antiga que o ponto alcançado (`Banco.mensagem_anterior_a`, até `SALTOS_DA_MOVIMENTACAO` = 4 vezes), para ver se o fim era real. Segundo teste (20/11): os 4 saltos voltaram com 0 mensagens e a busca terminou em "fim do histórico" (22 rodadas, 839 mensagens), sempre em 13/11, com o aviso de criptografia (tipo 39) como última coisa que o celular devolve. Ou seja, para esse grupo o celular não entrega nada antes disso pelo pedido de histórico; outro grupo, mais novo, voltou até 31/10. Hipótese a confirmar: o histórico desse grupo no celular começa em 13/11 (conversa limpa no celular?).

Encaminhamento em lote com fila (`nucleo/ritmo_de_envio.py`; `_encaminhar`, `_executar_encaminhamento`, `_passo_do_encaminhamento` em `janela.py`): um usuário foi restringido pela Meta depois de encaminhar cerca de 400 mensagens, e o código enviava tudo em rajada. Nada é recusado: cada envio vira uma tarefa numa fila (`_fila_enc`, só na memória) e sai um por vez com `wx.CallLater`, a janela livre. No WhatsApp os 20 primeiros envios (mensagens x conversas) saem com pausa de 2 a 5 s; depois, pausa de 10 a 20 s (cerca de 4 por minuto; 400 envios levam cerca de 1,6 h). Acima de 20 envios pergunta antes, com o total, quantos ficam na fila e o tempo estimado. Telegram: pausa de 0,5 a 1,5 s, sem fila longa. Outro encaminhamento durante um em curso entra no fim da mesma fila. Fechar o programa com fila pergunta (`_ao_fechar`) e descarta o que faltar; a fila não é gravada em disco. Os valores são nossos (a Meta não publica limites), fixos no módulo, sem opção em Configurações. Testes em `test_ritmo_de_envio.py` e `test_janela.py`. **Sem teste ao vivo.**

Guia de uso com caixa "Pesquisar no guia" (`interface/guia.py`; `paginas.pesquisar` e `primeiro_trecho`): filtra a lista de assuntos pelos que têm todas as palavras (título ou texto, sem diferenciar maiúsculas nem acentos), o rótulo da lista diz "Assuntos (N de M)" ou "nenhum encontrado", e o cursor do texto vai à primeira ocorrência da palavra mais longa. Seta para baixo ou Enter na caixa levam à lista; Alt+P chega à caixa; o foco inicial continua na lista. **Sem teste ao vivo com leitor de tela.**

Janela da chamada recebida: nova caixa `chamada_janela_ao_tocar` (Mídias, Chamadas de voz e vídeo, ligada). A janela da chamada abria no toque com o foco no Atender; quem digitava podia atender com a barra de espaço ou o Enter sem querer. Desmarcada, `_toque_sem_janela` impede `_atualizar_dialogo_chamada` de abrir o diálogo enquanto a chamada recebida toca (e se acaba sem ser atendida); o programa toca e fala "X está ligando para você. Para atender, <atalho>. Para recusar, <atalho>." (sem o "Enter atende"), e a janela abre quando a chamada passa a conectar. Só vale se houver atalho global de atender (`atender_global`, vem sem tecla); sem ele a janela abre mesmo assim, senão não haveria como atender. Chamadas feitas por nós sempre abrem. Testes em `test_janela.py`. **Sem teste ao vivo.**

Copiar mídia (Ctrl+Shift+C): o arquivo colado não leva mais o código da mensagem antes do `_`. `armazem.copia_para_colar` põe na área de transferência um elo (ou cópia) com o nome dado por quem enviou, em `temp\copias` (apagada ao abrir, ao fechar e a cada nova cópia); sem nome (foto, voz...), `tipo data hora`, ex. `mensagem de voz 2026-11-19 14-30-05.ogg`. O arquivo guardado não muda de nome.
Provedor de IA personalizado (compatível com a API de chat da OpenAI: DeepSeek, Together, Fireworks, Ollama, LM Studio...): `catalogo.PROVEDORES["personalizado"]` (texto e imagem; vídeo por quadros; sem voz nem PDF), endereço em `ia_url_personalizada` (`provedores.definir_url_personalizada` põe-no em `_CHAT`; `endereco_valido`: só https, ou http só para este computador, sem usuário/senha/parâmetros, aceita o endereço inteiro colado e tira `/chat/completions`), modelo em `ia_modelos` (obrigatório: sem modelo ou sem endereço o erro diz o que falta e o Aurora Social passa ao próximo provedor), chave no cofre (vazia = `sem-chave`, para servidor que não pede). Janela do provedor com campo Endereço; Obter modelos e Testar usam o endereço digitado. O endereço vai no backup (`EXTRAS`); a chave não. Testes em `test_ia_personalizado.py`, inclusive um servidor local de verdade.
Informações de uso, opcionais (`nucleo/uso.py`, caixa `compartilhar_uso`, desligada): perguntadas logo ao abrir (300 ms; só com contas cadastradas, para não atrapalhar o primeiro uso) por `dialogos.perguntar_uso`: Compartilhar, Ver o que seria enviado, Não compartilhar. "Não compartilhar" encerra o assunto (`uso_resposta`); Esc ou fechar é "decidir depois" e a pergunta volta numa versão nova, no mínimo 7 dias depois (`uso.devo_perguntar`); quem marcou a caixa nunca é perguntado. O envio (sem tela) segue 20 s depois de abrir. Com a caixa marcada, no máximo um resumo por dia (`uso_ultimo_envio`, 20 h), em segundo plano, falha só no log: versão, sistema, leitor de tela, contas por serviço, faixa de conversas, recursos experimentais ligados, tempo de abertura e do F5, tratadores acima de 0,2 s e erros por tratador (só o nome da função, medidos em `seguro`), e dados técnicos: quedas de conexão por serviço (`janela`) e causa no WhatsApp (`_ao_desconectar`), contagem de avisos e erros do registro por módulo e nível (`uso.ContadorDeRegistro`, só o nome do logger, nunca o texto), resultado, tempo e faixa de tamanho da conferência do banco ao abrir, tipo do disco dos dados, se a vez anterior terminou sem fechar (marca de sessão) e versões do Python, wxPython, neonize e Telethon. Nunca mensagens, nomes, telefones, ids, textos de erro nem logs. As medidas ficam só na memória; com a caixa marcada, `uso.iniciar_gravacao` as guarda a cada 2 min e ao fechar em `uso-pendente.json` (pasta de dados) e a abertura seguinte as soma (`carregar_pendente`) antes de enviar; o arquivo some depois do envio. Sem isso, só as medidas dos primeiros 20 s chegariam. Chamadas: `nucleo/uso_chamadas.py` lê as linhas que a DLL escreve no registro (módulo `whatsmeow.Client.Chamadas`: oferta com `platform`/`version`, `device_class`, codec, relays e tentativa, tempos, quadros, motivo) e junta por id da chamada (só na memória); no fim (`_mudar` ENCERRADA em `chamadas_whatsapp`) o provedor chama `concluir` com voz/vídeo, grupo, link, motivo e pessoas, e sai um registro só de categorias e faixas (nunca nome, número, id, nome de relay, país nem hora). Amostra de até 10 por resumo, com as falhas (`sem_som`, `falha`) na frente; guardada também em `uso-pendente.json`. Telegram ainda não. Worker: `chamadas` por lista de campos e seção Chamadas no `/admin/uso` (plataforma × resultado, versão, classe, codec, grupo, relay, tempo até o som). Identificador sorteado (`uso_id`). Menu Ajuda, Ver o que o compartilhamento de uso envia (`uso_dados`) mostra o texto e o JSON exatos. Worker (`relatos/worker.js`): `POST /uso` só do programa (User-Agent `Aurora Social/`, sem Origin), reconstrói cada campo por lista (descarta o resto), um resumo por aparelho por dia no KV (`u:<dia>:<id>`, 180 dias), 30 por dia por rede; `/admin/uso?t=` resume (versões, sistemas, leitores, tempos, tratadores lentos, experimentais, quedas e causas, registro por módulo, banco, disco, versões das bibliotecas; limite do corpo subiu para 16000 bytes). Worker publicado em 19/11 (`relatos/publicar-worker.cmd`); sem teste ao vivo do envio pelo programa. Testes em `testes/test_uso.py`.

Fala do JAWS e da velocidade do áudio: `Fala` (`acessibilidade/fala.py`) fala também pelo JAWS (objeto COM `FreedomSci.JawsApi` pelo `comtypes`, um por thread, só se a janela `JFWUI2` existir), escolhendo o leitor a cada fala (NVDA primeiro). Ao mudar a velocidade do áudio pelo atalho de menu (`vel_mais`/`vel_menos`), o foco passa por uma janela de menu e o script do JAWS dele descartava a fala; `_aplicar_velocidade` agora fala 150 ms depois (`wx.CallLater`). Testes em `testes/test_fala_leitores.py`. Testado no JAWS 2027: ficou bom.

Busca sozinha ao reconectar (WhatsApp) avisa o fim: ao começar, texto na barra de status ("Buscando mensagens que faltam em N conversas"); ao terminar todas, "Busca automática concluída em N conversas: encontrei X ... / não faltava nenhuma mensagem", falado se `falar_fim_da_busca_sozinha` (nova, Mensagens, ligada). `_auto_resumo`, `_fim_das_automaticas`, `_conferir_fim_das_automaticas` em `whatsapp.py`; vale também quando o celular não responde. **Sem teste ao vivo.**

Avisos de entrada e saída de membros também no WhatsApp: `_guardar_aviso_de_membros` (a partir de `GroupInfoEvent`: `Join`, `Leave`, `Sender`, `JoinReason`) guarda `AVISO_MEMBROS` com id fixo `aviso-<hora>-<e|s>-<pessoas>` (reenvio não duplica), sem som, sem contar como não lida; a caixa `mostrar_avisos_de_membros` vale para os dois serviços. Convite = `JoinReason` com "invite" ou "link" (valor real não confirmado). **Sem teste ao vivo.**

## 2026.11.18.0

Chamadas por link do WhatsApp (`call.whatsapp.com/voice|video/CODIGO`), EXPERIMENTAL, caixa `chamada_por_link_whatsapp` (desligada): entrar por link (`links_externos` reconhece a ação `chamada`; item Entrar em chamada por link no menu Chamadas), criar link de voz ou de vídeo, sala de espera e aprovação, grade de vídeo (`video.Mosaico`), câmera e tela, ver o vídeo de uma pessoa, reações, mão levantada e histórico. DLL com 9 exportações novas (`docs/neonize/chamadas-calls*.go`), instalada no venv; `Ponte` testa cada função com `hasattr`. **Sem teste ao vivo.**

Enquetes novas do WhatsApp. Leitura (sempre): `pollCreationMessageV4` (envelope), V5 e V6, quiz e resposta certa, anônima, prazo, `pollAddOptionMessage` (opção nova) e `pollResultSnapshotMessage` (resultado final); `modelos.enquete_de`, `descricao_da_enquete`, `mostrar_resposta_certa` (só depois de votar ou de a enquete acabar). Criação, EXPERIMENTAL, caixa `enquetes_avancadas_whatsapp` (desligada): `criar_enquete(..., avancada=)` e `tornar_enquete_avancada` preenchem `pollType`, `correctAnswer`, `hideParticipantName`, `allowAddOption` e `endTime` (em segundos, palpite) e movem a enquete para `pollCreationMessageV6`; a janela Nova enquete ganha Quiz, Resposta certa, Ocultar quem votou, Permitir acrescentar opções e Encerrar a enquete. Opções com imagem não foram feitas (formato não documentado). Não sabemos se o WhatsApp honra os campos nem se dá para votar em V6. **Sem teste ao vivo.**

Nova mensagem e Nova chamada: a lista (`DialogoEscolherPessoa`) cortava em 200 itens sem avisar; agora mostra 200 por vez e o último item, "Mostrar mais", traz os 200 seguintes (Enter ou duplo clique; o OK padrão é interceptado). **Sem teste ao vivo.**

## 2026.11.17.0

Silêncio, fixação e arquivamento que sumiam quando a conversa era apagada no celular (relato de 17/11, versão 2026.11.16.0, com logs: "limpar" e "apagar" no celular dele chegam como `DeleteChat`, em rajadas). `_ao_apagar_conversa` tira a conversa do provedor e do banco; a próxima mensagem a recriava sem silêncio nem fixação, e a conferência de 60 s (`_conferir_arquivadas`) não devolvia porque `_ajustes_vistos` e `_arquivada_vista` guardavam o valor antigo (celular "igual ao visto"). Agora o aviso de apagar esquece esses valores e `_conversa()` lê os ajustes do celular na hora em que recria a conversa (`_ler_ajustes`, o mesmo código da conferência). Teste: `test_conversa_apagada_e_recriada_volta_com_o_silencio_do_celular`. Não confirmado: se o armazém do whatsmeow mantém o silêncio depois do apagar (os logs não mostram o valor). **Sem teste ao vivo.**

Segunda chamada (chamada em espera) do WhatsApp e do Telegram, EXPERIMENTAL: caixa `chamada_em_espera` (desligada) em Recursos experimentais. Com uma chamada em curso e outra chegando, abre a janela "Segunda chamada" com Encerrar e aceitar, Recusar e Fechar (foco em Recusar); os atalhos globais de atender e recusar mudam de sentido durante a espera; só uma em espera; sem grupo. No WhatsApp, "Encerrar e aceitar" encerra a atual e atende a nova (não há colocar em espera); no Telegram a recusa é "ocupado" pela API. Antes a segunda chamada era recusada em silêncio. **Sem teste ao vivo; o Telegram é o mais incerto (comportamento do py-tgcalls com segunda chamada recebida).**

Filtros personalizados: `nao_contas` e `nao_tipos` em `nucleo/filtros_personalizados.py`; o formulário ganha Contém e Não contém (contas e tipos) e a janela de filtros ganha Editar filtro (`interface/filtros.py`). Aprovado ao vivo.

Opção `falar_aviso_estado_celular` (Interface, Conteúdo falado, WhatsApp, ligada): desmarcada, o aviso de abrir o WhatsApp no celular quando ele não manda o estado deixa de ser falado e fica só na barra de status e no log. Sem teste ao vivo.

Banco de conversas danificado e dados em disco externo (relato de 17/11, versão 2026.11.16.0, cópia portátil em `E:\Aurora Social`: depois de ouvir áudios o Enter não voltava à conversa; toda leitura da tabela `midias` falhava com `database disk image is malformed`, 3 min depois de restaurar um backup; a causa da corrupção não foi provada). `GerenteMidias.caminho` trata o `sqlite3.DatabaseError` de dano e devolve `None`, então a conversa abre sem saber das mídias baixadas; outros erros do banco continuam subindo. Novo módulo `nucleo/saude_dados.py`: `conferir_banco` roda `PRAGMA quick_check(5)` numa conexão própria (no modo WAL não trava o uso) ao abrir, em segundo plano (`Janela._conferir_dados_ao_abrir`; `Bancos.arquivos()` dá o banco único ou um por conta) e avisa se achar dano (`_alertar_banco`, uma vez por banco; travado ou ausente é "inconclusivo" e só vai ao log); `registrar_erro_do_banco` faz o mesmo aviso quando o dano aparece durante o uso. `tipo_do_disco` diz se a pasta de dados está em disco removível (`GetDriveTypeW`), de rede ou ligado por USB (`IOCTL_STORAGE_QUERY_PROPERTY`, `BusType` 7, sem administrador) e a janela mostra os cuidados (`_alertar_disco`); opção `avisar_disco_externo` (Sistema, ligada). Guia: parágrafo na seção da cópia portátil. Testes em `testes/test_saude_dados.py`. **O ramo USB não foi visto em disco real (só há disco interno na máquina de desenvolvimento); sem teste ao vivo.**

## 2026.11.16.0

Correção do banco único (padrão, "contas em pastas" desmarcada), relato de 16/11 (Mencionar pessoas no Status não abria a lista): `Bancos._conhecidas()` (PR #79, 2026.11.15.0) ordenava os ids das contas junto com `None`, a chave do banco único, e `sorted` dava `TypeError`. Quebravam `Bancos.contatos()` sem conta (agenda de contatos, janela de publicar Status, enviar contatos, escolha de menções) e `buscar_mensagens()` (busca global); `mensagens_para_limpar()` repetia as linhas. Agora `_conhecidas()` devolve `[None]` sem separação (o banco é um só e já traz todas as contas) e `buscar_mensagens()` tem caminho próprio para o banco único. Testes novos em `testes/test_bancos.py` com contas configuradas e o banco único aberto (o teste que havia não tinha contas, por isso a regressão passou).

Chamadas em grupo do WhatsApp, EXPERIMENTAL, três caixas desligadas em Recursos experimentais (`chamada_grupo_whatsapp`, `chamada_em_andamento_whatsapp`, `chamada_adicionar_whatsapp`): ligar para um grupo (até 32; só voz), receber chamada em grupo com o nome do grupo e a lista de quem está nela, entrar numa chamada que já começou (guarda o convite que chega, confere no lobby se ainda dura) e convidar mais gente (grupo: membros que ainda não entraram, quem foi chamado e não entrou é chamado de novo; chamada individual: contatos salvos, que a torna multiparte como no WhatsApp). Portado do WinZapp, que já tinha tudo isso: o meowcaller ganhou os patches 0004 (entrar em chamada em grupo em andamento), 0011 (log do roster) e 0012 (mantém o PID do dispositivo quando um roster posterior o omite) — guardados em `docs/neonize/mc-whatsmeow-00*-do-winzapp.patch` —, e a DLL ganhou `calls_grupo.go` (`CallLobby`, `CallJoinOngoing`, `CallRoster`, `CallAddParticipant` e o evento `offer`, em `docs/neonize/chamadas-calls_grupo.go`). `Ponte` (chamadas_whatsapp.py) testa cada função com `hasattr`, então uma DLL sem elas só desliga o recurso. A chamada em grupo reaproveita todo o motor da chamada 1 a 1 (`ChamadasWhatsApp`, chave = id do grupo), com `Chamada.grupo`, `participantes`, `suporta_adicionar` e os eventos `ChamadaEmAndamento` e `ResultadoDeConvites`; o evento `incoming` da DLL traz `group`, mas o id do grupo vem do evento `offer`, que pode chegar um instante depois (espera até 2 s; sem ele toca como antes, pelo peer). Sem teste ao vivo: ligar para um grupo, atender, entrar em andamento, ver a lista, convidar (e se uma chamada individual vira multiparte), e o som na chamada em grupo (o mixer do meowcaller). A DLL nova está instalada no venv; a anterior em `Backup\neonize-0.10.0-chamadas-antes-do-grupo` (restaurar: `Backup\restaurar-dll-antes-do-grupo.cmd`).

Chat de voz de grupo e live de canal do Telegram, EXPERIMENTAL: caixa `chat_de_voz_telegram` (desligada) na categoria nova "Recursos experimentais" de Configurações (`config.CATEGORIA_EXPERIMENTAL`, logo antes de Sistema); marcar qualquer caixa dela abre uma janela só com OK (`aviso_experimental`, `interface/configuracoes.avisar_experimental`). `provedores/chat_de_voz_telegram.py` usa o mesmo `PyTgCalls` e o mesmo cliente Telethon de `chamadas_telegram.ChamadasTelegram` (`grupo`): consulta `full_chat.call` e `GetGroupCall`, entra com `GroupCallConfig(auto_start=False)` (nunca cria), mutado, e só ouve em live (`rtmp_stream`) e canal de transmissão; participantes por `call_participant`, mão levantada por `EditGroupCallParticipantRequest(raise_hand)` direto no Telethon; `_ao_sair` repassa o fim do chat de voz. Modelo e textos em `nucleo/chat_de_voz.py`, evento `EstadoChatDeVoz`, janela `interface/chat_de_voz.py`, botão Iniciar chamada vira Entrar no chat de voz em grupo e canal, e menu Chamadas ganhou dois itens. Testes: `testes/test_chat_de_voz.py` (py-tgcalls simulado) e cinco em `test_janela.py`. Segunda fase (mesmo dia), cada item atrás da sua caixa em Recursos experimentais: quem está falando (`UpdateGroupCallParticipants` bruto, `active_date` de até 3 s; a lista põe "falando" no topo, vigia de 1 s apaga, botão e item de menu "Quem está falando"); aviso de chat de voz iniciado e marca "chat de voz/live em andamento" na linha da conversa (`chat_de_voz_avisar_inicio`; `ChatDeVozAtivo` vem da mensagem de serviço `MessageActionGroupCall` sem duração = começou, com duração = acabou, de `UpdateGroupCall` e do `call_active` dos diálogos ao abrir; a janela só mostra e fala se a caixa está marcada); vídeo (`chat_de_voz_video`: `RecordStream(camera=True, screen=True)`, os quadros de câmera e de tela vão a `destino_video` e à `VistaVideo` da janela do chat de voz, sem marcar vídeo de chamada 1 a 1). Terceira fase (mesmo dia): iniciar um chat de voz (`chat_de_voz_iniciar`; `ChatDeVozTelegram.entrar(criar=True)` usa `GroupCallConfig(auto_start=True)`; a janela SEMPRE pergunta antes porque avisa os membros; só administradores; entra falando mesmo em canal de transmissão; se já existe, só entra) e mandar câmera, tela e som do computador no chat de voz (reaproveita as rotinas das chamadas 1 a 1 de `ChamadasTelegram` por um adaptador, `_chamada(chat_id)` e `_Sombra`, em vez de duplicar; o estado do que mandamos é derivado de `_cam`, `_tela` e `_som`, nunca copiado, porque a tela vai pelo canal do vídeo mas não é a câmera; depois de cada troca de fluxo a janela reaplica o silêncio; não vale em live nem com o microfone bloqueado pelo administrador). NÃO verificado ao vivo: criar o chat de voz, ligar a câmera depois de já ter entrado sem vídeo (o py-tgcalls pode exigir reentrar), compartilhar tela no chat de voz, se o `active_date` chega com a frequência esperada, se a mensagem de serviço chega como `UpdateNewChannelMessage` em todos os tipos de canal, se os quadros chegam no modo de live (STREAM) e quais dispositivos eles usam, a mistura do áudio dos participantes na saída, entrar só como ouvinte sem microfone (`play` com fluxo `None`), o vídeo da live (fora do escopo desta fase) e o instante entre entrar e silenciar (o py-tgcalls entra com `muted=False`).

Janela de progresso do envio de arquivos grandes (WhatsApp): a DLL contava o avanço do upload só pelo `Write` do `arquivoContador`, mas o `EncryptStream` do whatsmeow grava por `WriteAt` quando o arquivo oferece esse método (o `*os.File` oferece), então nada era contado; o `Seek` de volta ao início, que só liga a fase de envio com `escrito > 0`, também não ligava, e o avanço ficava em 0 o upload inteiro (log de 16/11: 205 MB em 12 s, "último valor lido 0"; 88 MB em 13/11, igual). Nenhum evento `ProgressoEnvio` chegava à janela. Em `goneonize/transferencias.go`: `WriteAt` conta a escrita (fase 1, 0 a 10%) e `WriteTo` força a cópia pelo `Read` (fase 2, 10 a 99%). Teste Go novo (`transferencias_test.go`) reproduz o fluxo do `UploadReader` com o `EncryptStream` verdadeiro. Commit `ac2f9d1` na branch `aurora_social-0.10.0` do clone neonize; DLL em `neonize-build\saida .10-chamadas`. Instalar com `Backup\instalar-dll-com-avanco-do-upload.cmd` (restaurar: `restaurar-dll-antes-do-avanco-do-upload.cmd`). O lado Python não mudou. O Telegram nunca teve o problema (o Telethon chama o `progress_callback`).

## 2026.11.15.0

Conversas trancadas escondidas sozinhas: duas opções novas em Configurações, Privacidade, Conversas trancadas. "Esconder ao sair da janela" (ligada): quando nenhuma janela do Aurora Social está na frente (`_app_ativo`, `wx.GetActiveWindow`), as trancadas somem em até 1 s. "Esconder depois de N minutos sem teclado" (5; 0 desliga): conta desde a última tecla apertada (`_atividade`, atualizada em `_char_hook`) e fala "Conversas trancadas escondidas.". Um relógio de 1 s (`_vigiar_trancadas`) só roda enquanto as trancadas estão à mostra. **Sem teste ao vivo.**

Conversas trancadas: Esc na lista de conversas (ou no campo de busca) esconde as trancadas na hora, e trocar de filtro personalizado também. Com os filtros personalizados ligados a caixa de tipos sai da tela, e ela era o único jeito de sair das trancadas: depois do código elas ficavam à mostra, mesmo trocando de filtro (falha de privacidade apontada por ele). Agora `_sair_das_trancadas` (Esc) e `_ao_filtro_pers` chamam `_esconder_trancadas`. **Sem teste ao vivo.**

Fim do programa: `terminar_ja` (`__main__.py`) troca o `os._exit` por `TerminateProcess` do próprio processo. Em 15/11 o Aurora Social fechou, registrou "encerrado normalmente" e o processo ficou vivo por vários minutos: nenhuma janela aparecia e as novas aberturas achavam que já havia um Aurora Social aberto. O `os._exit` ainda descarrega as DLLs (a do WhatsApp, em Go, é a suspeita); o `TerminateProcess` não passa por essa etapa. Tudo já está gravado antes. Fora do Windows cai no `os._exit`. **Causa do travamento não confirmada; sem teste ao vivo.**

Chamada atendida: a fala avisa que a comunicação está sendo estabelecida (`_anunciar_conexao`). Entre atender e o som chegar passam alguns segundos (7 s na medição), e o Aurora Social ficava calado (a fala "Conectando." saía junto do foco ir para o Desligar, que o leitor de tela anuncia e a cala). Agora ele diz "Atendida. Estabelecendo a comunicação com <nome>." 400 ms depois, e repete "Ainda estabelecendo a comunicação." duas vezes, de 4 em 4 s, enquanto a chamada seguir em CONECTANDO. **Sem teste ao vivo.**

Botão "Iniciar chamada" escondido nos grupos e canais (`_mostrar_conversa`): não há chamada em grupo, e o botão ficava na ordem de Tab sem servir. Volta ao abrir uma conversa com uma pessoa. **Sem teste ao vivo.**

Foco do leitor de tela nas janelas da chamada e dos detalhes da conversa: depois de apertar um botão, o foco ia para o início da janela. Nos detalhes (`DialogoTexto.definir`), os botões eram destruídos e refeitos a cada ação; agora o botão que tinha o foco é lembrado (pelo rótulo e pela posição, porque o rótulo pode mudar, como Trancar/Destrancar a conversa) e o foco volta a ele. Na janela da chamada (`DialogoChamada.mostrar`), todo redesenho mandava o foco para o botão principal (Desligar); agora ele só vai para lá quando o ESTADO da chamada muda, e nas outras atualizações (silenciar, câmera, tela, som) fica onde estava. **Sem teste ao vivo.**

Compartilhar o som do computador e a tela nas chamadas do WhatsApp e do Telegram. No Telegram (`chamadas_telegram.py`), o py-tgcalls não lista telas aqui (`MediaDevices.screen_devices()` vem vazio), então a tela e o áudio saem de quadros nossos (`ExternalMedia`, `Motor.fluxo_externo` e `enviar_quadro`): a tela como I420 de até 640x360 (`video.Tela` + `reformat`) no lugar da câmera, e o áudio, quando o som do computador é compartilhado, como PCM de 48 kHz mono em quadros de 10 ms (microfone do Windows somado à captura por processo, `CapturaDoSom(taxa=48000, amostras=480)`), de um laço próprio; o silenciar passa a ser nosso (o mute da NTgCalls calaria o som junto) e voltar ao microfone do motor reaplica o mute. **Telegram sem teste ao vivo** (os quadros externos só foram conferidos com um motor falso). `midia/som_pc.py`: `CapturaDoSom` capta o loopback do WASAPI (soundcard) numa thread, em quadros de 60 ms (PCM 16 kHz mono, o formato do microfone da chamada), numa fila de 8 quadros; sem quadro entra silêncio, para o laço do microfone nunca esperar (o loopback não entrega nada com a saída muda). `ChamadasWhatsApp.compartilhar_som`: o quadro do microfone (já sem eco, ou o silêncio se silenciado) é somado ao do computador (`som_pc.misturar`, saturando) em `_enviar`; o microfone e o silenciar seguem como antes. A voz do outro lado: `midia/som_por_processo.py` capta o som de todos os programas menos o do Aurora Social (loopback por processo do WASAPI, `ActivateAudioInterfaceAsync` com `PROCESS_LOOPBACK_MODE_EXCLUDE_TARGET_PROCESS_TREE` e o PID do Aurora Social, só ctypes, Windows 10 build 20348 em diante): a voz do outro lado, tocada pelo próprio Aurora Social, e os avisos do programa não entram, sem cancelamento nenhum (`CapturaDoSom.exato`; testado com um tom no processo e outro num filho excluído). Sem esse recurso, cai no loopback comum e, quando a saída captada é a mesma em que a chamada toca (`parecem_o_mesmo`), `lig.eco_pc` (um `CancelaEco` só com eco, sem supressão de ruído) limpa o som captado antes da mistura (AEC3, menos exato; num teste ao vivo o tom do outro lado voltou por 2 a 6 s ao ligar a tela ou a câmera). A leitura do leitor de tela (NVDA) entra no som compartilhado. `video.listar_telas()` (EnumDisplayMonitors) e `video.Tela` (GDI, `gdigrab` do PyAV, 10 quadros por segundo, como a `Camera`): `compartilhar_tela` usa o mesmo codificador e o mesmo caminho do vídeo da câmera (a tela toma o lugar da câmera e vice-versa), e por padrão liga também o som (`chamada_tela_com_som`). `Chamada.tela`/`som_pc` e `suporta_tela`/`suporta_som_pc` (também em `EstadoChamada`); botões `TELA` e `SOM_PC`, listas de tela e de saída, caixa do som junto com a tela, itens no menu Chamadas. Pelo limite de 640x360 do vídeo, a tela vai como vídeo comum (não há o modo de tela do WhatsApp). **Sem teste ao vivo.**

Backup completo ou seletivo: a janela de Fazer backup começa com a caixa "Tipo de backup" (Backup completo, o padrão, ou Backup seletivo). No completo vai tudo, de todas as contas, e o Tab já pula para a senha; só no seletivo aparecem as partes e a lista de contas. Nova parte do backup, "Filtros personalizados" (`filtros`, as opções `filtros_personalizados`), que aparece também ao restaurar. **Sem teste ao vivo.**

Filtros personalizados (Configurações, Interface, botão Filtros): caixa "Ativar filtros personalizados" e, ativada, lista de filtros com Novo filtro, Renomear filtro e Excluir filtro. Cada filtro (`nucleo/filtros_personalizados.py`, valor `{"ativo", "lista"}` em `filtros_personalizados`) junta as contas e serviços (os itens do Alt+4) e os tipos de conversa (os do Alt+5, sem Trancadas): OU dentro de cada lista, E entre as duas, lista vazia não filtra. O nome é sugerido pelo que foi marcado e deixa de mudar quando a pessoa o escreve. Ativados e com pelo menos um filtro, as caixas de serviço/conta e de tipo saem da tela principal; com mais de um filtro entra a caixa Filtro. Alt+4 vai para a caixa Filtro (ou diz o nome do único), Alt+5 e o menu Tipo de conversa avisam que os filtros estão ativados. Trancadas (código digitado) seguem como antes. Vai e volta no backup. **Sem teste ao vivo.**

Backup por conta: com mais de uma conta, a janela de Fazer backup lista as contas (todas marcadas) e só as marcadas vão nas sessões, nas conversas e nas mídias (`backup.criar(contas=...)`: o banco único é copiado e filtrado por conta, as sessões e as mídias só da conta; o manifesto guarda `contas`). Restaurar: a janela lista as contas do backup (`contas_do_backup`); um backup de algumas contas, ou algumas escolhidas, troca só os dados delas (`_aplicar_parcial_no_banco_unico`: as linhas entram por cima das da conta, as sessões e as mídias dela são trocadas, o que havia vai para antes-da-restauracao, e as entradas das contas em config.json são juntadas, nao trocadas). Um backup parcial feito com banco único não restaura com a separação por conta ligada (aviso). Com a pasta das contas escolhida, a restauração agora entrega a conta na pasta escolhida (`_pasta_da_conta_no_backup` ignorava a escolha). **Sem teste ao vivo.**

Dados das contas (revisão do PR #79): uma caixa só, em Gerenciar contas, "Guardar os dados de cada conta em uma pasta separada", desmarcada por padrão (quem atualiza segue com o banco único, sem migração); marcada, aparece o campo da pasta (vazio = a pasta padrão) e o botão de escolher. A opção "pasta personalizada" e a mudança do banco único de lugar saíram (o layout antigo fica sempre na pasta de dados); as duas opções saíram de Configurações, Sistema. Mover pastas no mesmo disco só renomeia (sem gastar espaço; copiar 16 GB num disco quase cheio falhava e deixava cópias parciais); entre discos a migração confere o espaço livre antes de começar e, se faltar, não mexe em nada e a abertura mostra um aviso. Agendadas do WhatsApp: enviar e marcar atrasadas passam a conta (os números se repetem entre os bancos) e `Bancos.guardar_agendada` repassa o anexo. **Sem teste ao vivo.**

Pasta das contas personalizada (Configuracoes, Sistema): o botao "Copiar as contas para a pasta escolhida..." saiu. A copia rodava com o aplicativo vivo e, pior, depois de o OK salvar a pasta nova a origem calculada ja era a pasta nova — para todas as contas dava "A pasta nova é a mesma de antes" e sobravam copias pela metade. Agora o OK pergunta "Reiniciar agora?" como sempre; no reinicio, as contas desconectam ao fechar e a migracao da abertura leva cada conta da pasta padrao para a pasta escolhida (com conferencia e retomavel), antes de elas conectarem de novo — as contas voltam no lugar certo, sem copia manual.

Migrar entre os dois layout de dados (voltar ao antigo, ou ir para as pastas, em Configuracoes, Sistema): depois de copiar as linhas para o banco novo (unico ou da conta), o -wal dele e despejado para o arquivo (`PRAGMA wal_checkpoint(TRUNCATE)`, com falha ignorada e logada) e a troca dos caminhos das midias roda na conexao ja aberta, tentando de novo a cada meio segundo (e tambem quando abre o arquivo por conta propria): a primeira escrita no banco recem-criado de dezenas de MB podia falhar ("unable to open database file") e impedir o Aurora Social de abrir.

Pasta das contas personalizada: a abertura nao cai mais quando os caminhos das midias nao podem ser acertados logo depois da copia. O banco recem-copiado e aberto uma vez, o -wal e despejado e a troca roda nessa conexao; se ainda assim o arquivo nao abrir para escrever (o antivirus pode segurar o que a copia acabou de gravar por mais de cinco segundos), a pasta de origem fica, os caminhos antigos continuam valendo, e a abertura seguinte acerta tudo e so entao apaga a origem — a troca roda mesmo com a origem ja ausente, para consertar uma abertura anterior. A espera da troca subiu para 10 s (20 tentativas de meio segundo).

Voltar ao banco unico (Configuracoes, Sistema, desmarcando "cada conta com a sua pasta"): a abertura nao cai mais quando os caminhos das midias nao podem ser acertados no `aurora_social.db` recem-copiado — o antivirus pode segurar o arquivo por mais de dez segundos. A pasta da conta fica, os caminhos antigos continuam valendo (as midias aparecem) e a abertura seguinte acerta tudo e so entao apaga a pasta, como ja acontecia na ida para as pastas; uma conta que falhe nao impede as outras. Na ida, a troca dos caminhos passou a rodar antes de as midias serem movidas: se ela falhar, nada foi movido e os caminhos antigos continuam valendo. Testes novos em `test_bancos.py`.

Pasta personalizada nos dois layouts (Configuracoes, Sistema): antes ela so valia com "Guardar os dados de cada conta em uma pasta separada" marcada. Agora, com a separacao desmarcada, a abertura leva o layout antigo inteiro — o banco unico `aurora_social.db`, as sessoes e as midias — da pasta de dados para a pasta escolhida, ou de volta quando a pasta personalizada e desmarcada, copiando e conferindo antes de apagar a origem e acertando os caminhos das midias no banco; se algo falhar, tudo fica onde esta (os caminhos antigos continuam valendo) e a abertura seguinte termina. As configuracoes, os logs, os sons e os backups continuam na pasta de dados (`%APPDATA%\\Aurora Social`). O backup e a restauracao tambem passam a pegar e devolver o banco, as sessoes e as midias da pasta escolhida (`test_bancos.py` e `test_backup.py`). Desmarcar as duas caixas de uma vez (a separação e a pasta personalizada) agora também acha as pastas das contas que ficaram na pasta configurada, mesmo desmarcada, e devolve a sessão que a conta usava por último, vencendo uma sessão nova sem autorização que tenha ficado na pasta de dados (`test_bancos.py`).

Atalho novo para saber o tempo da gravacao (Midias, "Falar o tempo da gravacao em andamento", sem tecla atribuida por padrao): apertando, o Aurora Social fala "Gravando há M:SS" (ou "Gravacao pausada em M:SS"), tanto na gravacao por atalho quanto na janela de gravacao. Sem gravacao em andamento, fala "Nenhuma gravacao de audio em andamento.". Teste em `test_janela.py`.

Janela de gravacao com o tempo no titulo: gravando, o titulo passa a mostrar "Gravando - N segundos" (N inteiro, atualizado a cada meio segundo); pausado, mostra "Pausado - N segundos"; ao parar ou descartar, o titulo original volta. Na gravacao rapida do atalho (Ctrl+R), que nao abre janela, e quando a janela de gravacao e ocultada com o botao Ocultar, o tempo passa para o titulo da janela principal como mais um extra: "Aurora Social: Nome da conversa - gravando N segundos" (ou "pausado N segundos"), sem apagar o nome, o status ou a sincronia; ao mostrar a janela de volta ou parar, o extra sai. Testes em `test_dialogos_gravacao.py` e `test_janela.py`. **Sem teste ao vivo.**

Anuncios falados da voz sao opcionais (Interface, Conteudo falado): duas caixas novas, ligadas por padrao (o comportamento continua o mesmo): "Falar 'Preparando' ao gravar por mais de 20 segundos" cala o aviso "Preparando a gravação de M:SS..." na gravacao pelo atalho e na janela de gravacao (a conversao em segundo plano e o envio continuam), e "Falar 'Enviando mensagem de voz' depois de enviar" cala so esse anuncio ao enviar vozes (fotos e outros arquivos continuam sendo anunciados). Testes em `test_janela.py` e `test_configuracoes.py`.

Sons proprios de uma conversa (Detalhes, "Som desta conversa..."): terceira lista nova, "Todos os sons do pacote escolhido", com os arquivos de som do pacote marcado na lista de cima (da casa ou personalizado), em ordem; a lista so e refeita quando o pacote muda (mexer nela durante a escolha travava as setas), escolher um define o som do evento escolhido para a conversa e toca para conferir, e o Aurora Social nao fala por cima do NVDA, que ja anuncia cada item ao passar pelas setas.

Uma pasta de dados por conta: cada conta agora tem a pasta dela (`config.pasta_da_conta`), dentro da pasta das contas (a padrao `<dados>\contas` ou a pasta que as configuracoes de Sistema dizem), com `conversas.db`, `sessoes\` e `midias\` dentro. `armazenamento.bancos.Bancos` e a fachada que o resto do app usa no lugar do `Banco` (que segue, um banco por conta, na pasta da conta): metodos que levam `conta_id` despacham para o banco da conta (com a separacao desmarcada, todos vao para o banco unico `<dados>\aurora_social.db`); os globais (busca de mensagens, contatos, favoritas, midias para limpar, agendadas por numero...) juntam o resultado de todas as contas. `nucleo/migracao.py` migra uma vez, na abertura: copia as linhas de cada conta do `aurora_social.db` antigo (que fica renomeado, `aurora_social.db.antes-da-migracao`), move sessoes e midias conferindo a copia antes de apagar a origem (entre unidades tambem) e pode ser interrompida e retomada; um banco de conta que ja existia (migracao interrompida, backup antigo aplicado) recebe as linhas que faltaram por cima (`copiar_conta_de`). Em Configuracoes, Sistema, opcoes novas (todas valem na proxima abertura): "Guardar os dados de cada conta em uma pasta separada" (desmarcada, as contas voltam ao layout antigo — um banco so, as sessoes e as midias comuns — e `migrar` desfaz a separacao na abertura; marcada de novo, ele a refaz); "Guardar os dados das contas em uma pasta personalizada", com o campo "Pasta dos dados das contas" e o botao de escolher (marcada, a pasta das contas fica onde a pessoa escolher, e na abertura o que esta na pasta padrao vai para la, com conferencia); e o botao "Copiar as contas para a pasta escolhida...", que desconecta as contas, copia os dados de todas para a pasta escolhida (cada conta numa subpasta, com conferencia e os caminhos das midias acertados) e reconecta, para a pasta ja estar pronta antes de reiniciar. O botao "Mover pasta..." do dialogo de contas saiu (com o campo `pasta` por conta). Backup e restauracao no formato novo: o zip leva `contas/<id>/conversas.db`, as sessoes juntas (`sessoes/<arquivo>`, o nome diz a conta) e as midias `midias/<conta_id>/...`; `aplicar_pendente` entrega cada parte na pasta da conta e reescreve os caminhos (o manifesto lembra o formato novo em `pasta_por_conta`); backups do formato antigo seguem sendo criados, restaurados na raiz e distribuidos pela migracao. As agendadas do WhatsApp passam `conta_id` ao banco (`Banco.agendada`/`mudar_agendada`/`tirar_agendadas` aceitam o parametro, redundante neles). Testes novos em `test_bancos.py` (fachada, banco unico, pastas das contas e personalizadas, migracao nos dois sentidos, copia para a pasta escolhida) e do formato novo e do formato antigo sem separacao em `test_backup.py`. **Sem teste ao vivo.**

## 2026.11.14.0

- Chamada antiga não toca ao sincronizar mensagens antigas (relato repetido): `_ao_chamada` já tratava como velha a oferta com mais de 60 s só antes do fim da fila offline (`_fila_entregue`); passada a fila, uma oferta de tempos atrás (sincronização pedida ao celular, pareamento) tocava como nova. Agora, com mais de `OFERTA_ANTIGA_S` (600 s), a oferta é velha em qualquer momento (linha "encerrada", sem janela nem som); até 10 min de diferença do relógio ainda toca. Testes ajustados (ofertas recentes nos testes de chamada).
- Chamada da fila: a DLL (whatsmeow `call.go`, diff em `docs/neonize/whatsmeow-call-marca-offline.diff`) repassa a marca `offline` do aviso nos atributos do nó `offer`; com a marca e mais de 60 s de idade a oferta é velha mesmo depois do fim da fila (`_veio_da_fila`). DLL nova 5e7eb833... compilada, NÃO instalada (instalar com o Aurora Social fechado: `Backup\instalar-dll-com-marca-offline.cmd`; voltar: `Backup
estaurar-dll-antes-da-marca-offline.cmd`). Com DLL antiga vale só a idade.
- Limpar conversa daqui zera na hora as não lidas, as menções e as reações novas da linha da lista (e marca como lida na conta), sem esperar abrir a conversa (`_sem_nao_lidas_apos_limpar`).
- Lentidão com milhares de conversas (medido com 4.060 conversas e 187 mil mensagens): (1) a lista de conversas (`ListaDeTextos`) é virtual (`wx.LC_VIRTUAL`, textos em `itens`, `OnGetItemText`): recriar 4.060 linhas caiu de 6 a 7 s para uns 50 ms; (2) `ListaDeTextos.Atualizar` troca os textos em bloco e `_preencher_conversas` o usa no lugar do laço de `Delete`/`Append`: a troca de filtro caiu de 2 a 3 s para 5 a 70 ms; (3) índice `mensagens_por_remetente (conta_id, remetente, data)`, criado em `Banco._atualizar_esquema` (depois da coluna, para bancos antigos): `nome_do_remetente` caiu de 170 ms para 0,75 ms por chamada e `_previas_prontas`, que travava a abertura por 18,6 s, passou a menos de 1 s; (4) `_rotulo_da_conversa(c, em_uso)` normaliza a lista uma vez só por montagem; (5) `lista_msgs.Freeze()`/`Thaw()` ao refazer a lista de mensagens. `seguro` registra "lento: <tratador> demorou N s" para tratadores acima de 0,2 s (`LIMITE_LENTO_S`). A lista de mensagens continua `ListBox` (o NVDA recebe no máximo 255 caracteres de um item de `ListCtrl`, virtual ou não). `iniciar-aurora_social.bat`: o `pip list` só roda quando os componentes são instalados (poupa 0,6 s por abertura).

## 2026.11.13.0

"Limpar a conversa (aqui e no celular)" entrou também no menu de contexto da conversa (`_opcoes_da_conversa`, antes de Apagar) e no menu de contexto da seleção múltipla (`_opcoes_em_massa_conv`: "Limpar N conversas (aqui e no celular)", que chama `_massa_conversas("limpar")`). Status de outras pessoas seguem sem o item. **Confirmado ao vivo (limpar várias conversas).**

Feedback: caixa "Retorno via" (Telegram, WhatsApp, E-mail) antes do campo de contato (`interface/relato`, `nucleo/relatos.VIAS`, `DICAS`, `via_de`, `contato_de`). O rótulo do contato muda com a via; `contato_de` confere o formato (e-mail com @ e ponto; WhatsApp com `normalizar_telefone`; Telegram usuário de 5 a 32 caracteres ou número) e manda ao Worker o texto com a via na frente ("WhatsApp: +5521...", no mesmo campo `contato`, sem mudar o Worker). Config nova `relato_via`; quem já tinha contato salvo ganha a via por `via_de`. Teste novo em `test_relatos`. **Confirmado ao vivo.**

Encaminhar para o Status (pedido de usuário pelo Feedback): `nucleo/encaminhar.destinos(contas_status=[...])` põe um destino especial "Meu status" (`STATUS_ID`, tipo `status`) de cada conta conectada com `PODE_PUBLICAR_STATUS` no topo da lista; `categorias` o põe em "Só conversas". As conversas de status de outras pessoas (tipo `status`) deixam de ser destino (enviar texto a elas não funcionava). `para_status(item, servico)` diz o que não cabe: WhatsApp aceita texto (até 700 letras), foto, vídeo e voz/áudio; Telegram só foto e vídeo; documento e figurinha são pulados e entram em "Não foram encaminhadas". `janela._encaminhar` pergunta antes (a publicação é visível a quem vê os status) e `_encaminhar_para_status` chama `publicar_status` por item. Teste novo em `test_nucleo`. **Sem teste dele: pedido de usuário, quem pediu testa.**

## 2026.11.12.0

Conversa individual do WhatsApp e o endereço `@lid`: o iPhone guarda a conversa individual sob o LID, e o aviso de estado mandado só ao número era aceito pelo servidor e ignorado pelo celular (grupos, `@g.us`, sempre funcionaram). `_enviar_estado` ganhou `tambem_lid`: com ele, cria uma `MutationInfo` por endereço (número e LID, via `_lid_do_pn`) no mesmo patch. Usado por fixar (`fixar_conversa`), arquivar, silenciar, trancar, favoritar mensagem, apagar para mim, marcar lida pelo estado; `_mudar_conversa_inteira` (limpar e apagar a conversa) lança o segundo `MutationInfo` no LID. O log diz o endereço e o valor de cada aviso. Arquivar uma conversa fixada também a desafixa (`arquivar_conversa` chama `fixar_conversa(False)`; a janela zera `conv.fixada`, também em massa). `_ajustes_no_celular` lê o armazém do whatsmeow pelo LID primeiro (um registro antigo sob o número dizia "não arquivada" e `_conferir_arquivadas` desfazia o que o celular arquivara). Confirmado ao vivo: fixar, desafixar, silenciar, reativar, arquivadas pelo iPhone, trancar, destrancar, favoritar, desfavoritar e marcar lida. Sem teste: apagar para mim e limpar/apagar conversa individual.

Trancar e destrancar (`ProvedorWhatsApp.trancar_conversa`, `lockChatAction`, índice `lock` v5 `REGULAR_LOW`; padrão `False` em `Provedor`): botão "Tra&ncar a conversa" / "Des&trancar a conversa" só nos detalhes (`detalhes.trancar` chama `janela._trancar_conversa`); trancando, fecha a conversa se estiver aberta. Fora do menu Conversa e do menu de contexto; o item "Esconder as conversas trancadas" saiu do menu (`_esconder_trancadas` segue usado pelo código secreto). Confirmado ao vivo no iPhone.

Cabeçalho de idiomas do bot tradutor: `nucleo/ia/cabecalho_de_bot.sem_cabecalho_de_idiomas` tira a primeira linha "idioma → idioma" (curta, sem pontuação de frase, e só se sobrar texto); aplicada em `_traduziu_por_bot`. Confirmado ao vivo.

`guardar_historico` ignora a entrada de contato da agenda sem conversa iniciada (sem conversa, grupo, mensagem, data, não lida ou fixada), que aparecia como conversa vazia no pareamento.

Pagamentos e pedidos de empresas (`_detalhes_do_pagamento`, `_valor_em_dinheiro`): `_texto_interativo` acrescenta valor, itens, referência e formas de pagamento das ações `payment_info`, `review_and_pay` e `order_details`. `encEventResponseMessage` entra em `SO_CONTROLE` (resposta a convite de evento não é mensagem). Sem teste: dependem de receber uma mensagem assim.

Internos: `eventos_do_neonize` importa sob trava com até 3 tentativas e `_uma_conexao` repete em silêncio (até 3 vezes) o `_DeadlockError` de importação antes de mostrar o alerta de erro de conexão; log diagnóstico "chegou mensagem minha de outro aparelho"; o `.cmd` de registro de pacotes segue só para diagnóstico. Fora das novidades por decisão dele (o usuário comum não percebe).

## 2026.11.11.1

Limpar a conversa direto (pedido de usuária pelo Feedback: "atalho para limpar as conversas no Aurora Social e no celular de uma vez"): item novo "Limpar a conversa (aqui e no celular)" (`limpar_conversa`) no menu Conversas, depois de Silenciar, sem tecla de fábrica (a pessoa dá a tecla em Atalhos). `_limpar_conversa_do_menu` age na conversa em foco ou, no modo de seleção, nas marcadas (`_em_massa_conv("limpar")` e `_massa_conversas`, que chama `_limpar_varias_conversas`: uma pergunta só para todas, Limpar aqui e no celular, Limpar só aqui ou Cancelar). Opção nova `confirmar_limpar_conversa` (Interface, grupo Confirmações, ligada): desmarcada, `_limpar_conversa` e a limpeza em lote limpam na hora, aqui e também no celular quando a conta está conectada e deixa (`_pode_no_celular`), sem a pergunta; o lembrete de abrir o WhatsApp (`confirmar_aviso_celular`) segue valendo se estiver marcado. A opção vale também para a opção de limpar ao apagar um grupo, que usa `_limpar_conversa`; o botão Limpar dos detalhes abre a janela de limpeza completa (`_limpar_conversa_com_opcoes`), que continua com a sua própria confirmação (`confirmar_limpeza`). Ao contrário das outras confirmações de apagar (que, desligadas, escolhem o que menos apaga), esta segue o nome do item: aqui e no celular. `wx_falso` ganhou `CANCEL_DEFAULT`. **Sem teste ao vivo** (pedido de usuária).

Menu Busca: novo submenu do Menu, logo depois de Conversas (`m_busca`, "&Busca", categoria "Busca" na janela de atalhos), com tudo que é busca: Buscar conversa (Ctrl+F, `buscar_conv`), Busca por critérios, Busca global no Telegram, Buscar canais do WhatsApp e Buscar mensagens que faltam no celular (`buscar_faltam`, que estava solto em Conversas). Os itens da busca global e dos canais continuam aparecendo só com conta do serviço (`ITENS_POR_SERVICO` usa o menu de cada item). O item "Ouvir a última mensagem" (`ler_ultima`, Ctrl+R) saiu do menu Conversas, e com ele o atalho: o comando e `_ler_ultima` foram removidos. As teclas personalizadas dessa função, se houver, são ignoradas. **Sem teste ao vivo.**

Prévia de links antes do texto em toda mensagem com link: `modelos._so_link` (só valia para a mensagem que era apenas um link) virou `_previa_na_frente_do_texto`, que vale para qualquer texto que tenha prévia. Em `formatar`, o trecho "prévia do link: Título. Descrição" passa a vir antes do conteúdo (`previa_na_frente`, que continua exigindo os itens "conteúdo" e "prévia" ativos na linha), e o item "prévia" não repete no fim. Mensagem apagada e mensagem sem prévia seguem como antes. A busca da prévia (`previa_receber`, `previa_enviar`) já valia para o primeiro link de qualquer texto. Teste `test_mensagem_com_link_fala_a_previa_antes_do_texto`. **Sem teste ao vivo.**

Manter a posição das conversas fixadas: opção nova `manter_posicao_fixadas` (Interface, desmarcada). Marcada, `_ordenar` ordena as fixadas pela ordem guardada em `ordem_das_fixadas` (lista de "conta|conversa" nas configurações), em vez de pela mensagem mais recente (`_posicoes_das_fixadas`). A ordem de partida é a que a lista tinha ao marcar; a conversa que passa a ser fixada entra no primeiro lugar; a que deixa de ser fixada sai da ordem; as chaves de conversas ainda não carregadas (outra conta abrindo) mantêm o lugar, e a lista guarda no máximo 500. O filtro e a busca não mexem na ordem guardada. As não fixadas seguem por `-c.data`. `_aplicar_opcao` reordena e redesenha a lista na hora. **Sem teste ao vivo.**

Windows ARM, o programa fechava sozinho ao parear o WhatsApp (relato de 11/11; o técnico dela confirmou processador ARM, Windows 11 build 22631; os logs mostram o processo sumindo, sem erro algum, quando o neonize começa a conectar, em 8 de 8 tentativas): o Aurora Social é x64 e roda emulado. A hipótese é a preempção assíncrona do Go, que interrompe threads com `SuspendThread`/`SetThreadContext`, coisa que o emulador x64 do Windows ARM trata mal. `whatsmeow.go_sem_preempcao_assincrona` acrescenta `asyncpreemptoff=1` ao `GODEBUG` do processo, antes de a DLL carregar, só quando `arquitetura_do_processo` detecta ARM com Python x64 (a mesma condição do desvio da DLL); o log diz "Windows ARM com o Aurora Social x64: GODEBUG=...". **Hipótese não confirmada, sem teste no computador dela.** Teste sem versão nova: `setx GODEBUG asyncpreemptoff=1` no computador dela, fechar e abrir o Aurora Social e tentar parear.

Registro do ambiente na abertura (`__main__.descrever_ambiente`): a linha "ambiente: ..." agora diz o processador (`platform.machine()`) e a plataforma do Python (`sysconfig.get_platform()`, "win-amd64" num Python x64, mesmo emulado). Num relato de pareamento (usuária cujo programa some ao conectar o WhatsApp) a linha antiga não deixava saber se o Windows era ARM, o que importa porque o Aurora Social é x64 e o neonize pede a DLL pela arquitetura (`arquitetura_do_processo`). Quem não consegue parear passa a mostrar isso nos logs.

DLL do neonize: o envio de avisos de estado do aplicativo (arquivar, fixar, silenciar, apagar...) agora roda sob o mesmo lock da sincronização (`appStateSyncLock`, em `whatsmeow/appstate.go`: `sendAppState` toma o lock e chama `sendAppStateLocked`; o fetch depois do envio continua tomando o seu). Antes, um envio junto com uma sincronização disparada por notificação do servidor lia a mesma versão, o perdedor aplicava os conflitos em cima de uma versão que o outro já passara, e o LTHash de `regular_low` deixava de bater (`mismatching LTHash`, avisos de arquivar que o celular não aplicava). É o patch 0008 do WinZapp, aplicado sem mudança; diff em `docs/neonize/whatsmeow-appstate-envio-sob-o-lock.diff`. Só a DLL muda (os `.py` são os mesmos). Confirmado ao vivo (11/11): arquivar e desarquivar sincronizados, sem `mismatching LTHash` desde que a DLL nova entrou. Depois, a mesma DLL ganhou o evento 57 `AppStateMutation` (ver "Manter conversas arquivadas"): proto (as duas cópias de `Neonize.proto`), `main.go`, `events.py` e `aioze/events.py` e os `Neonize_pb2` regerados; branch local `aurora_social-0.10.0` do clone neonize, commit "evento AppStateMutation (57)", e patch 0003 do whatsmeow no clone `whatsmeow`. DLL anterior (só com o lock) em `Backup\neonize-0.10.0-chamadas-antes-do-evento-de-mutacao`. DLL anterior em `Backup\neonize-0.10.0-chamadas-antes-do-lock-appstate`.

Manter conversas arquivadas, só no Telegram: caixa em Configurações, Privacidade (campo `keeparchived` em `privacidade_conta.CAMPOS`, "keep" ou "unarchive", fora do WhatsApp por `SO_DO_TELEGRAM` em `campos_do`). É `GlobalPrivacySettings.keep_archived_unmuted` (e `keep_archived_folders`, os dois juntos), lido em `_ler_privacidade` e gravado em `_gravar_privacidade`; sem isso o Telegram tira da pasta a conversa não silenciada a cada mensagem, o que desarquivava as conversas com os bots. Confirmado ao vivo: parece ter obedecido. WhatsApp: a caixa foi tentada duas vezes e tirada nas duas. É o ajuste `setting_unarchiveChats` (`REGULAR_LOW`, versão 4, o mesmo do WhatsApp Web e do WinZapp; manter = `unarchiveChats` falso). O servidor aceita e devolve o aviso em 1 s, mas o iPhone do usuário NÃO aplica a mudança vinda do Aurora Social (nem com o WhatsApp aberto, nem depois de fechá-lo e abri-lo): só o primeiro envio (17:17, criando o ajuste) foi aplicado; o "Ativado" das 17:33 e o "Desativado" das 18:57 não. A caixa mostrava o que o Aurora Social mandou e ficou diferente do celular. Antes disso, uma versão sem lock na DLL também deixava `mismatching LTHash` em `regular_low` depois de cada envio (v608, v613); isso foi corrigido (item da DLL) e não voltou. Código que ficou, inativo para a tela: o aviso `AppStateMutationEv` é registrado (`_ao_mutacao_de_estado` só registra no log "manter conversas arquivadas, como o celular diz: ..." quando o celular muda o ajuste e guarda o valor em `<sessões>/<conta>-manter-arquivadas.json`), e `_manter_arquivadas`, `_definir_manter_arquivadas` e o ramo `keeparchived` de `definir_privacidade` não são mais chamados pela janela. No WhatsApp "Manter conversas arquivadas" se liga e desliga no celular (Configurações, Conversas). O servidor ficou com o último valor mandado (desativado) enquanto o celular tem ativado; o Aurora Social não depende disso. Agora o log registra "aviso de estado ... enviado e aceito pelo servidor" para todo aviso de estado (arquivar, fixar, silenciar...).

Bots do Telegram nos bastidores (descrever, transcrever e traduzir): quem arquiva a conversa com o bot a quer fora da lista, mas o Telegram a tira da pasta quando se escreve nela e quando o bot responde. `_perguntar_bot` agora olha se a conversa estava arquivada (`Conversa.arquivada`) antes do pedido; se estava, `_rearquivando` a mantém marcada como arquivada durante o pedido (a atualização da lista não a desarquiva, então não há som nem aviso) e, no fim, com sucesso ou erro, `_rearquivar` marca como lida e a põe de volta em Arquivadas (`edit_folder`). A que não estava arquivada fica como está. A estrutura foi dividida: `_perguntar_bot` cuida do arquivo e `_conversar_com_o_bot` do diálogo com o bot. **Sem teste ao vivo.**

Tradução por um bot do Telegram, como já havia para descrever e transcrever: opções novas `ia_bot_traduzir` (desmarcada) e `ia_bot_traducao_nome` (vazia, só com conta do Telegram). `ProvedorTelegram.perguntar_bot_texto` manda o texto como mensagem comum (até `LIMITE_DE_TEXTO_AO_BOT`, 4000 caracteres) e devolve a resposta pelo mesmo caminho de `perguntar_bot` (`_perguntar_bot` ganhou o parâmetro `texto`: espera as respostas que citam o pedido, o texto editado vale pelo valor final, `tempo` 60 s e `calma` 4 s). Em `janela.py`, `_traduzir_por_bot` roda fora da janela e `_ia_traduzir_caixa` e `_ia_traduzir_mensagem` perguntam o idioma e tentam o bot antes dos provedores; se o bot falha, sem resposta ou texto grande demais, `_traduziu_por_bot` avisa e segue pela ordem dos provedores (`pelos_provedores`, com o mesmo idioma). O @traduciendobot responde "Seleccioná el idioma de destino" com botões (relato de teste): `_perguntar_bot` ganhou o parâmetro `idioma` e, se a mensagem do bot traz botões, `catalogo.botao_do_idioma` acha o do idioma (`PADROES_DE_BOTAO`: nome em português, espanhol ou inglês, sem acento, ou a bandeira; "Português (Brasil)" antes de "Português"), `x.click` o aperta e a espera continua pela tradução (o pedido de idioma passa a valer só se o texto dele mudar, porque o bot pode editá-lo; as respostas que citam o pedido de idioma são aceitas). Sem botão do idioma, levanta RuntimeError e cai nos provedores; o log mostra os rótulos dos botões. Usa `_ia_texto_ocupada`, então não há dois pedidos juntos. O @nome de partida é @traduciendobot (o bot sugerido); a opção continua desmarcada. **Sem teste ao vivo.**

Agendar, data e hora: nos campos de `DialogoAgendar`, seta para cima e para baixo mudam o valor (`_tecla_da_data` e `_tecla_da_hora`; Page Up e Page Down andam uma semana na data e uma hora na hora; com Ctrl, Alt ou Shift a tecla segue normal) e o valor novo é dito por `falar` (a data com o dia da semana, `data_falada`). A lógica está em `nucleo/agendamento.py`: `mudar_data` (entre hoje e um ano à frente) e `mudar_hora` (vai ao próximo quarto de hora e dá a volta nas 24 h). `interpretar_data` aceita só números (`_data_so_com_numeros`): 1 ou 2 dígitos são o dia (o próximo, pulando os meses em que ele não existe), 4 são ddmm, 6 ddmmaa e 8 ddmmaaaa; 3, 5 e 7 são ambíguos e não valem. A hora só com números já valia (930, 1430). Os rótulos e as mensagens de erro citam isso. Botão "Agendar envio" (`botao_agendar`) logo depois de "Enviar", entre os botões de envio da conversa aberta: chama `_agendar_mensagem`, o mesmo comando do menu Mensagem (Ctrl+Shift+P), e mostra o atalho no nome quando a opção está ligada. Foi tentado antes um item Novo > "Nova mensagem agendada..." (escolhia a pessoa e abria `DialogoAgendar` sem a conversa), abandonado: o campo da mensagem da janela aberta por ele não aceitava colar (Ctrl+V sem efeito e Colar indisponível no menu de contexto) só nesse caminho, e a causa não foi achada; o item, o colar próprio e o diagnóstico foram tirados. **Sem teste ao vivo.**

Mensagens agendadas com arquivos (antes só texto): o comando "Agendar a mensagem digitada..." agora aceita as mídias coladas ou anexadas à caixa (foto, vídeo, áudio, voz e documento). `DialogoAgendar` ganhou `resumo` (as mídias a agendar), e com ele o texto é a legenda e pode ficar vazio. `_agendar_mensagem` agenda cada anexo com `prov.agendar_arquivo`, a legenda no primeiro que `_aceita_legenda` e, se nenhum aceita (áudio e voz no WhatsApp), o texto depois com `agendar_texto`; resposta e menções valem. Se um falhar, `_agendou` tira da lista só os que já foram (`feitos`) e deixa o resto nos anexos. Telegram: `_agendar_arquivo` usa `send_file(schedule=...)` com os mesmos atributos do envio comum (`_extras_do_anexo`, tirado de `_enviar_arquivo`), tempo de espera de 1 h para o envio do arquivo; a lista mostra o tipo (`_rotulo_da_midia`) e a legenda. WhatsApp (agenda daqui): `agendar_arquivo` copia o arquivo para `agendadas/` na pasta de dados e guarda o `Anexo` em JSON na coluna nova `agendadas.anexo` (migração em `_atualizar_esquema`); `enviar_agendada` envia por `enviar_arquivo` (a cópia é `temporario`, então o armazém a move) e, se o arquivo sumiu, publica `EnvioFalhou`; cancelar ou descartar apaga a cópia (`_apagar_copias`). Testes novos em `test_provedor_telegram.py`, `test_provedor_whatsapp.py` e `test_janela.py`. Confirmado ao vivo (11/11): mídia agendada no Telegram e no WhatsApp (com o Aurora Social fechado na hora, ao abrir ele ofereceu enviar e o Sim enviou). Fora desta versão: enquete, localização e contatos agendados.

Sons próprios da conversa por evento (PR #74, a partir do PR #70 de Tadeu): a janela "Som desta conversa" dos detalhes (`DialogoSomDaConversa`) escolhe primeiro o evento (`eventos_do_som_da_conversa`: mensagem recebida com a conversa fechada, na conversa aberta, menção ou resposta só em grupo, reação a uma mensagem sua e voto numa enquete sua) e depois o som desse evento em cada pacote (`pacotes_de_som.sons_do_evento`, o pacote ativo primeiro; o pacote que não tem arquivo do evento segue o evento comum, como `nova_pessoal` segue `nova`). Cada evento guarda o seu arquivo em `sons_de_conversa`: a chave `conta|conversa` é a de mensagem recebida (a das versões antigas, sem migração) e os demais eventos levam o sufixo `|evento` (`_chave_da_conversa`, `arquivo_da_conversa`, `definir_som_da_conversa` e `remover_som_da_conversa` ganharam o parâmetro `evento`; `quantos_sons_da_conversa` conta os eventos com som próprio). Em `janela.py`, mensagem na conversa aberta usa o som de `nova_aberta` e, sem ele, o de mensagem recebida; menção, reação e voto tocam o som próprio da conversa antes do do pacote. A lista marca o som já escolhido ao reabrir comparando o conteúdo (`_mesmo_arquivo`, porque o da conversa é uma cópia com nome em hash) e só refaz os itens quando os nomes mudam, para o leitor de tela não perder o item. Corrige a versão do PR #70, em que a lista vinha vazia nos pacotes da casa. Guia atualizado. Confirmado ao vivo (11/11): mensagem recebida, conversa aberta, menção, voto e reação.

## 2026.11.11.0

Botões da mídia depois da lista de mensagens: numa mensagem com mídia, até 4 botões (`botoes_midia`, `MAX_BOTOES_MIDIA`), os primeiros no Tab depois da lista: abrir/reproduzir, baixar sem abrir ou salvar, copiar a mídia e a primeira ação de IA (`_acoes_de_midia`, que reúne `_opcoes_midia`, copiar e `_opcoes_ia`[:1]). O botão de baixar vira "Salvar" quando o download acaba (`_ev_midia_baixada` refaz os botões). As mesmas ações viraram botões nos detalhes (Alt+Enter), que fecham a janela e agem. Opções novas em Mensagens, grupo "Botões depois das mensagens": `botoes_midia`, `botoes_resposta`, `botoes_links`, `botoes_pessoas` (todas ligadas por padrão; aplicam na hora); desligadas, o grupo some de depois da lista e continua nos detalhes. Esc em qualquer desses botões (`_botoes_de_contexto`) não fazia nada; agora faz o mesmo que na lista de mensagens (cancela download, para o áudio, volta da respondida ou fecha a conversa). **Sem teste ao vivo.**

Telegram, leitura (continuação): canais liam com `max_id=0` ("tudo"); agora até o id da última mensagem do servidor (`_ultima_do_servidor`), e `_conferir_leitura` (`GetPeerDialogsRequest`) loga "servidor depois da leitura: N não lidas…" (aviso se sobrar). Grupos com tópicos: o tópico só era lido se houvesse mensagem dele guardada aqui, sem menções nem reações, e "Marcar como lida" no grupo não chegava aos tópicos. Agora `_ler_topicos` pega `top_message` e as pendências de cada tópico no servidor (`GetForumTopicsByIDRequest`/`GetForumTopicsRequest`), lê com `ReadDiscussionRequest` e limpa menções e reações com `top_msg_id`; o grupo inteiro lê cada tópico pendente (100 primeiros) e tira o ponto de não lida; `_conferir_topicos` loga o que sobrou e, no Geral, tenta ler como o grupo. A janela zera os tópicos ao marcar o grupo. Depois de ler, `_conferir_grupo_de_topicos` pergunta ao servidor pelo diálogo do grupo (é dele a contagem do celular) e loga não lidas, lido até, última, ponto e `view_forum_as_messages`, mais os tópicos com pendência; se nenhum tópico tem pendência, lê também o grupo inteiro até `top_message`, mesmo com o servidor contando zero: ler um tópico só gera `updateReadDiscussionInbox`, e aplicativos que mostram o grupo como uma conversa só (de terceiros, por exemplo) só entendem `updateReadChannelInbox`, que vem de `channels.readHistory` (log de 11/11: tópico lido no servidor e o diálogo do grupo ainda com 50 não lidas). Confirmado ao vivo (11/11): o grupo com tópicos zerou no celular ao abrir no Aurora Social; "Marcar como lida" no grupo e o canal com `max_id` sem teste ao vivo.

Quedas curtas da conexão (logs de três máquinas): quase toda queda do WhatsApp é o servidor fechando a conexão (`failed to read frame header: EOF`, às vezes com `Received stream end frame` e `503 stream error`) e volta em ~1 s, mas cada uma tocava "desconectada", "reconectada" e falava "WhatsApp conectado.". Agora `_ev_estado` agenda `_avisar_queda_longa` para `SEGUNDOS_PARA_AVISAR_QUEDA` (10 s) depois da queda: só toca e fala se a conta continuar fora; a volta só toca/fala se a queda tinha avisado. Cada queda tem número, para um prazo antigo não valer para a queda seguinte; a fala de "precisa entrar de novo" conta como aviso. Vale para os dois serviços. No log, `queda do WhatsApp: N s fora; causa provável: servidor|keepalive|rede|EOF|desconhecida; a conexão tinha ficado N s no ar` (`sinal_de_queda`, `causa_da_queda` e um ouvinte do logger `whatsmeow.Client` em `WhatsApp`; janela de 15 s antes da queda). Prazo fixo, sem opção na janela. Testes novos em `test_janela.py` e `test_provedor_whatsapp.py`. **Sem teste ao vivo.**

Conversas que continuavam não lidas no celular (Telegram; sem logs que mostrem qual caso): três lacunas. (1) A mensagem que chegava na conversa aberta com a janela sem foco zerava a contagem daqui, mas só avisava a conta se a janela estivesse ativa, e nada avisava depois: agora `_leitura_pendente` guarda a conversa e `_ao_ativar` (EVT_ACTIVATE) a marca como lida quando a janela volta; abrir a conversa também confere. (2) O Telegram guarda menções e reações não lidas e o ponto azul de "marcada como não lida", que `send_read_acknowledge` sozinho não tira: agora usa `clear_mentions` e `clear_reactions` e, se a conversa tinha o ponto, `MarkDialogUnreadRequest(unread=False)`. (3) Abrir a conversa só avisava a conta se a contagem daqui fosse maior que zero; agora `precisa_de_leitura` (provedor; Telegram guarda menções, reações e ponto de cada conversa ao listar) também dispara. O log ganhou "leitura confirmada ao Telegram (menções N, reações N, marcada como não lida: sim/não)". Grupos com tópicos continuam lendo um tópico por vez. **Sem teste ao vivo.**

Mensagens agendadas no WhatsApp (o menu só dizia "ainda não agenda"): o WhatsApp não guarda agendadas, então o Aurora Social guarda no banco (tabela `agendadas`) e envia na hora. `AGENDA_LOCAL` no provedor; `agendar_texto`, `agendadas`, `cancelar_agendadas` e `mudar_horario_agendada` usam o banco (mesma interface do Telegram, então a janela é a mesma); `vencidas_da_agenda`, `enviar_agendada` e `descartar_agendadas` completam. A janela confere a cada 15 s (`_conferir_agendadas`) com a conta conectada: o que chegou na hora (até `TOLERANCIA_SEGUNDOS` = 120 s depois) sai pelo caminho de um texto comum; o que passou mais que isso (programa fechado ou sem conexão) fica marcado como atrasado e `_perguntar_atrasadas` pergunta: Sim envia, Não descarta, Cancelar deixa na lista ("passou da hora, não enviada"; mudar o horário a devolve à fila). A janela de agendar do WhatsApp começa avisando que o Aurora Social precisa estar aberto e conectado, e a fala ao agendar repete isso. A mensagem de "só dá para agendar até um ano" deixou de citar o Telegram. A tabela é apagada junto com a conta. **Sem teste ao vivo.**

Mensagens agendadas no Telegram: menu Mensagem, "Agendar a mensagem digitada..." (Ctrl+Shift+P) e "Mensagens agendadas...". O Telegram guarda e envia na hora (`send_message(schedule=...)`), mesmo com o Aurora Social fechado. `nucleo/agendamento.py` lê data (hoje, amanhã, dd/mm, dd/mm/aaaa) e hora (14:30, 9, 9h15, 930), exige pelo menos 1 minuto à frente e no máximo 1 ano, e descreve o horário em palavras. Provedor: `PODE_AGENDAR`, `agendar_texto`, `agendadas` (`GetScheduledHistoryRequest`), `cancelar_agendadas` (`DeleteScheduledMessagesRequest`) e `mudar_horario_agendada` (`EditMessageRequest(schedule_date=...)`); a base levanta `NotImplementedError`. Janelas em `interface/agendadas.py`: `DialogoAgendar` (texto, data, hora) e `DialogoAgendadas` (lista, mudar o horário, cancelar com confirmação). Ao agendar, o texto sai da caixa; se falhar, fica nela. Só texto; WhatsApp fica para depois (exige o Aurora Social aberto na hora). Confirmado ao vivo (11/11): agendar e receber na hora, com o Aurora Social aberto e com ele fechado; lista, mudar horário e cancelar não foram detalhados.

Voz e áudio, NVDA lendo a linha por cima do áudio: ao dar Enter numa voz ainda não ouvida, `_marcar_ouvida` trocava o texto do item em foco ("ouvida") com `SetString`, e o NVDA lê de novo o item em foco quando o texto dele muda. Agora `_preencher_mensagens(adiar=id)` não troca a linha da mensagem selecionada; a troca fica em `_texto_adiado` e entra em `_ao_selecionar`, quando a seleção sai dela (o item deixa de estar em foco). Hipótese ainda não confirmada com o NVDA; se a leitura continuar, o plano B é cancelar a fala do NVDA (`nvdaController_cancelSpeech`) logo depois do Enter. **Sem teste ao vivo.**

Busca de canais do WhatsApp, "Ver publicações" (ver o conteúdo antes de seguir): botão ao lado de "Seguir o canal" que lê as últimas 15 publicações do canal escolhido, sem segui-lo, com `get_newsletter_messages` do neonize (`publicacoes_do_canal`, no provedor). `nucleo.canais_whatsapp.resumo_da_publicacao` diz o tipo (texto, foto, vídeo, áudio, documento, figurinha, enquete, localização, contato) e o texto ou a legenda; `texto_das_publicacoes` monta o texto, da mais nova para a mais antiga, que abre em `dialogos.mostrar_texto`. Não baixa mídia. O log diz quantas vieram e os tipos, ou o motivo da recusa. Confirmado ao vivo (11/11): o WhatsApp devolve as publicações de canal não seguido. Ao fechar a leitura com Esc, o foco volta para o mesmo canal da lista de resultados (sem teste ao vivo desta parte).

Telegram, menção sem id: os botões de menção a robôs (`@nome`) diziam "Não consegui localizar esta pessoa." quando a busca do `@` falhou ao carregar a conversa. `_abrir_conversa_da_mencao` agora tenta de novo na hora pelo caminho dos links (com o motivo da falha e o /start para robôs) e o log da falha traz o tamanho do `@`, se é só ASCII e se termina em "bot". **Sem teste ao vivo.**

## 2026.11.10.0

Telegram, "Entrar" por link: antes qualquer falha da consulta (rede, espera do Telegram, grupo privado, nome que não existe) virava "O convite não vale mais ou foi cancelado". Agora só o que o Telegram diz expirado vira "O convite expirou. Peça um link novo a quem o enviou."; os outros casos têm a sua frase (link inválido ou cancelado, nome que não existe, grupo privado, espera de N segundos, sem resposta) ou o nome do erro. O WhatsApp ainda usa a frase antiga.

Telegram, links t.me/nome em mensagens: todo link público virava o botão "Entrar em @nome (grupo ou canal)", e para um robô ou uma pessoa ele recusava ("este endereço é de uma pessoa ou de um bot"), sem abrir a conversa. Agora o botão se chama "Abrir ou entrar em @nome" e, se o nome for de um robô ou de uma pessoa, abre a conversa como qualquer link de @usuário. Num robô que você nunca iniciou (conversa vazia, link sem `start`), o Aurora Social pergunta se quer iniciá-lo e, com sim, envia o /start. Só para grupos e canais continua o "Entrar" com confirmação.

Link de robô, canal ou grupo do Telegram cujo @ não é achado: a fala "Não encontrei @nome no Telegram." agora diz o motivo quando se sabe: nome que não existe (o robô ou canal pode ter sido apagado ou trocado de nome), nome inválido, o Telegram pedindo para esperar ou sem resposta. O log registra o tipo do erro e cada link aberto (esquema, host, se o Aurora Social o entende).

Mensagem de voz com legenda (possível no Telegram): a linha da mensagem e o menu de copiar passam a mostrar a legenda ("mensagem de voz, 5 segundos, legenda: ..."). Antes só áudio, foto, vídeo e documento mostravam; a legenda de uma voz ficava escondida. No WhatsApp voz não tem legenda, então nada muda lá.

Busca global do Telegram: botão "Ver mais" (Alt+M), depois da lista como os outros botões, que traz a página seguinte de mensagens e de posts públicos e acrescenta ao fim da lista, até o Telegram não ter mais. Mensagens passaram a vir direto de `messages.SearchGlobalRequest`, e posts de `channels.SearchPostsRequest`, cada um com o cursor da página seguinte (taxa da resposta, conversa e id da última mensagem, como o Telethon faz); pessoas, grupos e canais não paginam. `ResultadoGlobal.proximo` leva os cursores; o log da busca diz quantas conversas, mensagens e posts vieram e se há mais. O Esc que volta aos resultados guarda também onde continuar. Sem teste ao vivo.

Busca de canais do WhatsApp: a busca por texto pode devolver uma página sem nenhum canal e ainda mandar o cursor da seguinte (o WhatsApp filtra depois de paginar). A janela agora atravessa sozinha até 8 páginas vazias seguidas, tanto na primeira busca quanto em "Ver mais", antes de dizer que não há canais; só dá o fim quando o cursor some, se repete ou o teto acaba. A lista de recomendados sem categoria vem sem cursor (uma página só); as listas Em alta, Populares e Novos e a busca por texto paginam.

Janela de busca de canais do WhatsApp: os botões Seguir o canal, Ver mais, Copiar o link e Fechar passaram para depois da lista (do foco na lista, o Tab chega a eles); só o Buscar fica acima. "Ver mais" fica sempre ligado depois de uma busca e, quando há próxima página, o aviso falado lembra "Alt M, ou o botão Ver mais depois da lista". O leitor do cursor aceita qualquer campo com "cursor" e "end" no nome do `page_info`, e o log traz o conteúdo do `page_info`.

Buscar canais do WhatsApp: botão "Ver mais" (Alt+M) pede a página seguinte da mesma busca (`page_info.endCursor` da resposta, mandado como `start_cursor`) e acrescenta os canais novos ao fim da lista, repetidamente, até o WhatsApp não devolver canal novo ou não mandar outro cursor. A seleção vai para o primeiro canal novo. As páginas seguintes repetem o formato de consulta que valeu na primeira (`identidade`/`tipo_do_cursor`). `buscar_canais` agora devolve `Pagina(canais, proximo)`. O log da busca diz se há próxima página e, quando não há, as chaves da resposta. Sem teste ao vivo: o formato do cursor da resposta vem da tabela de tipos do whatsmeow, não de uma resposta vista.

Buscar canais do WhatsApp: o item "Buscar canais do WhatsApp..." do menu Conversas (só com conta do WhatsApp conectada) procura no diretório do WhatsApp canais que a conta ainda não segue, por texto ou pelas listas recomendados, em alta, populares e novos, com filtro de categoria. Seguir pede confirmação (a opção `confirmar_grupos_e_canais`) e põe o canal na lista de conversas; "Copiar o link" copia o endereço. A DLL do neonize ganhou `NewsletterMex` (`canais_mex.go`, chamada por ctypes, sem mudar os `.py`): uma consulta MEX genérica, porque o whatsmeow não tem a busca. Cada busca tenta, em ordem, vários números de consulta (primeiro os da tabela do whatsmeow, da versão do WhatsApp que o Aurora Social declara, depois os do WhatsApp Web lidos por outro projeto em 04/11/2026, que o WhatsApp recusou no primeiro teste) e lembra o que deu certo; se todos falham, o erro do WhatsApp chega até a pessoa e o log traz cada tentativa. Precisa da DLL nova (`Backup/instalar-dll-com-busca-de-canais.cmd`). Sem teste ao vivo: é a primeira vez que essas consultas rodam numa conta real.

O log do WhatsApp agora diz o id e a conversa quando chega apagar, editar ou reagir a uma mensagem que o Aurora Social não tem ("... de uma mensagem que não está guardada: id=... conversa=..."). Antes não dava para ligar o aviso a uma conversa, e é assim que se confere uma "não lida" do celular que o Aurora Social não mostra.

Mensagem apagada pelo autor no WhatsApp e guardada pelo Aurora Social: ao ler a conversa, o celular continuava mostrando "1 não lida". O recibo de leitura de uma mensagem apagada não tira essa marca. Agora, quando entre as lidas há uma mensagem apagada pelo autor, o Aurora Social avisa o celular também pelo estado do aplicativo (`markChatAsRead`, o mesmo que o WhatsApp Web manda ao abrir a conversa); o log registra "conversa lida avisada ao celular pelo estado". Leitura comum não muda. Causa deduzida do código, sem teste no celular.

Copiar a mídia (Ctrl+Shift+C ou o item "Copiar" do menu) numa mensagem ainda não baixada agora baixa a mídia e copia quando o download termina, em vez de mandar apertar Enter antes. Vale o de sempre do download: pergunta de tamanho grande, andamento e Esc para cancelar; com erro ou cancelamento, nada é copiado. Ao terminar, fala "Mídia copiada." (`_copia_pendente`). Sem teste ao vivo.

Busca global no Telegram: abrir um resultado e apertar Esc na conversa volta à janela de resultados, com o mesmo texto, filtros, lista e item em que você parou, sem buscar de novo. Outro Esc fecha a janela e volta à lista de conversas. Abrir outra conversa por fora cancela o retorno. `DialogoBuscaGlobal.estado()` e `restaurar()`; a janela guarda `_busca_global_volta`. Sem teste ao vivo.

A transcrição ou descrição feita pela IA não some mais quando a mensagem é gravada de novo pelo serviço (histórico, edição, recibo, F5). Antes, qualquer regravação (`INSERT OR REPLACE`) trazia a mensagem sem os extras `ia`, que só existem aqui. Agora `Banco._manter_ia` devolve a que estava guardada (e o log registra "transcrição/descrição da IA mantida") e `_mesclar` faz o mesmo na lista em memória. Só para mídias; texto não tem IA. Causa deduzida do código, sem ver o banco real.

Som de limite de lista: seta para cima no primeiro item ou para baixo no último, em qualquer lista do programa (conversas, mensagens e as listas de todas as janelas), toca um toque curto e grave (evento `limite_da_lista`, na tela de Sons, que pode trocá-lo ou desligá-lo). Cada pacote da casa ganhou o arquivo `limite_da_lista.ogg`. Um filtro de eventos do wx (`interface/limite_de_lista.py`, ligado em `__main__`) cuida de tudo, sem código em cada janela; vale para ListBox, CheckListBox, ListCtrl, a lista visual, caixas de escolha e grupos de opções (não para árvores). Com Shift, Ctrl ou Alt não toca. Sem teste ao vivo.

Voz e áudio colados ou anexados num chat do Telegram agora levam o texto da caixa como legenda, em uma mensagem só (antes o texto ia à parte, e até antes da mídia). No WhatsApp continua como era, porque lá voz e áudio não têm legenda: a mídia vai primeiro e o texto depois. `_aceita_legenda(tipo)` na janela decide.

Gravando voz, o Aurora Social cala os avisos de mensagens (opção "Calar os avisos de mensagens enquanto grava voz", em Mídias, grupo Gravação, marcada por padrão). Vale do começo ao fim da captura, pausa incluída: sem som nem fala para mensagem nova, sincronia, reação, voto de enquete e mensagem editada ou apagada (a barra de status segue atualizando). O que chega nesse tempo não é repetido depois. Chamadas e os sons da própria gravação não mudam. `gravador.gravando_agora()` diz se há captura ativa. Sem teste ao vivo.

Atualizar a lista de conversas (F5): quando todas as contas conectadas devolvem a lista, o Aurora Social fala "Conversas atualizadas." e toca o som de tarefa pronta (o mesmo do backup; dá para trocar ou desligar na tela de Sons). Se alguma conta falhar ou não responder em 30 segundos, fala "A atualização das conversas não terminou em todas as contas." com o som de erro. Os provedores ganharam `atualizar_conversas_avisando(ao_terminar)`; no WhatsApp o aviso sai depois das conferências de arquivadas e de nomes de grupos, no Telegram depois da busca e das histórias. Sem teste ao vivo.

Novo botão Confirmações (Configurações, Interface), com sete caixas, todas marcadas por padrão: perguntar antes de apagar mensagens; antes de apagar conversas; antes de limpar mídias e mensagens; lembrar de abrir o WhatsApp no celular antes de apagar lá; perguntar antes de entrar ou sair de grupos e canais; antes de bloquear ou desbloquear; antes de remover contatos e participantes (e recusar pedidos de entrada). Desmarcada a de mensagens, as suas saem só para você; a de conversas, só deste computador (a escolha que menos apaga). Ficam sempre: excluir conta, restaurar backup, desinstalar, padrões de fábrica, enviar a uma IA, permissões de robôs, trocar link de convite, sair de grupo ao apagar. `dialogos.perguntar(chave, ...)` e `Janela._sem_pergunta`. Sem teste ao vivo.

Apagar que ficava parado na pergunta (relato de 10/11; a causa foi o ambiente daquela sessão do Windows, que voltou ao normal ao reiniciar): corrigidas as donas de duas janelas no caminho. A limpeza aberta pelos detalhes da conversa passa a ser do diálogo dos detalhes, e o aviso de abrir o WhatsApp no celular passa a ser da janela de limpeza (antes, ambos da janela principal, com diálogos modais por cima). O log registra quando cada pergunta de apagar abre e o que foi respondido ("limpeza: pergunta aberta", "apagar mensagem: resposta ...").

Configurações: trocar de categoria logo depois de mudar uma opção de privacidade podia dar "wrapped C/C++ object of type StaticText has been deleted" (a resposta da conta chegava com a ficha já refeita). A ficha ganhou um número de vez.

Chamadas de saída do WhatsApp sem som (DLL; sem teste ao vivo): o plano B de relays passa a valer também para chamadas feitas por nós para uma pessoa. O prazo de 5 s conta do `<accept>` do outro lado.

Chamadas do Telegram: o log passa a dizer os microfones e as saídas que o Windows oferece, o que foi pedido e o que foi usado em cada chamada, cada estado com o tempo, e quem encerrou. Só diagnóstico (relato de voz robotizada).

## 2026.11.09.0

Inteligência artificial: nova opção "Tentar primeiro por um bot do Telegram", com o campo do @nome do bot (padrão @AmelieTelegramBot). Pela conta do Telegram, o arquivo vai ao bot e só vale a resposta que cita o pedido; sem resposta a tempo, vale a ordem dos provedores. Vem desmarcada e a descrição avisa que o arquivo vai a um serviço de terceiros. Vem antes da Meta AI. Na Meta AI, respostas atrasadas de outro pedido deixam de ser misturadas.

Mensagens de voz que paravam no meio: certas vozes do WhatsApp (as gravadas pelo WhatsApp Web, com pacotes de áudio de 120 ms) abriam, tocavam alguns segundos e paravam, porque a biblioteca de som falhava no meio do arquivo. Agora o Aurora Social confere por inteiro, antes de tocar, os arquivos Ogg/Opus e, se a biblioteca falhar, decodifica com o FFmpeg (o mesmo caminho dos áudios em M4A). A voz toca até o fim.

Chamadas recebidas sem som (plano B, DLL; sem teste ao vivo com um Android): numa chamada recebida de uma pessoa, se o relay escolhido não traz nada autenticado do outro lado em 5 segundos, o Aurora Social tenta o próximo relay da oferta (o de menor tempo de resposta primeiro), em vez de ficar sem som até o fim. Nas chamadas que funcionam nada muda; nas que falham pode levar alguns segundos a mais para o som chegar. Chamadas de saída e de grupo seguem como sempre.

Copiar na lista de mensagens: Ctrl+C agora copia o texto da mensagem em foco (antes era Ctrl+Shift+C; num campo de texto, Ctrl+C continua copiando o que está selecionado). Ctrl+Shift+C passa a copiar o conteúdo da mensagem: se ela tem um só (a foto, o áudio, o texto, o link), copia direto; se tem mais de um, como foto com legenda e link, abre uma lista para escolher o que copiar. Quem já tinha escolhido outro atalho para copiar mantém o seu.

Sons diferentes para o WhatsApp e o Telegram: na tela de Sons, cada evento que dá para distinguir ganhou uma linha para cada serviço, logo abaixo dele: mensagem recebida na conversa aberta, mensagem individual, de grupo, de canal e de comunidade (esta só no WhatsApp), menção ou resposta num grupo, reação a uma mensagem sua, voto numa enquete sua, toque de chamada recebida e chamada encerrada. Sem um arquivo para o serviço, toca o som de sempre, então nada muda até a pessoa escolher; desativar a linha de um serviço deixa só ele sem som. O som próprio de uma conversa continua valendo antes.

Nova opção "Formatação do texto das mensagens" (Configurações, Mensagens): o leitor de tela passa a poder dizer o que os asteriscos e sublinhados significam. "Anunciar" troca `**texto**` e `*texto*` por "negrito: texto", `_texto_` por "itálico: texto", `~texto~` por "tachado: texto", crases por "código: ...", `# Título` por "título: ..." e os itens de lista por "item: ..."; "Tirar os símbolos" deixa só o texto; "Como veio" (o padrão) não muda nada. Só pares bem formados são mudados: `2*3*4`, nomes de arquivo com sublinhado e endereços ficam como estão, e um asterisco entre números (`2*3`, `5 * 3`) é lido como "vezes" no modo Anunciar. Copiar, salvar e exportar usam o texto original.

Telegram, detalhes de um canal: se a conta não segue o canal (por exemplo, um que você abriu pela busca global), os detalhes dizem "Seu papel: você não segue este canal" e oferecem "Seguir o canal" no lugar de "Deixar de seguir" e "Silenciar". Antes o botão "Deixar de seguir" aparecia em qualquer canal, o que dava a impressão de que abrir o canal já o seguia.

Nova opção "Foco ao abrir uma conversa" (Configurações, Mensagens): na lista de mensagens (como sempre) ou na caixa de digitar. Numa conversa só de leitura o foco vai para a lista de mensagens.

Telegram: nova "Busca global no Telegram..." no menu Conversas, como a busca do aplicativo. Procura um texto no Telegram inteiro e junta tudo numa lista, cada linha dizendo o que é: pessoas, bots, grupos e canais (os da sua conta e os públicos, com @usuário, quantos membros ou inscritos e se você participa), mensagens de todas as conversas da conta (inclusive as que não estão guardadas no computador, com filtro por fotos, vídeos, arquivos, músicas, mensagens de voz, links ou GIFs) e posts públicos de canais que você não segue. Dá para escolher só um desses grupos. Enter abre a conversa (na mensagem, quando é uma mensagem) e o botão Entrar participa de um grupo ou canal público, depois de perguntar. O item some sem conta do Telegram ativada e fica sem atalho fixo.

Conversa silenciada e aberta: a mensagem nova não toca mais o som (a fala segue a opção "falar novas" de cada pessoa).

Configurações e menu só mostram o que tem conta ativada para usar (desativar a conta em Gerenciar contas também esconde): "Tentar primeiro pela Meta AI" e o item "Conversa com a Meta AI" do menu Novo somem sem conta do WhatsApp; "Tentar primeiro por um bot do Telegram", o campo do bot e "Barra na caixa de digitar abre os comandos do robô" somem sem conta do Telegram; "Avisar chamadas recebidas" (antes só do WhatsApp) aparece com qualquer das duas. Essa opção agora vale também para o Telegram: desmarcada, o Aurora Social ignora a chamada recebida do Telegram, sem tocar nem abrir janela, e sem recusar.

Menu Novo ganhou "Nova chamada de vídeo...": escolhe a pessoa, sem abrir a conversa antes, e já liga com vídeo (só entram as contas que fazem vídeo).

- Lista de conversas acompanha o que o celular faz (relato do responsável, 08/11). **Limpar conversa no celular** não chegava ao Aurora Social: o whatsmeow emite `events.ClearChat`, mas o neonize só repassava `DeleteChat`, e o "limpar" não fica no armazém (não dá para ler depois, como arquivada e fixada). A DLL passou a repassar o evento **54** (`ChatClear`; commit `0d32d2d` da branch `aurora_social-0.10.0`, patch em `docs/neonize/neonize-evento-chatclear-54.patch`, DLL anterior em `Backup/neonize-0.10.0-chamadas-antes-do-limpar-conversa`). `ProvedorWhatsApp._ao_limpar_conversa` ignora `FromFullSync` e respeita "manter o que apaguei no celular", zera as não lidas e publica `ConversaLimpaNoCelular`; `Janela._ev_conversa_limpa` apaga as mensagens até a data do aviso (`lastMessageTimestamp`; as mais novas ficam) pelo mesmo caminho da limpeza local (não voltam por histórico), mantém a conversa na lista e fala um aviso só ("foi limpa no celular e também aqui"). **Prévia velha**: `_tirar_da_memoria` não refazia o trecho da última mensagem; agora `_refazer_previa` o recalcula pelo banco sempre que mensagens saem (apagadas no celular, limpeza, favoritas). **F5 e fim da sincronia** conferem todos os trechos com o banco (`_carregar_previas(refazer=True)`, `_previas_prontas(..., completo_ate)`), a rede de segurança para o que mudou sem aviso. Precisa da DLL nova para o aviso de limpar. Testes em `test_janela.py` e `test_provedor_whatsapp.py`. **Não visto no app real.**

## 2026.11.08.0

- Chamadas, DLL (trazido do projeto WinZapp, do Gabriel, que usa o mesmo meowcaller; 07/11): três patches do meowcaller aplicados em `neonize-build/mc-whatsmeow` (diff em `docs/neonize/mc-whatsmeow-ordem-codec-estatisticas-do-winzapp.diff`) e presentes na DLL da neonize 0.10.0 instalada (conferido por texto na DLL, hash 0f17a9e2…, não por chamada). **0005** (autoria de Muhammet Enes Senovali): o codec negociado na chamada passa a valer (com `use_mlow_codec_v1=false` o encoder e o decoder são Opus de verdade, com PLC) e só pacotes SRTP autenticados entram numa fila que reordena e descarta duplicados (um pacote que falta é liberado quando outro chega 60 ms depois, ou a fila chega a 3; risco: até 60 ms a mais de atraso). **0006**: codec que chega tarde no `accept` é aplicado entre pacotes, sem trocar chaves SRTP. **0008**: a cada 5 s o log traz `audio receive summary` (pacotes do relay por tipo, falhas de autenticação, quadros liberados), útil para chamada sem áudio de entrada. Ficaram de fora o PCM de 48 kHz opcional (0007) e o que é só de grupo (0004, 0011, 0012); o nosso aceite sem `mute_v2`, a ressincronia do ROC e parar os outros aparelhos já existiam (autoria do responsável). **Sem teste ao vivo da fila de reordenação.**
- neonize 0.10.0 (`requirements.txt`; 08/11): a biblioteca oficial subiu da 0.5.2 para a 0.10.0 e a nossa DLL foi refeita sobre ela (`neonize-build\build-0.10.ps1`, branch `aurora_social-0.10.0`; mesmo whatsmeow `35ae409`). A oficial já traz `sessionsLock`/`clientFor`, então saíram os remendos que eram nossos para isso. Continuam só na nossa DLL: aviso ao vivo de arquivar e trancar (evento 50), downloads e envios com progresso, `RequestUnavailableMessage`, as chamadas (meowcaller) e o WAL do banco. `request_history_sync` passou a ter a assinatura oficial (`_pedir_historico` ajustado). Testado: 1493 testes, chamadas de voz nos dois sentidos e subida para vídeo com um participante virtual (`neonize-build\participante`, segundo número pareado). Ao empacotar, a DLL e os 6 `.py` da pasta `saida\0.10-chamadas` vão por cima do pacote. Chamada ao vivo com o celular de Android e o celular que segue tocando ao atender no Aurora Social continuam sem solução confirmada.
- Chamadas recebidas ocultas com o aviso desligado (pedido do responsável, 08/11): com "Avisar chamadas do WhatsApp" desmarcada, a chamada recebida não aparece em lugar nenhum, como se não tivesse acontecido: sem janela, som nem fala, **sem a linha da chamada na conversa** (antes ela ficava registrada) e sem contar como não lida. O motor de chamadas também a ignora, sem recusar: o celular e os outros aparelhos continuam tocando. `ProvedorWhatsApp._ocultar_chamadas` (lê a opção na hora), `_chamadas_ocultas`; vale para as chamadas que chegarem depois de desmarcar. Ligações que o próprio usuário faz não mudam. Teste em `test_provedor_whatsapp.py`. Não visto no app real.
- Teclas de atalho (Shift F1, pedido do responsável, 08/11): a janela mostra os atalhos em uso agora, com o que a pessoa mudou em Configurações, Atalhos, e não mais um texto fixo com as teclas de fábrica. Os atalhos vêm numa lista ("Categoria: Função: Tecla", só de quem tem tecla) montada na hora a partir do registro (`nucleo.atalhos.lista_dos_atalhos`); o texto da janela ficou com a estrutura, as teclas que não mudam (End e Home, Control Espaço, Control V, Tab, Aplicativos) e o resto da ajuda. **Enter ou Espaço numa função da lista fecha a janela e a executa** (`_executar_item_do_menu`, como se o item de menu tivesse sido escolhido; os atalhos globais, que não são do menu, avisam que valem fora da janela, e item desativado avisa que não está disponível). O botão **Personalizar atalhos** abre Configurações, Atalhos. `dialogos.mostrar_texto` ganhou o parâmetro `comandos`. Testes em `test_atalhos.py` e `test_janela.py`. Não visto no app real.
- Envio de vários arquivos (pedido do responsável, 08/11): o som curto de enviada continua a cada arquivo, mas a fala vem uma vez só, quando a fila termina: "3 enviadas." (opção "confirmar envio") ou, se algum falhou, "14 enviadas e 17 com erro." (sempre falado). Cada falha toca o som de erro na hora e vai para a barra de status, sem falar um por um; o motivo de cada uma fica no log e a mensagem na lista aparece como falhou. Arquivo único e texto seguem como antes ("Enviada."). `Janela._lotes`, `_midias_enviando`, `_resumo_do_lote`. Testes em `test_janela.py`. Não visto no app real.
- Lista de conversas: novo item "Estado da última mensagem, quando é minha" (pedido do responsável, 08/11). Fala entregue, lida, reproduzida etc. depois do trecho, só quando a última mensagem é minha e **só vale com o item "Trecho da última mensagem" ativado** (`lista_conversas.rotulo` ignora o estado sem o trecho). Vem desligado, logo depois do trecho, e também aparece no menu Exibir. A lista acompanha quando o recibo chega (`_ev_estados_mensagens` atualiza a prévia se for a última). `previas` passou a guardar também o estado. Não visto no app real.
- Nova opção "Falar o ponto do áudio ao avançar ou voltar com as teclas" (`falar_pulo_audio`, Mídias, Reprodução de áudio; marcada por padrão, como era): desmarcada, as setas do player e os atalhos Avançar/Voltar do menu Mídias pulam em silêncio. Os botões Voltar e Avançar do player e a tecla Início continuam falando. Não visto no app real.
- Redefinir as configurações aos padrões de fábrica (pedido do responsável, 08/11): botão "Redefinir as configurações aos padrões de fábrica" em Configurações, Avançado. Pede confirmação (Não é o padrão) e então marca como pendentes: todas as opções comuns, as listas de conversas e de mensagens, o aviso de mensagem nova, os atalhos e o pacote de sons (volta ao da casa, com todos os eventos ativados). Só vale ao dar OK ou Aplicar; Cancelar desfaz, como qualquer mudança da janela. Ficam de fora: contas, chaves de IA, a categoria Privacidade (para ninguém desligar a autenticação ao abrir nem o código das trancadas sem a senha) e os pacotes de sons criados pela pessoa. `ModeloConfiguracoes.redefinir_padroes`, `EstadoDeSons.redefinir`. Testes em `test_configuracoes.py` e `test_configuracoes_sons.py`. **Não visto no app real.**
- Tom de chamada feita (pedido do responsável, 08/11): o som que tocava era um sino de duas notas (A4 e E5, 1,67 s), repetido a cada 5 s; o tom de telefone só aparecia se o arquivo faltasse. Agora é um tom puro gerado pelo programa, em duas versões escolhidas numa caixa em Configurações, Sons ("Tom de chamada feita"): **Europa** (padrão, 425 Hz, 1 s de tom e 3 s de silêncio, repetido a cada 4 s) e **EUA** (440 e 480 Hz juntos, 2 s de tom e 4 s de silêncio, a cada 6 s), valores da tabela do WhatsApp Desktop. O tom toca ao escolher. "chamando" saiu da lista de eventos do pacote de sons (e os `chamando.ogg` dos pacotes da casa foram apagados); uma escolha antiga de som ou de desligar esse evento é ignorada. Opção `tom_de_chamada`; `fala.TONS_DE_CHAMADA`, `definir_tom_de_chamada`, `tocar_tom_de_chamada`; `_onda` aceita várias frequências. Testes em `test_sons.py`, `test_janela.py` e `test_configuracoes_sons.py`. **Não ouvido no app real.**
- Telefones do Brasil com e sem o 9 depois do DDD (relato de 08/11, confirmado no log do responsável: `SendMessageError: no LID found for …@s.whatsapp.net`, o contato estava registrado sem o 9). Muitos contatos antigos são assim. Novo `Provedor.confirmar_telefone(telefone) -> (id, motivo)`; no WhatsApp consulta `is_on_whatsapp` com as duas formas (`modelos.formas_do_telefone`: 13 dígitos com 9 → também sem; 12 dígitos de celular → também com; outros países e fixos, só a digitada), usa a registrada (a digitada primeiro, se as duas existirem) e guarda o telefone na forma que existe. Só se nenhuma existir diz "Este número não está registrado no WhatsApp. Confira o número: no Brasil, o app já tentou com e sem o 9 depois do DDD." (`_falar_nao_encontrei`, nas três telas que resolvem destino, e no Adicionar contato). Sem conexão ou com erro na consulta, vale o digitado, como antes. O Telegram não muda. Testes em `test_provedor_whatsapp.py` e `test_janela.py`. Contatos já salvos com a forma errada não são corrigidos sozinhos. Não visto no app real.
- Envio de vários arquivos (teste de 07/11 à noite, log do usuário): 9 arquivos na fila, 6 enviados com os nomes certos e 3 falharam com `OSError: [Errno 22]` ao ler o arquivo (`neonize get_bytes_from_name_or_url`; os três tinham 193 bytes, provavelmente só na nuvem do OneDrive ou em uso). O que parecia "repetidos e faltando" era a lista: as mensagens locais "enviando" eram pareadas só por texto e tipo, e vários documentos sem legenda são iguais nisso, então a falha de um aparecia no lugar de outro. Agora `_local_enviando` usa também o nome do arquivo (`EnvioFalhou.nome_arquivo`, preenchido no WhatsApp e no Telegram; sem nome ou sem coincidência, o comportamento antigo). Além disso `envio._preparar` testa a leitura do arquivo antes de entrar na fila e fala "Não consegui ler o arquivo…" (no envio múltiplo com o nome do arquivo). Não visto no app real.
- Confirmado pelo usuário: os três de 193 bytes eram arquivos do Google Drive (`.gdoc`, `.gsheet`, `.gslides`: atalhos de ~200 bytes que o Windows não lê). `envio._preparar` recusa essas extensões (`EXT_ATALHO_GOOGLE`) dizendo para baixar como PDF ou Word; a mensagem de leitura passou a citar também o Google Drive.
- Relato pela janela de Feedback (08/11, versão 2026.11.07.0): ao dar Enter numa conversa com mensagens não lidas, o leitor de tela repetia a conversa na lista ("Conversa de Exemplo, mensagem de voz, …") antes de ir às mensagens. Causa: `_abrir_conversa` zerava as não lidas e refazia a lista de conversas na hora, com o foco ainda nela; o rótulo do item perdia o "N não lidas" e o leitor o relia, enquanto o foco esperava o serviço (até 3 s). Agora, com não lidas, a lista só é refeita em `_dar_foco_as_mensagens`, depois que o foco passou para as mensagens. Sem não lidas, nada mudou. Teste ajustado (`test_abrir_conversa_com_nao_lidas_foca_o_marcador`). Não visto no app real com leitor de tela.
- Relato pela janela de Feedback (07/11, versão 2026.11.07.0). (1) O botão Anexar arquivo agora aceita vários arquivos de uma vez (`dialogos.escolher_arquivos`, `wx.FD_MULTIPLE`; `escolher_arquivo`, de um só, continua para o status). Cada um vai como documento, na ordem; o texto da caixa vira legenda só do primeiro, e uma resposta em andamento vale para todos. Arquivo inválido é falado com o nome e os outros seguem. (2) Busca de conversas: Esc na lista de conversas ou no campo de busca, quando não há mais nada a cancelar, limpa a busca ("Busca limpa") e refaz a lista; trocar o filtro de conta ou de tipo (também pelos atalhos de tipo) limpa a busca antes de filtrar (`_limpar_busca`). Sem opção nas configurações. Testes em `testes/test_janela.py`. Não visto no app real.
- Configurações: opções do mesmo assunto passam a ficar atrás de um botão, como a Sequência de áudio. Mídias ganha cinco botões: "Gravação" (gravar o microfone junto, estéreo do microfone e do som do computador, qualidade em mono e em estéreo, volume), "Chamadas de voz e vídeo" (eco, ruído, câmera ao atender, ligar de volta sem som, retorno da voz), "Download de mídias" (quando baixar, tamanho máximo, avanço falado, perguntar a partir de, barra de progresso), "Enter nas mídias" (áudio, imagem, vídeo e PDF) e "Reprodução de áudio" (janela ao tocar, quanto a velocidade muda, velocidade, falar de quem é o primeiro áudio). Mensagens ganha "Prévia de links" (a caixa e as duas de receber e de enviar). Ficam soltas só as de pasta e "Guardar direto" (uma depende da outra), e no resto só o que é sozinho no assunto. Só `grupo=` nas `Opcao`; `DialogoGrupoOpcoes` agora também cria campos de número (`volume_gravacao`, com o texto digitado valendo, como na tela solta) e refaz a lista de velocidades quando o passo muda (`_ao_escolher`). A busca continua achando todas. Testes em `testes/test_grupos_de_opcoes.py`; `wx_falso` ganhou `GetCount`, `GetString` e `EVT_SPINCTRL`. Não visto no app real com leitor de tela.

## 2026.11.07.0

- Configurações, Mídias: as 8 opções da sequência de áudio (a caixa "Sequência de áudios", que escolhe o que acontece quando um áudio termina, e as 7 "Na sequência de áudios, falar…/o cursor acompanha…") saíram da tela solta e ficam atrás do botão "Sequência de áudio" (`grupo="Sequência de áudio"`). `DialogoGrupoOpcoes` passou a aceitar caixas combinadas (rótulo criado logo antes da caixa). "Ao tocar o primeiro áudio, falar de quem é e a duração" continua solta, porque não é da sequência. O item do menu Mídia "Sequência de áudios..." segue como estava. A busca continua achando as opções.
- Janela Dispositivos de som (menu Mídia): as três caixas (saída de som, microfone e saída dos sons de aviso) eram criadas antes dos rótulos, e o leitor de tela, que usa o texto criado logo antes do controle como o nome dele, não os associava. Agora cada rótulo nasce logo antes da sua caixa (`DialogoDispositivos._campo`); `testes/test_rotulos_dos_dispositivos.py` confere a ordem (`wx_falso.criados`). As outras janelas com caixas combinadas já estavam na ordem certa (conferido: Chamada, Busca, Contatos, Criar conversa, Limpeza, Emojis, Encaminhar, Detalhes, Publicar status, Feedback, Configurações).
- Gravação em estéreo volta a ser mensagem de voz no WhatsApp (pedido: o iPhone mostra o controle de velocidade só em mensagem de voz). Prova: a mensagem de voz estéreo de um colega do WinZapp (17 s, 07/11) é M4A com AAC-LC, 48 kHz, 2 canais, `moov` antes do `mdat` (faststart), e toca no iPhone com velocidade; o WinZapp a envia como PTT com mimetype `audio/mp4` (`core/voice_stereo.py`: o iPhone não toca Opus estéreo, mas toca AAC-LC estéreo, também como voz). Nosso teste de 06/11 com "AAC como voz" falhava porque o envio só aceitava Ogg/Opus (`preparar`) e mandava o mimetype do Opus. Agora `gravador.converter_m4a` gera o M4A (PyAV, `aac`, formato `ipod`, `+faststart`, 48 kHz, kbps da opção de estéreo, sem MP3), `envio.preparar(.m4a, voz=True)` devolve `VOZ` com `audio/mp4`, e o WhatsApp manda `PTT=true` com o mimetype do anexo. No Telegram o estéreo continua áudio comum (`Gravacao.como_voz_em`). **Sem teste no iPhone.**
- Configurações, Privacidade: a caixa das conversas trancadas e os campos do código secreto (atual, novo e repita) saíram da tela solta e ficam atrás do botão "Conversas trancadas" (`grupo="Conversas trancadas"` na opção `trancadas_exigir_codigo`, mesma janela dos grupos de opções, `DialogoGrupoOpcoes`, que agora traz os campos do código depois da caixa; funções `criar_campos_do_codigo` e `mostrar_campos_do_codigo` serviam ao painel e à janela). O que a busca achar continua aparecendo solto, e "Código secreto das conversas trancadas" (Ir para / busca) abre a janela com o foco certo. Se o código estiver errado ao dar OK, a janela abre no campo com problema.
- Chamadas recebidas sem som do outro lado (relato de um usuário, logs de 03 a 05/11: 5 de 5 atendidas falharam, todas de chamadores com `device_class` na oferta; as de saída dele funcionam): o mesmo sintoma está em purpshell/meowcaller#40 (e #37) no mesmo commit `c48c3e2a243c` da nossa DLL. Causa apontada lá: quando nenhum `<te2>` da oferta tem `is_fna="1"`, `getMediaRelayEndpoint` cai no relay próprio (`auth_token_id != 0`), que não repassa o áudio de quem chamou. Mudança (`docs/neonize/mc-whatsmeow-escolha-do-relay.diff`): numa oferta recebida sem FNA, escolher o relay não próprio (`auth_token_id == 0`) de menor `c2r_rtt`; com FNA ou sem candidato, tudo como antes. Novo log `Aurora Social: relays da oferta e o escolhido para a midia` (nome, fna, token, auth e rtt de cada relay; sem endereços). É heurística de poucos casos (a PR #26 do meowcaller, bind em todos os relays, é o plano B). Testes Go do pacote passam. **Sem teste ao vivo.** Também novo log `Aurora Social: oferta recebida, stanza e filhos`: atributos do nó `<call>` (platform, version, e, t; sem id, from, to nem o nome de quem liga) e, de cada filho da oferta, só a tag e os nomes dos atributos, para ver se algo identifica a versão do chamador.
- Proteção ao entrar, Windows Hello: o pedido era feito sem janela dona (`UserConsentVerifier.request_verification_async`) e o Windows não mostrava o aviso; a espera não acabava e o Aurora Social ficava aberto e invisível, sem pedir o PIN (07/11; o log parava em "aplicativo wx criado" e a segunda abertura dizia "já há outro Aurora Social aberto"). Agora `nucleo/hello_janela.py` usa `IUserConsentVerifierInterop.RequestVerificationForWindowAsync` (ctypes) com o HWND de uma janela do Aurora Social (`interface.seguranca.pedir_hello`): o aviso do Windows aparece (conferido aqui: janela "Segurança do Windows" visível e cancelamento respondendo), e a janela traz o botão "Usar o PIN do Aurora Social" (Esc também), para nunca depender só do Hello. Falta ver ao vivo uma verificação com sucesso (digital, rosto ou PIN do Windows).
- Contribuição de Tadeu Júnior (tadeujrtec, PR #53): fluxo de saída aberto para os sons de aviso (`_SaidaDosAvisos`, menos atraso; medido aqui: de cerca de 246 ms para 131 a 141 ms entre pedir o som e ele sair, estimado pela latência do dispositivo) e caixa "Sons na pasta do pacote" em Configurações, Sons (`pacotes_de_som.arquivos_da_pasta`). Ajuste nosso por cima: o fluxo fecha depois de `TEMPO_OCIOSO_DOS_AVISOS_S` (60 s) sem som e reabre no aviso seguinte, no dispositivo padrão do momento.
- Chamadas de vídeo, sem som do outro lado (relato de um usuário, logs de 06/11): nas chamadas de vídeo a DLL entrega o áudio (274 a 863 quadros), mas o alto-falante toca só 13 a 77; na chamada só de voz toca todos (174 de 174). O laço `_receber` consome menos de 1 quadro por segundo quando há vídeo. Causa ainda não achada. Diagnóstico novo (`_DiagnosticoDoAltoFalante`): a cada 5 s registra quadros tocados e o tempo em leitura, retorno, escrita e referência do eco; se tocar menos de 20 quadros em 5 s, grava a pilha de cada thread (até 2 vezes por chamada). Pedir a ele uma nova chamada de vídeo e procurar `alto-falante da chamada` nos logs.
- Atualizador, plano B: quando a consulta à API do GitHub falha (por exemplo, pelo limite de consultas por endereço), a janela de atualização mostrava só "As novidades estão na página da versão: <endereço>". Agora `_pelo_site` lê o texto das novidades da própria página da Release (`novidades_da_pagina`, a mesma resposta que já traz o endereço da versão) e o mostra por extenso; só se não achar a seção cai no aviso com o endereço. Testado com a página real da 2026.11.06.0 (25 itens, igual ao da API).

## 2026.11.06.0

(inclui tudo o que estava em preparo como 2026.11.05.0, que não chegou a ser publicada)

- Ocultar janelas de ação (pedido do responsável, 06/11/2026): `Janela._ocultar_janela / _mostrar_oculta / _ocultas_vivas / _reexibir` (item "Mostrar a janela oculta", Ctrl+Shift+O, em Ir para; várias ocultas pedem qual mostrar; as que fecharam sozinhas saem da lista). Botão "Ocultar" em `JanelaDeProgresso` (acha a janela principal por `wx.GetApp().GetTopWindow()`; sem ela só esconde), "Ocultar a janela" em `DialogoChamada` (Esc na chamada em andamento agora oculta, antes só falava "use Desligar"; chamada encerrada reexibe a janela para fechar) e em `gravar_voz`. `gravar_voz(..., ao_terminar=, ocultar=)` ficou sem modal (retorna o diálogo; o resultado vem por `ao_terminar`); sem `ao_terminar` segue modal (a voz do status). `_gravacao_pronta` manda a gravação para a conversa em que ela começou (abre essa conversa antes, se a pessoa mudou) e descarta se ela sumiu; só uma janela de gravação por vez. Limite: uma barra de andamento cuja dona é uma janela modal (como os detalhes) segue com o programa preso por essa dona; ocultar não resolve esse caso. Só testes automáticos; a janela real, o foco depois de ocultar e o NVDA não foram vistos.
- Emojis por categoria: `ferramentas/gerar_emojis_grupos.py` gera `nucleo/emojis_grupos.py` do `emoji-test.txt` do Unicode 18 (9 grupos, 1923 emojis, todos classificados; o pacote `emoji` não tem categorias e a ordem dele não é a do Unicode); `emojis.categorias/categoria_de/da_categoria` e `buscar(texto, limite, categoria)`; caixa Categoria em `DialogoEmoji`.
- Seleção múltipla nas outras listas: `Marcas` (interface/marcas.py) em contatos, bloqueados, resultados da busca (Ctrl+C copia) e emojis (`varios=True` ao escrever; a marca acompanha a troca de tom); `DialogoLista` ganhou `chave` (identifica o item pelo id da mensagem entre recargas) e ações em lote em favoritas (desfavoritar), fixadas (desafixar) e silenciados (voltar a ver). Não ganharam: contas (já têm caixa de marcar por conta), pedidos de entrada e encaminhar (já são múltiplas), lista de comandos do robô e telas de uma escolha só.
- Estéreo no iPhone (relato do responsável, 06/11/2026: a gravação em estéreo não tocava no iPhone): a mensagem de voz do WhatsApp (PTT) é Opus mono, e o iPhone não toca a estéreo. Agora `Gravador.parar` gera M4A (AAC, dois canais, `converter_aac` pelo PyAV, na taxa da gravação) quando a fonte entregou dois canais, `Gravacao.estereo` avisa, e a janela envia como áudio comum (`voz=False`, mime `audio/mp4`) em vez de mensagem de voz. A voz do status e a gravação mono seguem Ogg/Opus de voz (`_novo_gravador(estereo=False)` no status). Só testes automáticos; falta o iPhone tocar o M4A (o WhatsApp costuma tocar AAC) e ver como fica no Telegram. **Segunda tentativa (relato do mesmo dia):** as primeiras gravações, ainda em Opus estéreo como mensagem de voz, o iPhone não tocou, e o M4A veio como áudio "não disponível" (o PyAV grava o índice `moov` no fim do arquivo). Agora o estéreo é MP3 (`converter_mp3`, libmp3lame pelo PyAV, 44,1/48 kHz, `audio/mpeg`), o formato que o iPhone toca como áudio comum. Confirmado pelo responsável: o MP3 toca no iPhone, mas sem controle de velocidade (só mensagem de voz tem). Foram testados também Opus estéreo (libopus) e AAC com `moov` no início, ambos como mensagem de voz: o iPhone não tocou; só o MP3 tocou. Decisão: estéreo é sempre MP3, como áudio comum; mono segue Ogg/Opus de voz. Os arquivos saem sem etiquetas (um relato do Baileys mostra que etiquetas derrubam o download no iPhone).
- Seleção múltipla (pedido do responsável, 06/11/2026): `interface/marcas.py` (`Marcas`, para wx.ListBox simples) e a própria `DialogoLista` de `detalhes.py` ganham Control Espaço / Espaço / Control A / Esc, com "Marcado:" no item e fala da contagem. Aplicada em: mídias da conversa (menu das marcadas: salvar numa pasta, que baixa as que faltam antes e nunca sobrescreve, apagar com uma pergunta só, copiar), favoritas e fixadas (as ações de uma só), Contatos (Remover) e Contatos bloqueados (Desbloquear em lote). Já existia nas conversas e mensagens. Não feito: resultados da busca, membros do grupo, pedidos de entrada (já múltipla), emojis, contas, encaminhar (já tem caixas), robôs; ver pedidos-06-11.
- Aviso falado de mensagem nova: `nucleo/aviso_de_nova.py` (itens e ordem), opção `aviso_nova`, botão em Configurações, Interface; `_texto_do_aviso` monta a frase. O padrão repete a de antes. Entra no backup (EXTRAS).
- Proteção ao entrar: `nucleo/seguranca.py` (PIN com PBKDF2, DPAPI da conta do Windows para saber se é este computador, Windows Hello pelo pacote `winrt`, espera de 30 s depois de 5 erros) e `interface/seguranca.py`. `seguranca.json` fica na pasta de dados e nunca vai no backup; a marca `seguranca_ao_entrar` do config.json, sem o arquivo, impede de abrir (e fica fora do backup, para não trancar quem restaura). Em outro computador só vale o PIN, e depois do PIN o Aurora Social oferece o Windows Hello de lá. Verificada a abertura do Windows Hello (`check_availability`: neste PC não há Hello configurado); a janela do Hello e o fluxo do PIN não foram vistos de verdade. `winrt-*` entrou em requirements.txt e no spec. Limite: dados não cifrados.
- Teclas de edição: `atalhos.e_de_edicao` e duas tabelas de aceleração em `_ajustar_tabela_de_atalhos` (a sem as teclas de edição vale com o foco num TextCtrl editável).
- Configurações: `_confirmar_numeros` lê o texto dos SpinCtrl ao dar OK (o Windows só confirma o valor ao sair do campo); `configuração mudada: chave = valor` no log. Os relatos do responsável de que "mensagens por vez" e "manter apagadas" só valiam ao reabrir não se reproduziram no teste com a janela de teste: as duas aplicam na hora; se continuar, o log da mudança dirá o que chegou.

## 2026.11.05.0 (não publicada; incluída na 2026.11.06.0)

- Gravação (pedidos do responsável, 06/11/2026): opções `gravar_microfone_estereo`, `gravar_som_estereo`, `qualidade_gravacao_mono` (padrão 64), `qualidade_gravacao_estereo` (padrão 128), de 32 a 256 kbps, e `volume_gravacao` (10 a 400%). As fontes dizem os `canais` (1 ou 2; um microfone de um canal grava mono mesmo com estéreo pedido); `FonteMista` soma o microfone igual nos dois canais; o WAV e o Opus saem com os canais da fonte; `converter(wav, destino, kbps)` usa `compression_level`, porque o libsndfile 1.2.2 recusa o modo constante. Medido: cerca de 6 + 250 × (1 − nível) kbps por canal (`nivel_de_compressao`). O ganho é aplicado em cada bloco e limitado a −1..1. A janela cria todos os gravadores por `_novo_gravador`. Converter um arquivo para voz (`envio`) segue mono, na taxa padrão. Não testado com hardware real, nem se o WhatsApp e o Telegram tocam uma nota de voz em estéreo nos celulares.
- Tom de chamada feita (quem liga ouve o de telefone): o som padrão de "chamando" era um tom de 425 Hz de 1,5 s repetido a cada 3 s. Agora segue o telefone brasileiro: 425 Hz, 1 s de tom e 4 s de silêncio (`DURACAO_TOM_DE_CHAMADA_MS` 1000, `INTERVALO_TOM_DE_CHAMADA_MS` 5000; o toque de quem recebe continua a cada 3 s). O som personalizado do pacote também repete a cada 5 s. Sem ouvir numa chamada real.
- Criar tópico em grupo do Telegram: menu Novo, "Novo tópico no grupo..." (`janela._novo_topico`) pede o nome do tópico no grupo com tópicos em foco (o selecionado na lista ou o da conversa aberta) e cria com `ProvedorTelegram.criar_topico` (`messages.CreateForumTopicRequest`; o id do tópico vem da ação `MessageActionTopicCreate` da resposta). Atualiza a lista e abre o tópico novo. Sem permissão (precisa ser administrador com o direito de gerenciar tópicos, ou o grupo deixar qualquer um criar), explica o motivo. `PODE_CRIAR_TOPICO` na base. Sem teste real no Telegram.
- Reação cifrada do WhatsApp (`encReactionMessage`): no grupo "Ofertas Bom preço 2" (grupo de avisos de comunidade) as reações chegavam como "mensagem sem suporte ainda" ("tipo do WhatsApp: encReactionMessage", 10:06 e 11:25 de 06/11). Essa reação vem cifrada com o segredo da mensagem original. O neonize não exporta o `DecryptReaction` do whatsmeow, então `nucleo/reacao_cifrada.py` refaz o cálculo (HKDF-SHA256 com sal vazio e `id + autor + quem reagiu + "Enc Reaction"`, AES-GCM, protobuf `ReactionMessage`), com o segredo lido da tabela `whatsmeow_message_secrets` da sessão (só leitura; 11 segredos desse grupo estavam guardados). `_tratar_reacao_cifrada` tenta telefone e LID como autor e como quem reagiu, e aplica como reação comum (`_aplicar_reacao`, que a reação normal também usa). Sem o segredo ou se não abrir, só ignora (não vira mais mensagem sem suporte). As duas linhas já gravadas ficam como estão. Testado com ida e volta e com o vetor da RFC 5869; falta ver uma reação real chegar.
- Filtro de chamadas: o tipo de mensagem "Chamada" na busca por critérios (`busca.e_chamada`: mensagem "outro" cujo texto começa com "Chamada de ", "Chamada agendada" ou "Conversa de voz", as linhas que `nucleo.chamadas` e o histórico do WhatsApp deixam) e o item "Ver o histórico de chamadas..." no menu Chamadas, que abre a busca já feita (`_ver_chamadas`), das mais novas para as mais antigas, sem mudar os critérios lembrados da busca. Escolher uma abre a conversa na chamada. Só as chamadas que viraram linha na conversa: as do WhatsApp; as do Telegram não deixam linha. Sem teste real.
- Meta AI: menu Novo, "Conversa com a Meta AI". O número dela muda a cada conversa: usa a conversa `@bot` que a conta já tem (iniciada pelo celular) e guarda o endereço das respostas; o fixo (`867051314767696@bot`) só vale se não houver nenhuma. Como provedor da lista foi retirada (exige aceitar os termos pelo celular de tempos em tempos); virou a opção `ia_meta_primeiro` ("Tentar primeiro pela Meta AI", desmarcada por padrão): `servico.executar_em_ordem(meta=...)` tenta antes a Meta AI (`executar_meta`, `WhatsApp.perguntar_meta_ai`, que reconhece o aviso de termos pelo celular) e, se falhar, segue a ordem dos provedores. Vale para voz, áudio, imagem, figurinha e vídeo (por quadros) nas mensagens; a descrição de um arquivo de imagem avulso não usa. Sem teste real.
- Reiniciar: item "Reiniciar o Aurora Social" em Ferramentas; `Opcao.reabrir` marca o que só vale ao reabrir (hoje `prioridade_abertura` e `modo_exibicao`; as outras são lidas na hora pelo código), e ao fechar as configurações com uma dessas mudada a janela oferece reiniciar (`_oferecer_reinicio`).
- Exclusões no celular: `_avisar_apagada_no_celular` junta conversas e mensagens apagadas no celular num aviso só, 1,5 s depois da última (`texto_apagadas_no_celular`). Antes, uma frase por exclusão, e ao abrir a fila trazia todas.

- Apagar muitas mensagens (relato do responsável, logs de 04/11/2026, 2026.11.03.0 portátil: 1517 mensagens de um canal do Telegram, janela sem responder de 14:02 até ser fechada à força às 14:06). O `falha-nativa.log` pegou a thread da janela em `_apagar_varias_mensagens` → `_remover_mensagem_local` → `_tirar_da_memoria` → `_preencher_mensagens`: uma transação e um redesenho da lista inteira por mensagem (quadrático), e uma thread por mensagem para a conta. Agora `limpeza.apagar_mensagens` (os arquivos uma a um, o banco numa transação), um `_tirar_da_memoria` só e uma thread `_apagar_lote_na_conta` com o novo `Provedor.apagar_lote` (uma por vez; no Telegram um `delete_messages` por conversa com todos os ids; no WhatsApp as "para todos" uma a uma e o resto pela fila com pausas de `apagar_varias_mensagens`). Um aviso só no fim, com quantas a conta recusou. `_tirar_da_memoria` só refaz a conversa aberta se ela perdeu mensagem, e `_apagar_expiradas` também usa o lote. Só testes automáticos.
- Desinstalar sem deixar nada (pedido do responsável, 06/11/2026: depois de desinstalar, achou `Programs\Aurora Social` e `%APPDATA%\Aurora Social`; aqui também continuavam a entrada em Aplicativos instalados e os dois atalhos, ou seja, a 2026.11.03.0 nem chegou a tirar o que tira antes de fechar, e nada foi gravado no log). `desinstalar` agora tira também as sobras de atualização (`.atualizacao`, `.antiga`, `.nova`, `.nao-atualizou`), a pasta `Aurora Social-instalador` e a antiga `%TEMP%\Aurora Social-fotos`. As fotos de grupo passaram para `temp\fotos` dentro da pasta de dados (`grupo.pasta_das_fotos`), que já é limpa ao abrir e ao fechar. `--desinstalar` agora grava no log cada passo e o erro, se houver, e solta o arquivo de log no fim para a pasta de dados poder sair. Fora do que o Aurora Social apaga: `C:\logs` (pasta da depuração, que a pessoa já usa para outros logs) e os backups que a pessoa salvou.

- Janela "Não respondendo" (relato do Ailton, logs de 03/11/2026, 2026.11.01.0 a 2026.11.03.0, Windows 10, banco abrindo em 5 a 8 s). Nas aberturas das 15:45 e das 18:44, a janela não registrou mais nada depois de `_apagar_expiradas`, enquanto o WhatsApp seguia guardando: 521 mensagens ao vivo em 13 min, nenhuma "mensagem nova" da janela, e "Node handling took 8.39s" no whatsmeow. Quatro sessões do dia terminaram sem fechar normalmente, a última linha logo antes da abertura seguinte (ele fechava à força). A fila ao abrir trazia 1733 itens (856 mensagens, 533 recibos). Causa: cada `MensagemNova` chamava `_ordenar` + `_preencher_conversas`, e cada recibo "lida em outro aparelho" (`_ao_recibo`, `_ao_marcar_lida`) publicava `ConversasAtualizadas`, que refaz tudo (`_juntar_conversas`, com 2 consultas ao banco por conversa). E `_ordenar` chamava `_topicos_de` para cada conversa, percorrendo todas: quadrático (aqui, 0,13 s com 1000 conversas e 1,1 s com 3000, por mensagem; no computador dele, mais). Agora a soma dos tópicos é feita numa passada (0,0003 s com 3000), e `_refazer_lista_logo` / `_ev_conversas` juntam as rajadas: se a lista foi refeita há menos de `INTERVALO_DA_LISTA` (0,5 s), uma vez só, por `CallLater`, e de `ConversasAtualizadas` fica só o último de cada conta. Uma conversa que chega por mensagem durante a espera (`_novas_na_espera`) não é tirada pelo aviso adiado, que é mais velho que ela. Um evento sozinho continua valendo na hora. Nos testes o intervalo é 0 (`conftest._lista_sem_espera`), menos nos testes da rajada. Só testes automáticos; o número de conversas dele não aparece no log.

- Desinstalar pelo menu (relato do responsável, 05/11/2026: ficaram o atalho da área de trabalho, a pasta de dados e o processo `Aurora Social.exe`, que impedia apagar a pasta à mão). Causa principal: `_desinstalar` chamava `self.Close()` sem `_saindo`, e com `segundo_plano` ligado (era o caso) `_ao_fechar` vetava e escondia na bandeja. Agora termina com `_depois_dos_modais(self._sair)`. Também: (1) o menu nunca perguntava se apaga os dados (`apagar_dados=False` fixo); agora os dois caminhos usam `interface.instalacao.perguntar_apagar_dados` (Sim, Não, Cancelar); (2) o processo que apaga depois (`nucleo.instalacao._apagar_depois`) herdava a pasta atual do programa (o atalho põe a pasta do programa como pasta de trabalho), e a pasta atual de um processo não pode ser apagada; agora roda em `%SystemRoot%`, tenta por 2 minutos e apaga também a pasta de dados e os atalhos que estavam em uso; (3) `desinstalar` tira a entrada de abrir com o Windows, se for desta instalação, e registra no log os atalhos que não conseguiu apagar; (4) `--desinstalar` com outro Aurora Social aberto (`SingleInstanceChecker`) pede para fechá-lo antes. O atalho da área de trabalho que ficou (no OneDrive, "Área de Trabalho"): `_caminhos_dos_atalhos` dá o caminho certo neste computador, e o log não mostra a desinstalação, então a causa desse atalho não foi achada; com a mudança, uma falha fica no log e é tentada de novo depois que o programa fechar. Só testes automáticos.
- Reiniciar depois de restaurar o backup (mesmo relato: abriu sem o backup, foi preciso fechar e abrir de novo). `_reiniciar` e `_abrir_depois` tinham o mesmo `Close()` sem `_saindo`: o programa ia para a bandeja, a abertura nova (4 s depois, por `ping`) o achava aberto, pedia que mostrasse a janela e saía. Agora os dois usam `_fechar_e_abrir`, que fecha de verdade, depois dos modais, e abre o programa com `--esperar-pid <pid>`; no começo de `main`, `esperar_processo` espera esse processo terminar (até 60 s) antes da conferência de instância única. O argumento não é repassado num reinício seguinte. Só testes automáticos.

## 2026.11.03.0

- Telegram, envio que falha por erro dos servidores (relato do Valmir, 2026.11.02.0): uma nota de voz num canal deu seis vezes `InterdcCallErrorError` (DC 4, "Telegram is having internal issues") e o Telethon desistiu com um `ValueError` genérico, que virou "erro do Telegram (ValueError)". O cliente agora é criado com `raise_last_call_error=True` (vem o erro real) e `_motivo` explica `ServerError` (e o `ValueError` "unsuccessful", por garantia) como falha nos servidores do Telegram, para tentar de novo depois. E a gravação não se perde mais: `_enviar_anexo` guarda em `_anexos_locais` o anexo, a legenda, a resposta e as menções de cada envio local; na falha, o aviso aponta "Tentar enviar de novo", primeiro item do menu de contexto da mensagem que falhou (`_reenviar`), que manda o mesmo arquivo pelo mesmo caminho e volta a "enviando". Confirmado o envio, `_tirar_local` esquece o anexo. Sem o arquivo (apagado, ou temporário limpo na abertura seguinte) ou sem conexão, avisa. Só testes automáticos.

- **Modo visual escondido nesta versão** (decisão do responsável, 03/11/2026: falta o retorno de quem enxerga). `aparencia.MODO_VISUAL_DISPONIVEL = False` faz `modo()` devolver sempre o modo para leitor de tela, e `OPCAO_MODO_EXIBICAO` fica fora de `OPCOES` (só entra com a chave ligada). O código da lista visual continua no projeto e testado com a chave ligada. Na prática, desta versão sai só o tamanho da letra.
- Aparência (pedido do responsável: o visual para quem enxerga). Em Configurações, Interface (de início numa categoria Aparência, que ficou com uma opção só e foi desfeita), `tamanho_letra` (100 a 200%, aplicado na hora por `_aplicar_letra` a todos os controles da janela principal; no normal, ao abrir, nada é tocado) e `modo_exibicao` (automático, para leitor de tela ou visual). `nucleo/aparencia.py` decide o modo ao abrir: no automático, `SPI_GETSCREENREADER` (o NVDA liga esse aviso; conferido aqui). No modo visual, a lista de mensagens é `interface/lista_visual.py` (`wx.VListBox` com a mesma interface que a janela usa do `ListBox`): balões que quebram em linhas (`aparencia.quebrar_linhas`), os meus à direita em azul-claro, separador de dia (`rotulo_do_dia`), estado pequeno fora do texto (o item `estado` sai da linha e vai em `definir_info`), marcador de não lidas em amarelo-claro e seleção com borda. Não é lida por leitor de tela, por isso só existe no modo visual; no modo para leitor de tela a lista continua o `ListBox` (eventos medidos de novo: só o CREATE do item novo). Nos testes, `leitor_de_tela_ligado` é fixo em sim. Conferido em capturas da janela real com contas falsas, em 100% e 150%; teclado e mouse da lista visual não foram usados de verdade.

- Apagar no celular em limpezas grandes (relato do Valderi, 2026.11.02.0: não refletia no celular). O formato estava certo: o responsável testou pelo código e as mensagens de grupo, minhas e de outras pessoas (remetente LID), sumiram do celular alguns segundos depois. O defeito era o `429 rate-overlimit`: a rodada de `apagar_pendente` parava ali ("91 de 212 enviadas") e o resto só ia na abertura seguinte ou em outra limpeza. Agora `_apagar_com_calma` espera `ESPERA_NO_LIMITE` (60 s) e continua, até `VEZES_NO_LIMITE` (10) esperas por rodada; o aviso final diz quantas faltam. O 429 vinha depois de enviar ("after sending update"), então repetir não faz mal. O log passou a dizer a forma de cada exclusão, sem números (`forma_da_exclusao`), e se o aviso que volta foi do Aurora Social ou de outro aparelho, também com "manter aqui" ligado. Corrigido à parte: `_id_da_conversa` perguntava o número de um LID até para grupos e gravava "sem número para um endereço LID" a cada exclusão.

- Falso aviso de queda (logs do Valderi, 2026.11.02.0, quatro "a vez anterior terminou sem fechar normalmente" em 30 min): eram aberturas pelo atalho com o Aurora Social já aberto, que só pedem à outra que mostre a janela e saem. A marca `sessao-aberta` era conferida e regravada antes de `IsAnotherRunning`, então a segunda abertura achava a marca da que estava viva. `abrir_marca` agora roda só depois de saber que é a única aberta (também não sobra marca quando a tela de boas-vindas não é seguida). O processo original continuou rodando em todos os casos; os "Windows fatal exception" do `falha-nativa.log` são exceções COM de primeira chance (0x8001010D, 0x80010108, 0x80010012) que o `faulthandler` registra mesmo quando tratadas.

- Mencionar todos do grupo no WhatsApp (pergunta de usuário: "@todos" e "@all" só abriam a escolha de um membro). `nucleo/mencoes.py` ganha `TODOS`, `membro_todos`, `menciona_todos` e `com_todos_minusculo`; `_escolher_mencao` põe "Todos do grupo, @all" no topo quando o provedor tem `MENCIONA_TODOS` (só WhatsApp). Ao enviar, `_todos_no_texto` (grupo `@g.us` com "@all" sozinho) liga `ContextInfo.nonJIDMentions = 1` no texto, na resposta e na legenda de mídia, que é o `mentionAll` do Baileys (fonte: projetos que usam o Baileys 7 e a documentação da Z-API; o texto precisa ter "@all"). Em grupo com mais de 32 membros, o WhatsApp só aceita de administradores. Recebida, "@all" no texto conta como `citou_voce` (pelo texto, sem ler o campo). Confirmado pelo responsável: no celular, a menção chega destacada e aparece como "@todos". Depois disso: "@todos" digitado também vale (`_TODOS` aceita os dois e `todos_para_enviar` manda "@all"), o item escreve "@todos", e `texto_visivel` (em `conteudo`) mostra "@all" como "@todos" nos grupos do WhatsApp, sem mudar o texto guardado.

- Leitor de tela relia a mensagem em foco a cada mensagem nova na conversa aberta (relato do responsável, com NVDA). Causa: com a conversa cheia (mais que `mensagens_por_vez`), `_mesclar` cortava o cache no limite, a mensagem nova tirava a mais antiga do começo, o caminho "só acrescenta no fim" de `_preencher_mensagens` deixava de valer e a lista era refeita com `Set` + `SetSelection`, que dispara FOCUS no item. Reproduzido com a janela real e contas falsas, registrando os WinEvents: antes, FOCUS a cada mensagem; depois, só o CREATE do item novo. Agora, na conversa aberta, `_mesclar` não descarta do começo o que já está na lista (a lista cresce enquanto a conversa está aberta). Teste `test_conversa_cheia_mensagem_nova_nao_refaz_a_lista`. Não ouvido com o NVDA.

## 2026.11.02.0

- Backup com conversas sem contas (relato de usuária: restaurou, disse que deu certo e a lista ficou vazia, porque a janela só carrega conversas de contas da configuração): `DialogoBackup` e `_restaurar_backup` avisam antes, e `conversas_sem_conta` confere o banco em espera e acrescenta o aviso ao fim. Não recupera backup já feito sem as contas. Só testes automáticos.

- Apagar também no celular em todas as limpezas (pedido do responsável): limpar a conversa de grupo pergunta e manda `clearChat` (formato do Baileys, sem teste real); sair do grupo e apagar pode mandar `deleteChat`; a janela de limpeza tem a caixa, só para mensagens, e `apagar_varias_mensagens` envia pela tabela `apagar_pendente`, com pausa, retomando na abertura. `_lembrar_celular` pede para abrir o WhatsApp no celular antes de conversas e limpezas; em mensagem avulsa o aviso vai na pergunta. Mídia baixada e temporárias vencidas seguem só aqui, e o Telegram não entrou. Só testes automáticos.

- Apagar no celular (relato de usuário: `409 conflict` e `mismatching LTHash` em `regular_high`, depois de várias falhas no mesmo segundo): `_mandar_estado` serializa os avisos de estado, porque `SendAppState` não trava e cada exclusão tinha sua thread. Com a coleção fora de sincronia, não repete envios nem pedidos; `deleteMessageForMe` vai para a tabela `apagar_pendente` (`APAGAR_PENDENTE`) e sai sozinho em `_colecao_voltou` ou na abertura seguinte. Que a concorrência quebre o `LTHash` é hipótese; não conserta cópia já quebrada se o celular não responder. Só testes automáticos.

- Dados da mensagem (relato do responsável): `Tipo:` dizia "mensagem sem suporte ainda" em localização, enquete, contato, convite, evento e produto, que `conteudo` já descreve. `nome_do_tipo` usa o começo do texto; o aviso fica para o não reconhecido.

- Localização em tempo real (pedido do responsável). WhatsApp: em dois testes com a pessoa em trânsito não chegou nenhuma atualização, nem nos pacotes crus (`whatsmeow/diagnostico_pacotes.go`, ligado por `AURORA_SOCIAL_PACOTES`); o texto agora avisa que é o ponto inicial (`AVISO_PONTO_INICIAL`), e `_registrar_localizacao_ao_vivo` segue no log, sem coordenadas. Telegram: botão `ver_localizacao` no lugar do link, com a posição em `acoes`; a edição vira motivo `localizacao`, sem marca de editada e sem aviso, e `DialogoLocalizacao` fala distância e rumo (`Acompanhamento`, a partir de `MOVIMENTO_MINIMO_M`). O movimento no Telegram não foi visto com um compartilhamento real; só testes automáticos.

- Telegram, falha ao entrar (relato de usuário: telefone e nome no lugar de api id e api hash, em cópia antiga sem credenciais embutidas): `credenciais_validas` exige api id de 32 bits e api hash de 32 dígitos hexadecimais, e credencial errada já salva volta a ser pedida. Falha antes de a conta ficar pronta agora desconecta o cliente, que antes reconectava para sempre, e marca `DESCONECTADA`; erro inesperado vira aviso grave. Só testes automáticos, mais o `struct.error` reproduzido com Telethon real.

- Chamada antiga não toca ao abrir (relato de usuário): `_ao_chamada` marca como velha a oferta com mais de `OFERTA_VELHA_S` (60 s) antes do fim da fila offline (`_fila_entregue`); a janela consulta `oferta_velha` e não abre nem desliga, e a linha fica "encerrada" até o fim vindo da fila, sem aviso. Depois da fila a data não conta, para um relógio errado não calar chamadas. Causa deduzida do código, sem log do caso; só testes automáticos.

- `richResponseMessage` (resposta da Meta AI) vira texto: `_texto_da_meta_ai` lê `unifiedResponse.data` (JSON, formato do pacote `richresponse` da whatsmeow) e, sem texto, as `submessages`; ilegível segue como "tipo do WhatsApp". Sem amostra real: testado com dados montados.

- `callLogMesssage` vira linha na conversa (`chamadas.texto_do_registro`). Só testes automáticos.

- Opção `digitar_na_lista` removida (pedido do responsável): agora `digitar` dentro de `lista_conversas` e `lista_mensagens`, com `wx.Choice` em `DialogoListaConversas`. `Config._carregar` e `backup.opcoes_validas` levam o antigo `campo` às duas listas. Só testes automáticos; não verificado com leitor de tela.

- Busca das configurações cobre tudo (pedido do responsável): `buscar_opcoes` olha também grupo e escolhas; `ModeloConfiguracoes.destinos_da_busca` acha o que fica fora de `OPCOES` (listas, sons, atalhos, privacidade, código, IA) e `_ir_para` leva ao item. Mais de `LIMITE_ATALHOS_NA_BUSCA` funções viram um botão só. Janela real montada sem mostrar, em script; não vista com leitor de tela.

- Programa preso sem janela ao atualizar com diálogo aberto (visto em logs de usuário; reproduzido com wx real): destruir a janela com um modal aberto deixa o `MainLoop` preso, e `ExitMainLoop` não resolve. `Janela._depois_dos_modais` cancela os modais antes de `Close`, `_ao_fechar` faz o mesmo por qualquer caminho, e `vigiar_o_fim` (`__main__`) encerra o processo 30 s depois de a janela fechar. O script da atualização grava `<pasta>.nao-atualizou` ao desistir, e a abertura seguinte avisa.

- Mencionar no status (sugestão de usuário): `StatusComMencoes` na DLL (`fontes/chamadas/status_mencao.go`) e `SendRequestExtra.StatusRecipients` no whatsmeow local; botão em Novo status, até 5 pessoas (`LIMITE_MENCOES`). Formato tirado de forks do Baileys, não de documentação; sem teste real.

- Status do WhatsApp (sugestão de usuário): voz em Novo status (`publicar_status.validar(voz=)`, `Janela._gravar_voz_do_status`, limite `SEGUNDOS_VOZ_NO_STATUS`) e `recompartilhar_status`, com `statusAttributions` RESHARE e `statusAttributionType` RESHARED_FROM_POST no `ContextInfo`. Só testes automáticos: não se sabe como o celular de quem vê mostra a voz e a marca.

- Sons por tipo de conversa (pedido do responsável): eventos `nova_pessoal`, `nova_canal` e `nova_comunidade` (`EVENTOS_QUE_SEGUEM`), com som próprio nos pacotes da casa (`gerar_sons.py`, só os novos gerados) e bip próprio no Padrão; em pacote personalizado sem arquivo, herdam `nova` e `nova_grupo`. `migrar_tipos_de_conversa` mantém sem som quem tinha o evento de origem desligado. `Conversa.comunidade` (coluna nova) vem de `GroupParent` e `GroupLinkedParent` ao conferir os grupos. Som próprio: `sons_de_conversa` e `sons/conversas`, `DialogoSomDaConversa` nos detalhes. Só testes automáticos e janela montada por script; sem teste ao vivo.

## 2026.11.01.0

- Título da janela (pedido do responsável): sem conversa aberta e sem atividade em andamento, mostra entre parênteses o total de conversas não lidas, como `Aurora Social (3)`, as mesmas do filtro Não lidas (fora arquivadas, trancadas e status), em todas as contas.

- Salvar o conteúdo da conversa (pedido do responsável): avisa logo que está preparando, em vez de ficar em silêncio com a janela parada enquanto lê uma conversa grande; a leitura saiu da tela. Pedir de novo durante o preparo informa o andamento, sem abrir outro salvamento, e o título da janela mostra o preparo enquanto ele dura.

- Marcar todas no modo de seleção (pedido do responsável): primeiro item do menu de contexto e Ctrl+A, nas conversas e nas mensagens. Vale para o que a lista mostra.

- Navegar entre menções e respostas (sugestão de usuário): `ir_citacao_proxima` e `ir_citacao_anterior` em Ir para, sem tecla de fábrica. `Banco.mensagens_que_citam` procura na hora a marca, as menções guardadas e as respostas a mensagens minhas, então vale para o histórico sem migrar nada. No WhatsApp, as menções só são reconhecidas com a conta conectada.

- Opção `manter_apagadas_no_celular` (Privacidade, desmarcada; pedido do responsável): os avisos de mensagem e conversa apagadas no WhatsApp do celular são ignorados, e a mensagem minha apagada para todos fica marcada como apagada pelo autor. Só vale para o WhatsApp. Sem teste real.

- Formulário `site/relatar.html` removido (pedido do responsável): os relatos vêm só de Ajuda, Feedback, e a página do projeto aponta para lá e para o GitHub. O Worker continua, porque a janela de Feedback o usa.

- Home e busca de mensagens que faltam com a sessão quebrada (relato de usuário; sem teste real): o celular não decifrava o pedido e pedia reenvio, mas o whatsmeow não reenvia mensagens `peer`. Patch `whatsmeow-reenvio-peer.diff` na DLL faz o reenvio. Se mesmo assim não houver resposta, `TEXTO_SESSAO_COM_DEFEITO` orienta o novo pareamento, no lugar de mandar abrir o WhatsApp.

- Verificar um arquivo na página do projeto (pedido do responsável): o navegador calcula o SHA-256 do arquivo escolhido e compara com os das notas das Releases. As notas passam a trazer também o hash do instalador e do `Aurora Social.exe` da pasta; o do zip já estava em todas, então zips antigos são reconhecidos. Publica quando a `main` muda. As notas das 18 Releases já publicadas ganharam o hash do instalador (cópia das notas antigas em `Backup/notas-das-releases-antes-dos-hashes`); o do `Aurora Social.exe` da pasta só existe da próxima em diante.

- Cópias oficiais (pedido do responsável): `nucleo/copia_oficial.py` compara os arquivos em uso com `Aurora Social.conferencia.txt`, novo arquivo de cada Release (hash de cada arquivo do programa e do instalador), gerado por `empacotar.py`. Sobre mostra o resultado; cópia diferente ou de versão não publicada recebe alerta ao abrir e não busca atualizações, e o instalador alerta na tela de boas-vindas. Pelo código-fonte não há alerta nem atualização. Aviso de responsabilidade em Sobre, boas-vindas, guia, README, notas da Release e página.

- Quantas mensagens por vez agora é opção geral (pedido do responsável): `mensagens_por_vez` (Mensagens, 50 a 5000, padrão 100) no lugar do botão nos detalhes da conversa. A tabela `mensagens_por_vez` sai do banco, e os valores por conversa se perdem.
- Mídia expirada do WhatsApp pedida ao celular (pedido do responsável; sem teste real ainda): DLL com `MediaRetryStart/Wait/Cancel` (`fontes\chamadas\media_retry.go`, cópia em `docs/neonize/chamadas-media_retry.go`), sobre `SendMediaRetryReceipt` do whatsmeow. Em `baixar_arquivo`, status 403, 404 ou 410 faz o pedido, espera até 45 s, guarda o caminho novo na ficha e baixa de novo; sem resposta, `CelularSemResposta`. No lote, `GerenteMidias` espera e tenta de novo a cada 20 s, até 30 minutos, com aviso uma vez: confirmado em log que a pausa anterior de 5 minutos fazia cerca de 3900 mídias falharem em menos de um minuto. O resumo separa "fora do celular" de "sem resposta".
- Atalho para cada tipo de conversa (pedido do responsável): submenu Ir para, Tipo de conversa, com um item `tipo_<valor>` por entrada de `FILTROS_TIPO`, sem tecla de fábrica. `Janela._ir_para_tipo` escolhe o tipo, leva o foco à lista e fala o resumo; Trancadas escondidas continuam exigindo o código.
- Conversa fixada no Telegram ia para Arquivadas (relato do responsável: Mensagens salvas e um robô, que não estavam arquivados; correção confirmada por ele no programa real): `_atualizar_conversas` marcava como arquivada tudo que vinha da busca `folder=1`, e a segunda busca sobrescrevia a primeira. Agora vale o `folder_id` da própria conversa, e cada conversa entra uma vez só.
- Conversa fixada ficava em Arquivadas e fora de Fixadas (relato do responsável): `passa_filtro` tirava toda arquivada antes de olhar `fixadas`, e fixar não mexia no arquivamento. Agora `Janela._aplicar_fixar` (conversa e seleção) desarquiva ao fixar, também na conta, e o tipo Fixadas mostra as que já estão fixadas e arquivadas. Desafixar e arquivar seguem como antes.

## 2026.10.31.1

- Emoji na janela Novo status (pedido do responsável): botão "Inserir emoji" e a tecla de `inserir_emoji`, personalizada ou não, por `EVT_CHAR_HOOK`, porque a aceleradora da janela principal não chega ao diálogo. **Sem teste com leitor de tela.**
- Avisos de entrada e saída de membros no Telegram (grupo Tiro certo abria vazio com não lidas, porque só tinha esses avisos, que `converter` descartava; confirmado no celular pelo responsável): `m.AVISO_MEMBROS`, `telegram.aviso_de_membros`, ao vivo por `ChatAction` e opção `mostrar_avisos_de_membros` (Mensagens, ligada). Sem som nem fala; ocultos, saem da lista e da prévia e descontam a não lida que chega ao vivo. Os demais avisos de serviço seguem descartados. **Não visto com um grupo real.**
- Mensagens por conversa (relato do Fabiano, WhatsApp com 1200 configuradas; reproduzido): a opção `mensagens_por_conversa` era só teto, porque `_abrir_conversa` lia no máximo `LIMITE_CACHE` (100) e pedia ao serviço só o que cobria as não lidas. Pedido do responsável: opção removida; `Banco.por_vez` (tabela `mensagens_por_vez`, padrão 100, de 50 a 5000) e botão "Mensagens por vez" nos detalhes. Home na primeira da lista (`Janela._mais_antigas`) lê mais do banco e, acabando, chama `buscar_mais_antigas`: Telegram por `offset_id`; WhatsApp com uma rodada de `request_history_sync` a partir da mais antiga (até 50) e o aviso para abrir o celular. Resposta em `ev.MaisAntigas`. **Busca no celular e no Telegram sem teste real.**
- Feedback dentro do programa (pedido do responsável): `interface/relato.py` e `nucleo/relatos.py` no lugar de abrir `relatar.html`. Tipo, nome, contato, descrição, quando; "Enviar com os logs" anexa `falha-nativa.log`, `aurora_social.log` e `aurora_social.log.1` até 4,8 MB, guardando o fim de cada um, e a descrição fica opcional; o clique é a autorização, e a janela explica o que os logs têm. Versão automática; nome e contato lembrados depois de enviar (`relato_nome`, `relato_contato`). O Worker aceita pedido sem `Origin` com `User-Agent` `Aurora Social/`, o que não é autenticação; o limite de 8 por dia e por endereço continua. A página segue no ar. **Sem teste com leitor de tela.**
- Guia de uso no formato do outro programa do responsável (pedido dele): `ajuda/guia.txt` com "# Assunto" no lugar de `guia.html`, `paginas.ler_assuntos` e `interface/guia.py` (lista de assuntos, texto somente leitura, Fechar). F1 e o botão da tela de boas-vindas abrem a janela; o instalador não cria mais a pasta temporária do guia. Novidades continuam em HTML, porque o `publicar.py` monta as notas delas. Texto reorganizado em 56 assuntos curtos, com "Ctrl+" no lugar de "Control", atualização descrita como ela é hoje (o programa se atualiza sozinho), sem citar outros programas, e NVDA só como "testado com". Testes conferem assuntos, marcas e se os atalhos da lista existem no menu. **Sem teste ao vivo com leitor de tela.**
- Estimativa de alcance (pedido do responsável): a consulta de versão baixa, uma vez por dia em cada cópia empacotada, o `consulta.txt` da última Release (`atualizacao.baixar_arquivo_do_dia`, chave `atualizacao_dia`). O `publicar.py` inclui o arquivo. Sem identificador, sem servidor próprio e sem interface; o `download_count` dele, dividido pelos dias desde o lançamento, dá as cópias ativas por dia, como mínimo. Só conta as cópias que já estão nesta versão ou em outra mais nova. Explicado no guia, em "Segurança e privacidade". **Sem teste ao vivo.**
- Certificado validado pelo Windows nas atualizações (relato de usuário em 30/10: "antivírus ou data" ao verificar, e o instalador baixou normal pelo navegador; causa dele não vista): `atualizacao.abrir_url` usa `truststore.SSLContext` na consulta, no plano B, no arquivo do dia e no download do `atualizador`. A validação do Python só enxerga as raízes já guardadas no Windows, sem disparar a busca de uma raiz ausente (hipótese para o caso). Sem a biblioteca, cai na validação do Python. Só o caminho de atualização muda; provedores de IA e prévias seguem como estavam. A mensagem de erro de certificado agora indica baixar o instalador pelo navegador, também no download. Quem atualiza para esta versão ainda usa a validação antiga. **Erro não reproduzido aqui.**
- Janela de erro da atualização com botão (pedido do responsável): `Janela._erro_de_atualizacao` e `interface/atualizacao.erro_quer_a_pagina`, com "Abrir a página de download" (`atualizacao.URL_ULTIMA`) e Fechar, em qualquer falha manual de consulta ou de download; cancelar não mostra janela. Busca automática continua sem reclamar. **Sem teste com leitor de tela.**

## 2026.10.31.0

- Corrigido (relato do Nuno, causa dele não confirmada): `CREATE_NO_WINDOW` com `DETACHED_PROCESS` não esconde nada, e a espera por `ping 127.0.0.1` do atualizador, de `_reiniciar` e de `_abrir_depois` abria janela visível, anunciada pelo leitor de tela. Reproduzido com as mesmas bandeiras (janela "ping -n 2 127.0.0.1"); só `CREATE_NO_WINDOW` não abre nenhuma. Quem atualiza para esta versão ainda usa o script antigo; vale da seguinte em diante. Não resolve o que prenderia a pasta na troca, se for o caso.
- Silenciar participante (pedido do responsável): `nucleo/silenciados.py` (`participantes_silenciados` no config, vai no backup), `Janela._silenciado` com os endereços da pessoa (`formas_do_endereco`, telefone e LID), `_mensagens_atuais` filtrado, então lista, seleção, marcadas e resumo de IA ficam sem elas; sem som, fala, IA automática nem prévia na lista de conversas; contador de não lidas desconta o que chega ao vivo. Reação de quem foi silenciado à minha mensagem ainda avisa. Busca, mídias dos detalhes e conversa salva continuam com as mensagens. **Sem teste ao vivo.**
- Mensagens fixadas (pedido do responsável): `fixar_mensagem` nos dois provedores (`pinInChatMessage` com `messageAddOnDurationInSecs` e até 3 por conversa, como o celular; `pin_message`/`unpin_message`), extras `fixada`, `fixada_ate` e `fixada_em`, `modelos.fixada_agora`, marca "(fixada)", `_fixar_mensagem`, itens de menu e botão "Mensagens fixadas" nos detalhes. Recebidas: `_tratar_alteracao` e `_ao_fixar` (`UpdatePinned*`). No Telegram, `fixadas_no_servico` consulta a lista real, inclusive fixadas não guardadas, que não entram no banco para não mexer na busca de mensagens antigas. No WhatsApp, só vale o que chega dali em diante; fixações de antes do pareamento e do histórico não são lidas. **Sem teste ao vivo.**
- Opção `ocultar_telefone_sem_nome` (Mensagens, desligada; pedido de usuário): `modelos.nome_visivel` tira do autor, na lista de mensagens, na fala e na lista de conversas, o que for só telefone (`e_telefone`). "Participante final 1234" e "Desconhecido" ficam. Detalhes e conversas salvas mantêm o número.
- Botão "Iniciar chamada" depois de anexar (`_iniciar_chamada`, `dialogos.escolher_tipo_chamada`): áudio ou vídeo, Esc sai; sem vídeo na conta, o botão de vídeo não aparece. Grupo, conta sem chamadas ou chamada em andamento vão para `_ligar`, que explica.
- Download pedido de documento (`m.DOCUMENTO`) abre `dialogos.documento_baixado`: Abrir, Ver na pasta, Salvar, Fechar. Vale para Enter e Control B; downloads automáticos e em lote não abrem. Documento já baixado abre direto, como antes.
- Pasta dos arquivos salvos: `pasta_salvar` e `salvar_direto` (Mídias), `interface/salvar.py` e `nucleo/pasta_salvar.py`, usados em mídias, conversa em zip, logs, texto da IA e QR do convite. Backup fora. Direto, o nome é limpo (vem de quem enviou) e nada é sobrescrito; pasta inutilizável volta à janela. Novo `Opcao.pasta`.
- Corrigido: mudar "Como me chamar" não atualizava as prévias já guardadas da lista de conversas.

## 2026.10.30.0

- Opção `como_me_chamar` (pedido de usuários, trazido pelo responsável; Interface, texto, novo campo `Opcao.texto`): `modelos.meu_nome` no lugar de "Você" como autor na lista de mensagens, prévia e autor da lista de conversas, reações, votos, busca, cópia, visualizador e conversa salva. Reações e votos continuam guardados como `m.VOCE`, que é o marcador da própria pessoa, e só a exibição troca (`nome_a_mostrar`). Frases como "Você saiu do grupo" não mudam. A busca por autor aceita "você" e o nome escolhido. **Sem teste ao vivo.**
- Opção `falar_quantas_no_filtro` (pedido do responsável; ligada, grupo Conteúdo falado): desligada, `_ao_filtro_conta` e `_ao_filtro_tipo` não falam o filtro e a quantidade; eram os únicos que falavam. **Sem teste ao vivo.**
- Enviar contatos (pedido do responsável): `enviar_contatos` nos dois provedores (`contactMessage` para um e `contactsArrayMessage` para vários, com prazo de mensagem temporária; `InputMediaContact`, um por mensagem no Telegram), `nucleo/enviar_contatos.py`, `contatos.DialogoEnviarContatos` e item "Enviar contatos..." no menu Mensagem. A lista junta a agenda de todas as contas, só com telefone e sem repetir número; quem é digitado não entra na agenda. **Sem teste ao vivo.**
- Resumo com as mídias (pedido do responsável): `nucleo/resumo_midias.py` (`planejar`, `LoteDeResumo`) e `Janela._resumir_mensagens`, em "Resumir as mensagens não lidas" e "Resumir a conversa". Pergunta com três botões, permissão de envio uma vez só, barra com Cancelar, até 50 mídias, as mais novas; áudio, imagem e figurinha (vídeo e PDF seguem a pedido). `_linhas_da_conversa` agora leva a transcrição ou descrição inteira das mídias já processadas, inclusive em "Resumir só o texto". Mídia que falhar não impede o resumo, que avisa quantas ficaram de fora. Cancelar impede os pedidos que ainda esperavam a vez (`_ia_canceladas`). **Sem teste com provedor real.**
- Guia: como sair de "janela indisponível" sem fechar o programa (Alt Tab, Alt Esc, Windows T, Esc ou Alt F4, Windows D).
- Busca periódica de versão nova (pedido do responsável): opções `atualizacoes_periodicas` (ligada) e `atualizacoes_intervalo` (1, 6, 12 ou 24 horas; padrão 24), esta habilitada só com a primeira marcada, e ambas dependentes de `verificar_atualizacoes`, para quem desligou as consultas automáticas continuar sem nenhuma. `_agendar_busca_de_versao`: com chamada, outra janela aberta ou texto na caixa, tenta em 5 minutos. A mesma versão não reabre a janela na mesma sessão. Em segundo plano, fala e deixa a janela para a volta (`_versao_pendente`), o que vale também para a consulta ao abrir. **Sem teste ao vivo.**
- Corrigido (relato): salvar os logs deixava "janela indisponível". O seletor de arquivo tinha a janela principal como dona, com a de exportar aberta por cima; ao fechar, o Windows ativava a principal desabilitada e o foco se perdia. Reproduzido com janelas reais; agora a dona é a de exportar. O mesmo em Salvar no texto da inteligência artificial.
- Ajuda, "Exportar logs..." (pedido do responsável): `nucleo/exportar_logs.py` compacta a pasta de logs em `logs-exportados` (só o último zip fica guardado; fora de `temp`, que é apagada ao abrir e fechar), e `dialogos.mostrar_logs_exportados` oferece Fechar, Copiar e Salvar. Copiar põe o arquivo na área de transferência, e colar na caixa vira anexo pelo fluxo normal.
- Segundo plano voltava ao Alt+Tab (relato): `ortografia.Corretor` punha `argtypes` em `windll.ole32.CoCreateInstance`, que é dividido pelo programa todo; depois de usar a ortografia, `segundo_plano._adicionar_botao` dava `ctypes.ArgumentError` (visto no log) e a janela voltava ao normal. Cada um usa agora o próprio `ctypes.WinDLL("ole32")`. Também: a abertura com `--segundo-plano` minimizava sem sair do Alt+Tab.
- Enviar localização (pedido do responsável): `enviar_localizacao` nos dois provedores (`locationMessage` com prazo de mensagem temporária, `InputMediaGeoPoint`), item "Enviar a minha localização..." no menu Mensagem e `robos.enviar_localizacao`, que o botão de local dos robôs também usa. Ponto fixo, sem tempo real. **Sem teste ao vivo.**
- Biometria e localização (pedido do responsável): `nucleo/recursos_windows.py` chama `UserConsentVerifier` e `Geolocator` por um PowerShell sem janela, sem dependência nova. Na ponte, `web_app_biometry_*` e `web_app_check_location`, `web_app_request_location` e `web_app_open_location_settings`; o segredo que o robô guarda atrás da biometria fica cifrado por DPAPI em `webview\segredos-dos-robos.json`. Sem dispositivo, avisos "Não foi identificado nenhum dispositivo de biometria/localização neste computador". O botão de local do robô usa o localizador, com digitação como alternativa. Coordenadas não são guardadas nem registradas. Verificado neste notebook: Windows Hello disponível e posição obtida por Wi-Fi. **Sem teste em aplicativo real.**
- Robôs, o que tinha ficado de fora: `interface/robos.py` trata telefone (`InputMediaContact`), localização digitada (`InputMediaGeoPoint`), enquete, escolher conversa (`SendBotRequestedPeerRequest`), senha de duas etapas no botão (`compute_check`), busca inline (`GetInlineBotResults`, só por lista), jogo, login em site (`RequestUrlAuth`, `AcceptUrlAuth`), perfil e compra. Pagamento (`GetPaymentForm`, `SendStarsForm`, `SendPaymentForm`): confirmação com o valor, e no cartão uma segunda antes de cobrar, com o formulário do provedor na janela própria e `payment_form_submit`; se o vendedor pede nome, telefone, e-mail ou endereço, `DialogoDadosDePagamento` (preenchida com `saved_info`) e `ValidateRequestedInfoRequest`, com escolha da entrega. Na ponte: telefone, área de transferência, QR (`midia/qr.py`, de imagem ou câmera), pagamento, inline e confirmação ao fechar. `ReplyKeyboardHide` tira o teclado; o teclado de conversa fechada vem do banco; mídia trocada na edição atualiza e esquece o arquivo; barra na caixa vazia abre os comandos (opção `barra_abre_comandos`). **Nada disto foi testado com robô real, e nenhum pagamento foi feito.** QR testado com imagem gerada.
- Chamadas: a recusa de um aparelho manda `rejected_elsewhere` aos outros, menos em `busy` e `enc`. DLL recompilada. **Sem teste ao vivo.**
- Aplicativos de robô em janela própria (pedido do responsável, em vez do navegador): `interface/app_do_robo.py` (WebView2, botões nativos para principal, secundário, voltar e configurações) e `nucleo/ponte_web_app.py` (`TelegramWebviewProxy`, plataforma `tdesktop`). Dados em `webview` na pasta de dados, fora do que se leva ao instalar. **Testado com o script oficial do Telegram numa página local (botões e ida e volta da ponte); sem teste com robô real.** Ainda não: pagamento, compartilhar telefone, ler a área de transferência, QR, biometria.
- Links: `nucleo/links_externos.py` interpreta t.me, tg://, wa.me, api.whatsapp.com, whatsapp:// e convites; `dialogos.abrir_por_dentro` faz os links do programa passarem por ele. Sem conta conectada do serviço, dentro do programa o link vai para o navegador. Texto do link só preenche a caixa; robô com `start` e aplicativo vindo de fora pedem confirmação.
- `nucleo/protocolos.py`: o Aurora Social entra nas opções de abrir tg:// e whatsapp:// (Capabilities e RegisteredApplications em HKCU), sem trocar o dono atual. Opção `abrir_links_no_aurora_social`, ligada; `--link` na linha de comando; `nucleo/links_recebidos.py` passa o link para a abertura que já está rodando. **Sem teste no Windows de verdade: falta clicar num link.**
- Robôs do Telegram, botões e menu: `acoes_do_robo` transforma os botões em ações (`robo_texto`, `robo_callback`, `robo_copiar`, `robo_web`, `robo_indisponivel`); `responder_acao` no provedor (`GetBotCallbackAnswerRequest`, resposta como `Aviso`); `link_web_do_robo` (`RequestWebViewRequest`) abre aplicativos; `comandos_do_robo` passou a devolver dicionário com comandos, menu e privacidade; a janela de comandos junta tudo e o teclado da mensagem mais nova entre as 30 últimas da memória (`ReplyKeyboardHide` não é tratado: um teclado já escondido pelo robô ainda pode aparecer). `dados_do_contato` traz a descrição do robô como recado. `MAX_BOTOES_ACAO` de 12 para 30. **Sem teste ao vivo.**
- Telegram: `_ao_editada` (`events.MessageEdited`), que não existia. Mensagem editada por outros atualiza texto, links e botões e publica `MensagemAtualizada` "editada"; mudança só de reação ou visualização é ignorada. Mídia trocada na edição não é tratada. **Sem teste ao vivo.**
- Comandos de robô do Telegram: `comandos_do_robo` no provedor (`bot_info.commands`, por `GetFullUserRequest`, `GetFullChannelRequest` ou `GetFullChatRequest`; em grupo o comando leva `@robo`) e item "Comandos do robô..." no menu Conversa e no de contexto, para conversas do Telegram que não sejam canal. O `Conversa` não sabe se é robô, então o item aparece também em conversas com pessoas e responde que não há comandos. **Sem teste ao vivo.**
- Lista de conversas: item novo `autor` ("Autor da última mensagem (em grupos)") em `nucleo/lista_conversas.py`, com `autor_da_mensagem`. Em grupo, o trecho deixa de trazer "Ana: " na frente; o autor vira item próprio, então a linha passa de "Ana: texto" para "Ana, texto". Configuração salva sem o item: ele entra logo antes do trecho e segue o estado dele. Fora de grupo, o trecho continua com "Você: ".
- Chamada de saída do WhatsApp: quando um aparelho da outra pessoa atende, o Aurora Social manda um `<terminate reason="accepted_elsewhere">` para cada um dos outros aparelhos que receberam a oferta, para pararem de tocar (`dismissOtherDevices` no `engine.go` do meowcaller; diff em `docs/neonize/mc-whatsmeow-parar-outros-aparelhos.diff`). Quem manda parar é quem liga; antes o Aurora Social não mandava. Teste novo em `engine_dismiss_test.go`. **Sem teste ao vivo.** Não resolve o caso de quem liga pelo WhatsApp oficial, em que a parada depende do app dessa pessoa.

## 2026.10.29.0

- Banco de sessão do WhatsApp em WAL com espera de 30 s (`dsn_da_sessao` em `provedores/whatsapp.py`): a DLL monta `file:<nome>?_foreign_keys=on`, então o nome que damos ao `NewClient` leva `?_foreign_keys=on&_journal_mode=WAL&_busy_timeout=30000&_fim=` e o `_fim=` engole o trecho que a DLL acrescenta; sem recompilar a DLL. Motivo: dezenas de `database is locked` no pareamento de 25/10 (histórico chegando e mensagens sendo decifradas), com ligações falhando e mensagens não decifradas. Conferido com a DLL real: aparecem `-wal` e `-shm` ao abrir. O backup já usa a API de backup do SQLite e ignora `-wal`/`-shm`. **Não visto num pareamento real.**
- Gravação de mensagens com novas tentativas (`banco._com_tentativas`): se o SQLite disser "locked"/"busy" ao gravar, espera 0,5, 2 e 5 s e tenta de novo antes de desistir; a conexão do `aurora_social.db` passou a esperar até 30 s por trava (`timeout=30`). Quando a gravação de uma mensagem recebida falha de vez, o id sai de `_vistas` para que um reenvio não seja ignorado como "repetida". Motivo: em computador lento uma mensagem podia se perder (relato do Vanderlei, mensagens faltando). Testado só com testes automáticos.
- Localização (WhatsApp e Telegram): antes qualquer localização virava só a palavra "localização". Agora `nucleo/localizacao.descrever` monta o texto com o nome e o endereço do lugar, a legenda, as coordenadas e o link do mapa (`https://www.google.com/maps?q=lat,lon`); em tempo real aparece "localização em tempo real". WhatsApp: `locationMessage` (nome, endereço, comentário, `isLive`) e `liveLocationMessage` (legenda). Telegram: `geo`, `venue` (título e endereço) e `MessageMediaGeoLive`. Só o início da localização em tempo real aparece; as atualizações de posição não são acompanhadas. Enviar localização não existe. Testado só com testes automáticos;
- Desligamento do Windows (relato: o Aurora Social às vezes impede): três causas pelo código. (1) No aviso de consulta (`EVT_QUERY_END_SESSION`, vetável) o `wx` fechava a janela e, com "Continuar em segundo plano" ligado, `_ao_fechar` vetava para esconder na bandeja, o que recusa o desligamento. (2) Com chamada ativa abria a pergunta "Fechar mesmo?", que segura o Windows. (3) `parar_todos` esperava até 6 s por thread, por conta, na thread da janela. Agora `__main__.sessao_do_windows` marca `janela.marcar_windows_encerrando()` (vale 60 s) e não passa o aviso de consulta adiante; `_ao_fechar` com o Windows encerrando não esconde, não pergunta e para as contas numa thread esperando no máximo 2 s. Testado só com testes automáticos; a causa real do relato não foi confirmada (falta o `aurora_social.log` dele: procurar "o Windows está encerrando a sessão" e "fechando a janela").
- Busca de mensagens que faltam sem silêncio (relato: às vezes não diz nada, nem que achou nem que não): o aviso só saía quando o celular respondia, então celular desligado, sem a mensagem de referência ou resposta que falhasse na leitura deixavam tudo mudo. Agora `_pedir_historico` inicia um relógio de `ESPERA_DO_HISTORICO` (45 s) e, sem resposta, avisa "O celular não respondeu ao pedido de mensagens que faltam" (`_pedido_sem_resposta`); a resposta cancela o relógio; se a leitura da resposta quebrar, avisa "O celular respondeu, mas não consegui ler as mensagens"; uma parte atrasada da resposta com mensagens novas também avisa. O log de cada resposta agora traz quantas mensagens vieram no pacote, quantas já existiam e quantas não tinham conteúdo (base do diagnóstico do Vanderlei). Testado só com testes automáticos.
- Pareamento lento (log de 29/10): um pacote de histórico de 5000 mensagens levou 413 s para ser guardado, com milhares de linhas "sem nome verificado para uma menção". Causa: para cada @ de alguém sem nome, `_dados_mencao` consultava o WhatsApp (participantes do grupo e `get_user_info`) e o resultado sem nome não vai para o cache, então repetia a cada menção. `_enriquecer_mencoes(rede=False)` agora é usado em `guardar_historico` e no histórico sob demanda: o histórico só usa agenda, apelidos, participantes já conhecidos e mensagens guardadas. Ao vivo nada muda. Efeito colateral: menção sem nome no histórico fica com o telefone até a pessoa aparecer.
- Ajuda: nota no guia (WhatsApp) sobre a limitação do WhatsApp Business: o aplicativo entrega a aparelhos pareados só uma parte do histórico, muitas vezes a última mensagem de cada conversa, e não responde ao pedido de mensagens que faltam. Visto em 29/10 com o mesmo iPhone: a conta do WhatsApp comum trouxe tudo (57 mil mensagens numa conversa) e a do Business trouxe 147 mensagens em 4 conversas, também no WhatsApp Web oficial.
- Baixar as mídias que faltam, por conversa (pedido): botão "Baixar as mídias que faltam..." nos detalhes de pessoa, grupo e canal (WhatsApp e Telegram). `GerenteMidias.faltantes` acha as mídias baixáveis que não estão no computador (sem as limpadas), da mais nova para a mais antiga; `baixar_lote` as enfileira (as 2 threads de sempre, `automatica=True` para não abrir aviso por mídia) e o `Lote` conta baixadas, indisponíveis e canceladas, avisando o progresso e o fim. A janela explica antes (algumas podem não estar mais disponíveis nos servidores), mostra a barra com Cancelar e fecha com o resumo ("Baixei N. M não estão mais disponíveis..."), refazendo os detalhes. Não aplica o limite de tamanho do download automático. Só testes automáticos; não visto com mídias reais.
- Nome de conversa só com o telefone, completado nos detalhes (pedido): ao abrir os detalhes de uma conversa privada do WhatsApp cujo nome é só o número (ou "Contato sem nome"), `completar_nome` procura na rede, nesta ordem, o cadastro de contatos e a agenda, o nome de perfil visto nas mensagens guardadas e o nome verificado de empresa (`get_user_info`) e, por último, o nome da pessoa nas listas de participantes dos grupos (`get_joined_groups`); se achar, grava na conversa, publica `ConversasAtualizadas` (a lista se atualiza) e a janela fala "Nome encontrado: ...". No máximo uma busca por conversa a cada 10 minutos; o Telegram não precisa (sempre tem nome). O WhatsApp não tem consulta direta do nome de perfil de qualquer número: só aparece o que o celular, as mensagens ou os grupos já informam. Só testes automáticos; não visto com uma conversa real.
- Recado do contato nos detalhes (relato: não aparece): o código lê `UserInfo.Status` de `get_user_info` e a janela já o mostrava quando vinha; nunca foi visto ao vivo e não há erro no log, então o provável é o WhatsApp devolver o recado vazio. Agora `dados_do_contato` registra no log `recado do contato: N caracteres, foto sim/não` (ou que o WhatsApp não devolveu a pessoa) e a janela diz "Recado: o WhatsApp não informou (a pessoa não tem recado ou só o mostra a quem ela escolhe)" quando a consulta funcionou e veio vazia. Achado no primeiro relato real (29/10): a linha "Recado:" aparecia vazia, então o WhatsApp devolve um recado feito só de espaços ou caracteres invisíveis; `recado_visivel` trata isso como vazio (inclusive o braille em branco e similares) e o log traz as categorias Unicode dos caracteres.
- Queda ao abrir (relato do Lucas, 29/10, versão 28.0 empacotada): o `falha-nativa.log` mostra `panic: nil pointer dereference` em `main.GetContact` (`contact_store.go:94`), 4 vezes seguidas logo depois de "biblioteca do WhatsApp carregada". Reproduzido com a DLL do projeto: chamar `contact.get_contact` antes de a DLL registrar o cliente (o `clients[id]` do lado Go só existe depois do início do `connect`) derruba o processo inteiro, sem exceção em Python. Não achei qual chamada acontece tão cedo no Lucas, então a proteção é geral: `ProvedorWhatsApp._contatos()` só devolve o cadastro depois do primeiro aviso do WhatsApp (`_go_pronto`, marcado por `_vivo` em todos os avisos e no QR) e, antes disso, levanta um erro comum e grava no log uma vez `leitura de contatos antes de a DLL registrar o cliente (evitada)` com a pilha, para sabermos quem chamou. Vale para os 4 `get_contact` e o `get_all_contacts`. Efeito: antes do primeiro aviso os nomes saem do que já se sabe (agenda do Aurora Social, apelidos, telefone). Só testes automáticos.
- Gerenciar contas (log de um usuário, 28/10): `wxAssertionError: bad wxCheckListBox index` em `IsChecked` quando um aviso de marcação chegava depois de a conta ser excluída e a lista encolher; `_marcou` agora confere o tamanho real da lista. Nota sobre o `falha-nativa.log`: as linhas `Windows fatal exception: code 0x8001010d` e `0x80010108` (erros de chamada entre componentes do Windows, vistos com leitor de tela) são relatadas pelo `faulthandler` mas não derrubam o programa; só enchem o arquivo.
- Busca de mensagens que faltam agora varre o histórico para trás (pedido; o relato era mensagens de grupo faltando além das últimas 50): `buscar_mensagens_que_faltam` abre uma varredura por conversa (`_varreduras`) e cada rodada pede ~50 mensagens antes de uma âncora; a mais antiga da resposta (`_guardar_sob_demanda` devolve `(novas, resumo)`) vira a âncora da próxima, com `ESPERA_ENTRE_RODADAS` (1 s) entre elas. Para quando: o celular não devolve nada, a resposta repete a âncora, passou da mensagem mais antiga que já havia (`banco.data_mais_antiga`) sem achar nada novo, ou chegou a `RODADAS_MAXIMAS` (60, ~3000 mensagens; o aviso diz que parou no limite). Avisa só no fim ("Encontrei N mensagens que faltavam (conferi M mensagens do celular)") ou, se o celular parar de responder no meio, "Até aqui encontrei N". Uma varredura por conversa de cada vez. Só testes automáticos; não visto com um celular real.
- Busca sozinha de mensagens que faltam ao reconectar (pedido; comparando a cópia do usuário do grupo Aurora Social com o log do Vanderlei: com o programa fechado de 09:34 a 18:07 o grupo teve 59 mensagens e ele recebeu só as 21 de 16:02 em diante, porque o WhatsApp entrega só o final da fila offline): `_ao_receber` guarda por conversa a mais antiga mensagem entregue durante a sincronia (`_ancoras_da_sincronia`); em `_ao_fim_sincronia`, `_agendar_varreduras_automaticas` enfileira (até `LIMITE_AUTOMATICAS`=40, as de atividade mais recente primeiro) as conversas que têm mensagem guardada antes da âncora com folga de mais de 60 s (`banco.data_antes_de`), e `_seguir_automaticas` roda uma varredura por vez (`auto=True`), a partir dessa âncora, parando na primeira rodada sem nada novo (ou em `RODADAS_AUTOMATICAS`=20). Só avisa se achou ("Busca automática: encontrei N mensagens que faltavam em <conversa>"); falhas e falta de resposta ficam no log. Nova opção `varrer_ao_reconectar` (Configurações, Mensagens, ligada). Uma conversa sem nenhuma mensagem entregue na sincronia não dispara a busca. Só testes automáticos.
- Registro da fila offline do WhatsApp (para investigar mensagens que não chegam depois de o programa ficar fechado): o Aurora Social passou a assinar `OfflineSyncPreviewEv`, que o WhatsApp manda no começo de cada sincronia dizendo quantos itens estão na fila do aparelho, e grava `fila do WhatsApp para este aparelho: N itens (X mensagens, Y avisos, Z recibos, W mudanças do estado)`; no fim da sincronia o registro traz `N mensagens recebidas; o WhatsApp anunciou X e contou Y`. Com isso, qualquer log mostra se a fila já veio cortada do servidor (anunciou menos do que o esperado) ou se o programa deixou de guardar algo. Motivo: no grupo Aurora Social o Vanderlei (fechado de 09:34 a 18:07) recebeu 21 de 59 mensagens, com corte nítido às 16:00, enquanto a cópia do usuário recebeu 346 mensagens de 3h44 atrás; a causa do corte não está confirmada. Só testes automáticos.

## 2026.10.28.0

- Busca de emojis por sinônimos (pedido): `aurora_social/nucleo/emojis_cldr_pt.py` (115 KB, gerado por `ferramentas/gerar_emojis_cldr.py` a partir de `annotations/pt.xml` e `annotationsDerived/pt.xml` do CLDR, Unicode-3.0, aviso no cabeçalho e em `docs/licencas-de-terceiros.md`) dá palavras-chave a todos os 1923 emojis da lista ("kkk", "gargalhada", "aniversário"...). `Emoji` ganhou `palavras_nome` e `palavras_base`; `buscar` ordena por palavra inteira antes de prefixo ("oi" acha 👋 antes de "oito"), depois nome, apelidos/sinônimos a mão e só-CLDR, e o plural vale (`_abre`); `SINONIMOS` ganhou saudade, abraço, aniversário etc. Sem o arquivo gerado a busca segue com o resto. Pacote `emoji` 2.16.0 (a última no PyPI) tem os mesmos 3963 emojis completos do `emoji-test.txt` do Unicode 18.0 (30/04/2026): não faltava nenhum.
- Tons de pele nos emojis (pedido; o WinZapp tem as setas): `nucleo/emojis.todos()` monta `_familias` (emoji sem tom + variantes `fully_qualified` ordenadas pelo tom, chave sem tons nem U+FE0F) e `passo_de_tom(simbolo, delta)` dá a volta nela; a lista continua com uma linha por emoji. `DialogoEmoji` (busca) e o novo `DialogoReacao` (lista curta, no lugar do `SingleChoiceDialog`) trocam o item com esquerda/direita e falam o novo emoji (`fala`); sem tons, a tecla passa. `escolher_emoji` e `escolher_reacao` ganharam `fala`; `wx_falso` ganhou `WXK_LEFT/RIGHT` e `EndModal`. Casais e famílias com dois tons entram na família (até 26 passos). Não visto ao vivo.
- Prioridade ao abrir (relato sem log: o Aurora Social fica "não respondendo" por um tempo quando aberto depois de outros aplicativos, e abre bem se for o primeiro): `prioridade.abertura(True)` põe o processo em prioridade acima do normal e fora do modo de eficiência (`SetPriorityClass` + `SetProcessInformation`) logo depois de `descrever_ambiente`, e um `threading.Timer` de `SEGUNDOS_DE_ABERTURA` (30 s) depois de "janela mostrada" a devolve ao normal (sem soltar a energia se houver chamada). Opção `prioridade_abertura` (Interface, ligada). Não resolve demora de disco, antivírus ou banco; para isso, pedir o `aurora_social.log` e ver as linhas "abertura: ...". Não visto ao vivo.
- Chamada recebida que perde o som do outro lado no meio (relato da Fátima, 28/10/2026, 27.0): na chamada 984DC0.. o som do outro lado correu por 45 s e parou (685 quadros, o microfone seguiu até 1215); o log traz `unprotect: authentication failed` (seq 701, ROC 0 certo, mesmo SSRC) e `audio RTP did not match an authenticated active participant`; a ligação de volta, logo depois, trouxe 2334 quadros de cada lado. Uma terceira chamada da mesma pessoa (WhatsApp Web, `platform web`) deu a mesma mensagem aos 44 s, junto com o fim da chamada. Não é o ROC (o remendo `mc-whatsmeow-roc-resync.diff` não resolve); sobra troca de chave no meio da chamada ou formato diferente do pacote. `UnprotectAudio` (session.go) confere com uma chave só e não há caminho de troca de chave em chamada de uma pessoa (o `enc_rekey` só vale para grupo). A causa não foi achada: a DLL ganhou só diagnóstico (`docs/neonize/mc-whatsmeow-diagnostico-srtp.diff`): `logUnprotectDiag` nos dois primeiros pacotes que não autenticam (tamanho, cabeçalho, extensão e se autenticariam com outro tamanho de etiqueta ou ROC), "authentication recovered", contagem a cada 100 falhas e `controle da chamada recebido: <tag>` com os atributos de toda mensagem de controle (`onCallRaw`). Nada disso muda o que é aceito. Backup da DLL anterior em `Backup/neonize-0.5.2-chamadas-antes-do-diagnostico-srtp`; build nova em `neonize-build/saida/chamadas`, já no venv. Para a causa: pedir o `aurora_social.log` de quem relatar e procurar essas linhas.
- Lista de mensagens no lugar do estilo (pedido, como na lista de conversas; "esse botão pode ir no lugar da caixa dos três modos"): `nucleo/lista_mensagens.py` (`ITENS`: autor, hora, conteudo, marcas, links, previa, ia, reacoes, resposta, estado, todos movíveis; `autor_so_quando_muda`; `do_estilo` converte os estilos 2 e 3 antigos) e a opção `lista_mensagens` (`config.PADROES`, `backup.EXTRAS`, `ModeloConfiguracoes.lista_msg_*`). A `Opcao("estilo")` e os radios de Exibir saíram; `PADROES["estilo"]` fica só para migrar (`Janela._migrar_estilo_antigo` na abertura e `backup.opcoes_validas` para backups antigos com `estilo` 2 ou 3). `modelos.formatar` monta a linha por blocos na ordem dada: autor e hora no começo viram o cabeçalho "Ana, 10:00: ...", o resto encadeia com `_juntar`; sem `itens`, vale o `estilo` (via `do_estilo`), então avisos, detalhes e os testes antigos seguem iguais. A prévia de link sozinho continua na frente do conteúdo quando os dois estão ativos. `DialogoListaConversas` serve às duas (`nucleo=`, com a caixa do nome só quando muda), botão em Configurações > Mensagens e submenu Exibir > "Lista de mensagens" (`listam_*`). Os atalhos `estilo1..3` deixam de existir. Não visto ao vivo.
- Queda ao abrir com a conta do WhatsApp já pareada (relato do José Gabriel, 28/10/2026, versões 26.1 e 27.0; o `falha-nativa.log` dele traz `panic: nil pointer dereference` em `main.GetPNFromLID` (`main.go:331`, `clients[id].Store`) duas vezes seguidas, e o `aurora_social.log` termina em "biblioteca do WhatsApp carregada" nas duas): o lado em Go só registra o cliente em `clients` quando `connect()` chama `Neonize`, mas `self.cliente` já existe desde `fabrica_cliente()`; qualquer `get_pn_from_lid` / `get_lid_from_pn` nessa janela (a tela montando nomes ao abrir) derruba o processo, sem exceção em Python. Novos `_pn_do_lid` e `_lid_do_pn` só perguntam com `_conectada`; os cinco pontos de chamada usam os dois (sem conexão, o endereço LID fica como veio). Teste: `test_lid_nao_e_perguntado_antes_de_conectar`. Falta na DLL (não refeita): `GetPNFromLID` e `GetLIDFromPN` usarem `client, exists := clients[id]` como `SetPushName`. Não confirmado com ele; a 27.0 pública cai assim para quem tiver a janela de tempo.
- Descrever a foto de perfil com IA (pedido): botões "Descrever a foto do contato/grupo" nos detalhes. `ControleDetalhes._foto_em_arquivo` baixa a foto (usada por `ver_foto` e `descrever_foto`); `Janela._ia_descrever_arquivo` segue o caminho de `_ia_processar` sem mensagem (provedores de `ia_ordem["imagem"]` com chave, pedido de consentimento, `executar_em_ordem`) e `_ia_arquivo_pronto` fala o resultado e o mostra em `mostrar_texto`. Não guarda a descrição em lugar nenhum. Não visto ao vivo.
- Fotos de perfil, privacidade (preocupação do usuário: o WhatsApp oficial não deixa salvar nem capturar a foto): `nucleo/grupo.pasta_das_fotos` e `limpar_fotos_temporarias` apagam `%TEMP%\Aurora Social-fotos` ao abrir (`Janela.__init__`) e ao fechar (`_ao_fechar`); as que um visualizador segura ficam. O guia e as novidades dizem que só aparece a foto que a conta já vê e que a descrição por IA envia a imagem de terceiros a um serviço externo. Decisão em aberto: tirar o "Ver a foto" do WhatsApp e manter só a descrição.
- Menu Ajuda, "Entrar no grupo de suporte no WhatsApp..." (`grupo_suporte`, convite em `GRUPO_DE_SUPORTE`, `aurora_social/__init__.py`): com conta de WhatsApp conectada segue `_entrar_no_grupo` (prévia, confirmação, entra; `_escolher_conta_para_grupo` foi extraído de `_entrar_por_link`); sem conta, abre o convite no navegador.
- "Ver a foto do contato" nos detalhes de uma conversa privada (pedido): `Provedor.foto_do_contato` e `FOTO_DO_CONTATO` (só o WhatsApp). `foto_do_grupo` e `foto_do_contato` dividem `_baixar_foto`; `ControleDetalhes.ver_foto` serve aos dois (arquivo `contato-<id>` em `Aurora Social-fotos`). Telegram também: `Provedor.foto_do_grupo`/`foto_do_contato` chamam `_baixar_foto`, que faz `get_entity` + `download_profile_photo(ent, file=bytes)` no loop do Telegram (canais não têm o botão). Sem miniaturas nas listas, de propósito. Não visto ao vivo.
- Ícone do app (pedido): um teclado com fone de ouvido sobre quadrado verde, desenhado por `ferramentas/gerar_icone.py` (Pillow, 7 tamanhos) em `aurora_social/imagens/aurora_social.ico` e `.png`. `bandeja.icone_do_app()` carrega o arquivo (sem ele, volta ao quadrado com T) e é usado na bandeja e na janela principal; `Aurora Social.spec` e `Instalador.spec` levam a pasta `imagens` e põem o ícone nos dois `.exe`. Decisão: nada de cores por remetente nem fotos nas listas (o `ListBox` não aceita e desenhar à mão arriscaria o leitor de tela).
- Log de mensagens recebidas do WhatsApp (relato: mensagem de grupo que aparece no celular e não no Aurora Social, sem log): `_ao_receber` agora registra "mensagem guardada" (id, conversa, grupo, tipo, sincronizando), "mensagem repetida ignorada" e "evento sem conteúdo para mostrar" também quando não há campos. Sem texto de mensagem. Achado para a busca sob demanda: o whatsmeow tem `BuildHistorySyncRequest` (até `count` mensagens imediatamente ANTES da âncora, resposta como `HistorySync` ON_DEMAND) e `BuildUnavailableMessageRequest` (reenvio de mensagem não decifrada), mas a nossa DLL só expõe o envio de pedido de par para recuperação de app state (`main.go`, ~linha 2070); falta uma função nova.
- Reenvio de mensagem não decifrada (WhatsApp): a DLL (`neonize` branch `feat/group-request-participants`, commit `53536c3`) ganhou `RequestHistorySync` e `RequestUnavailableMessage` (pedidos de par ao celular, `request_history_sync` e `request_unavailable_message` no Python; backup da anterior em `Backup/neonize-0.5.2-chamadas-antes-do-historico`). `_ao_indecifravel` agenda `_pedir_reenvio` após 20 s e de novo após 180 s (`ESPERAS_REENVIO`), só se a marca ainda for "aguardando"; a resposta chega como mensagem normal e substitui a marca. Não testado ao vivo; DLL antiga: registra no log e segue. Falta ainda a busca sob demanda "Buscar mensagens que faltam" (`request_history_sync`).
- Envio de voz, documento e mídia falhava com `MagicException: could not find any valid magic files` (relato do Lucas, 28/10/2026, versão 27.0): o libmagic abre o `magic.mgc` com o caminho em ANSI e o programa estava em `C:\Users\Lucas Aribé\...`; reproduzido copiando o pacote `magic` para uma pasta com "é". `midia/tipos_de_arquivo.consertar_caminho_do_magic` troca `magic.magic.default_magic_file` pelo caminho curto (8.3) ou, sem ele, por uma cópia em `%PUBLIC%\Aurora Social`; chamado em `_criar_cliente`. Texto enviava normalmente. Outros sinais do mesmo log, sem correção ainda: 429 `rate-overlimit` em `get_group_info` ao abrir (`_buscar_nome_grupo`, dezenas de vezes) e "a vez anterior terminou sem fechar normalmente" quatro vezes entre 10:27 e 10:32 (falta o `falha-nativa.log`).
- Backup e restauração por categoria (pedido): `PARTES` ganhou `atalhos` (`atalhos`, `mostrar_atalhos`) e `sons` (`pacote_de_sons`, `sons_desativados` e a pasta `sons/`), separadas de `configuracoes` (as demais opções e as chaves de IA). `opcoes_do_backup` e `opcoes_validas` aceitam `partes`; o manifesto tem `formato` 2 (`FORMATO`), e um backup antigo (formato 1) escolhido em "configuracoes" restaura as três juntas, como antes. Janela de backup e de restauração mostram as caixas novas (marcadas por padrão no backup, como antes era uma só); restaurar qualquer uma das três vale na hora. Testes de ida e volta de cada parte, de que configurações não leva atalhos nem sons e do backup antigo.
- Ligar de volta quando a chamada recebida fica sem som (relato do Valmir, 28/10/2026): nos logs dele 8 de 11 chamadas recebidas foram atendidas sem nenhum quadro vindo do outro lado (nem `first authenticated peer SRTCP`), e a ligação de saída logo depois funcionou todas as vezes. Causa na DLL/relay ainda em aberto (ver o relato 1 da 26.1). Paliativo: opção `chamada_retornar_sem_audio` (Mídias, ligada por padrão). Em `_vigiar_audio`, depois dos 20 s sem som numa chamada **recebida**, o Aurora Social encerra com a mensagem "Ligando de volta para a pessoa" e `_ligar_de_volta` liga para a mesma conversa (voz ou vídeo, mesmos dispositivos) assim que a anterior sai de `ligacoes`; chamada de saída nunca liga de volta (sem laço). `chamadas_whatsapp.definir_retornar_sem_audio`, ligado pela janela junto com o eco. Testes: volta, opção desligada e saída sem laço. Não visto ao vivo.
- Windows ARM sem parear de novo (relato do Nuno, 28/10/2026, versão 27.0): "failed to load neonize-windows-arm64.dll". O desvio `arquitetura_do_processo` (diz AMD64 ao `platform.machine()` durante a importação) existia só em `_criar_cliente`, mas na 27.0 `_uma_conexao` passou a importar `neonize.events` antes, e esse é o primeiro import do neonize (o pacote carrega a DLL). Novo `eventos_do_neonize()` faz esse import dentro do desvio; testes para os dois. De quebra: `caminho_do_som("<bip>")` devolve vazio (antes o pré-carregamento tentava abrir "<bip>" e registrava OSError 22 a cada abertura). O `falha-nativa.log` dele traz `0x8001010d` (RPC_E_CANTCALLOUT_ININPUTSYNCCALL) em `_ev_aviso` → fala direta do NVDA, depois do erro de conexão: aparece como erro de COM tratado pelo faulthandler; não confirmado como queda.
- Nome de grupo sem 429 (mesmo log do Lucas: 35 erros `rate-overlimit` em `get_group_info` nos primeiros 12 s): `_buscar_nome_grupo` agora só enfileira em `_fila_nomes`, servida por uma thread própria (`_trabalhar_nomes`) que pede um grupo por vez com `PASSO_NOMES_GRUPO` (1 s) entre eles e, se vier 429, espera 30 s, 60 s, 90 s e tenta de novo (`TENTATIVAS_NOME_GRUPO` = 4). Antes o id ficava em `_nomes_grupo_pedidos` e o nome nunca era buscado de novo; a fila de envios também não fica mais ocupada por isso.
- Menu Conversa, "Buscar mensagens que faltam no celular" (e no menu de contexto da conversa): `Provedor.buscar_mensagens_que_faltam` (base devolve o motivo de não fazer; WhatsApp usa `request_history_sync` com a mensagem mais nova que não seja "aguardando" como âncora e pede 50). A resposta (HistorySync ON_DEMAND, tipo 6) vai para `_historico_sob_demanda`: guarda só mensagens que faltavam ou eram marca "aguardando", sem mexer em não lidas, arquivada ou fixada e sem avisos por mensagem; publica `MensagensCarregadas` e um `Aviso` ("Encontrei N mensagens que faltavam"). Limitação do protocolo: só traz mensagens ANTERIORES à âncora, então uma mensagem mais nova que a última guardada não vem por aqui. Não testado ao vivo. Os testes não tocam mais bipes nem falam pelo NVDA (fixture autouse em `testes/conftest.py`).
- Provedor de IA Mistral (pedido): `catalogo.PROVEDORES["mistral"]` (texto, áudio e imagem; modelo `mistral-small-latest`, transcrição `voxtral-mini-latest`). Chat em `api.mistral.ai/v1/chat/completions` (imagem como `image_url` em texto, não objeto), transcrição em `/audio/transcriptions` e lista de modelos filtrada por `capabilities.vision`. Sem PDF: o envio de PDF em base64 pelo chat da Mistral não foi conferido. Vídeo vai por quadros, como nos outros. Não testado com chave real.
- Mais pacotes de sons da casa (pedido): Cristal (vidro), Marimba (madeira), Retrô (8 bits) e Suave (ataque lento), em `aurora_social/sons/pacotes/<id>/`, um arquivo por evento. `pacotes_de_som` ganhou `NOMES_DA_CASA`/`da_casa` (o Aurora Social segue em `sons/`); nenhum se edita ou exclui e seus nomes são reservados. `ferramentas/gerar_sons.py` tem `PACOTES` (timbre, ataque e ritmo de cada um) e gera todos sem argumento.
- Busca por critérios (relato: o leitor de tela não dizia o que preencher em cada campo): em `interface/busca.py` cada campo e lista ganhou um `wx.StaticText` criado logo antes dele (o NVDA nomeia o campo pelo rótulo anterior na ordem de criação, não pelo `name` do wx); "De/até" e "mínimo/máximo" viraram "Data inicial/final", "Duração mínima/máxima em segundos" e "Tamanho mínimo/máximo em MB". `_junta` põe a caixa "Só frase exata" depois do campo de texto.

## 2026.10.27.0

- Opção `trazer_contatos_ao_abrir` (Interface, ligada; pedido): troca o botão "Trazer das contas" da janela Contatos por uma caixa "Obter os contatos das contas ao abrir o Aurora Social" (`GerenciadorContatos`, parâmetros `trazer_ao_abrir` e `ao_trazer_ao_abrir`; marcar também traz na hora). `nucleo/trazer_contatos.py` (`ler`, `salvar`: só entram os contatos que faltam, sem trocar nomes dados no Aurora Social). `Janela._ev_estado` chama `_trazer_contatos_da_conta` ao conectar: espera 8 s (a agenda do WhatsApp chega depois de conectar), lê numa thread e grava na tela (`wx.CallAfter`), depois `_renomear_pelos_contatos`. Só roda uma vez por conexão. Testes em `test_nucleo.py`. Não visto no app real; não confirmado que 8 s bastam para a agenda já estar sincronizada em conta recém-pareada.
- Grupos em Encaminhar e Nova mensagem (relato: "não aparecem os grupos"): causa provável, só havia grupos que já tinham conversa guardada (um grupo sem mensagem recebida não está na lista). `Provedor.grupos_da_conta()` (base vazia; WhatsApp usa `get_joined_groups` sem o pai das comunidades) e `Janela._grupos_das_contas` (cache de 2 min). `encaminhar.destinos(..., grupos=)` soma esses grupos; `encaminhar.categorias`/`do_modo`/`MODOS` e a caixa Mostrar em `DialogoEncaminhar` (tudo, só conversas, só contatos, só grupos). Nova mensagem: `nova_mensagem.MODOS`/`grupos_candidatos`, caixa Mostrar em `DialogoEscolherPessoa(com_modo=True)` (Nova chamada continua só com pessoas) e escolher um grupo abre a conversa com `tipo="grupo"`; ao encaminhar para um grupo sem conversa, a conversa criada também é de grupo (antes seria "privada"). O Telegram não implementa `grupos_da_conta` (já carrega todas as conversas). Grupo só de administradores, em que a conta não é admin, continua fora do Encaminhar (`somente_leitura`). Testes em `test_nucleo.py` e `test_janela.py`. Não visto no app real.
- Chamadas de vídeo do Telegram (pedido de 27/10/2026), pelo py-tgcalls 3.0.3, que codifica e decodifica sozinho: `chamadas_telegram.Motor` (`cameras`, `fluxo_com_camera` = `MediaStream(camera, audio_path=microfone)` com `VideoParameters(640, 360, 15)`, `fluxo_saida(.., camera)`, `filtro_quadros` = `stream_frame(INCOMING, CAMERA)`, `ouvir_pedidos`: evento bruto do Telethon `PhoneCallRequested.video`, que o py-tgcalls descarta); `ChamadasTelegram` (`ligar(.., video, camera)`, `atender(.., camera)`, `ligar_camera`/`desligar_camera` trocando as fontes com `play`, `_ao_quadro`, vigia de 3 s sem quadros = o outro lado desligou a câmera, `suporta_video`, `cameras`, `destino_video`); `ProvedorTelegram` repassa tudo; `midia/video.py`: `formato_do_quadro`/`quadro_para_rgb` (I420, BGRA ou RGB pelo tamanho) e `girar_rgb`. A janela é a mesma do WhatsApp. Testes em `test_chamadas.py` e `test_provedor_telegram.py` com um motor falso; o `Motor` real foi montado fora de uma chamada (fluxos com câmera e microfone, saída com câmera, filtro). **Não visto numa chamada de verdade**: falta confirmar o formato dos quadros recebidos (o log diz qual veio: `vídeo do Telegram: formato ...`), se o Telegram aceita passar a voz para vídeo trocando as fontes, a latência e o consumo.
- Selo de "IA" nas mensagens enviadas (novo relato de 27/10/2026: o destinatário voltou a ver o selo e os botões de avaliação): conferido que nenhuma DLL "trouxe a marca de volta". `shouldAddBotNode` (`goneonize/main.go`) é do neonize, sempre esteve nas DLLs e só é desligada por `NEONIZE_BOT_TAG=off`, que o Aurora Social definia só dentro de `ProvedorWhatsApp._uma_conexao`; a variável chega ao Go (conferido com `GetEnvironmentVariableW`). Reforço: (1) `build.ps1` troca o padrão da DLL para DESLIGADO (`return isPrivate && NEONIZE_BOT_TAG == "on"`), então o selo não depende mais da variável; (2) `provedores/whatsapp.py` define a variável ao carregar o módulo, além de a cada conexão; (3) o log diz `selo de IA nas mensagens enviadas: desligado`. Teste em `test_abertura.py`. A correção original saiu na 2026.10.24.2: quem manda com versão anterior ainda dá o selo. DLL nova em `neonize-build\saida\chamadas` (ainda não no venv, que estava em uso).
- Busca por critérios (pedido de 27/10/2026): `nucleo/busca.py` (`Criterios`, `buscar`, `Achado`, listas de opções, `ler_data`, `ler_numero`, `resumo`) sobre `Banco.buscar_mensagens` (SQL para conta, serviço, tipo e situação da conversa, quem enviou, data, duração, tamanho e estado de envio; o texto sem maiúsculas e acentos, o nome da conversa e do autor, o tipo "enquete" e as marcas de `extras` são conferidos em Python; lê texto, legenda, nome do arquivo, transcrição ou descrição de IA e opções de enquete; conversas trancadas só com `incluir_trancadas`, que a janela liga quando o código secreto foi digitado). `interface/busca.py` (`DialogoBusca`, uma caixa de marcar por critério que libera os campos dele, resultados numa lista, Enter ou Ver na conversa). Janela: botão `botao_busca` entre o campo de busca e o Sair, item de menu `busca_criterios` (sem tecla de fábrica), `_busca_por_criterios` (lembra `_ultima_busca`) e `_ver_na_conversa`. Testes em `test_busca.py` (18, com banco real) e `test_janela.py`; a janela foi montada e usada com o wx de verdade num banco temporário. Não vista no app real com NVDA.
- Queda ao abrir com mais de uma conta do WhatsApp (visto em 27/10/2026, 14:50, com tres contas; o `falha-nativa.log` novo mostrou `fatal error: concurrent map writes` em `main.Neonize`): o Python chama `Neonize()` de uma thread por conta, e o neonize escreve nos mapas globais `clients`, `StopSignal` e `eventChannel` sem trava; duas contas abrindo juntas derrubam o processo sem erro do Python. `fontes/chamadas/mapas.go` (`mapasMu`) e o `build.ps1` trocam essas escritas e os `delete` por escritas entre `Lock`/`Unlock` (docs/neonize/chamadas-mapas.go, build-chamadas.ps1). Leituras concorrentes com uma escrita continuam possíveis, mas a janela é de nanossegundos. Provavelmente é também a causa do relato do José Gabriel (abre e fecha em 1 s, funcionou depois de apagar as contas), ainda não confirmado. DLL nova instalada no venv; precisa ir no próximo executável.
- Alt+E liberado (pedido): o botão Enviar perdeu a tecla de acesso ("Enviar", sem "&") e `Alt+E` saiu das combinações reservadas de `nucleo/atalhos.py`; Control Enter (e Enter, conforme a opção) já enviam. Alt+E agora pode ser dado a qualquer função em Configurações, Atalhos. Testes em `test_atalhos.py` e `test_janela.py`.
- Retorno da nossa voz que chega do outro lado (o Valmir usa mesa de som com retorno; o usuário usa fone): `midia/eco.CancelaRetorno` é o `CancelaEco` com os papéis trocados (referência = o que enviamos, "microfone" = o que recebemos, sem redução de ruído), ligado em `_enviar` (`_avisar_retorno`) e `_receber` (`_sem_retorno`) de `chamadas_whatsapp`; só troca o som quando a medida achou eco claro (`CancelaEco.ecoando`, correlação >= 0,4), senão a voz dele passa como veio. Opção `chamada_retorno` (marcada). O log ganha `retorno da chamada: {... ativo ...}` a cada 5 s. Testes em `test_eco.py` (redução com WebRTC real, retorno de 500 ms) e `test_chamadas_whatsapp.py`. Não ouvido numa chamada real.
- Eco que volta do outro lado (relato 27/10 12:04, "eu me escutei"): o log da chamada (`eco da chamada`) ganha `eco_do_outro_lado` e `eco_do_outro_lado_atraso_ms`, a correlação entre o que ENVIAMOS e o que RECEBEMOS (`CancelaEco.diagnostico`; `_hist_saida` guarda 3,5 s). No log desse dia o eco local ficou em 0,01 a 0,15 sem atraso estável, ou seja, o retorno não vinha do nosso microfone. Teste em `test_eco.py`. Só registro; nada cancela esse eco ainda.
- Chamadas de vídeo do WhatsApp (pedido de 27/10/2026; antes ficavam fora do escopo por parecerem caras de fazer). DLL: `docs/neonize/chamadas-calls_video.go` (novo) e `chamadas-calls.go` (ganchos `ligarVideo`, `discar`, `incoming` com `video`) vêm do patch 0008 do WinZapp (GPL-3), que aplicou limpo no nosso `calls.go`; exporta `CallDialWith`, `CallGroupDial` (sem uso), `CallVideo`, `CallWriteVideo`, `CallReadVideo`, `CallInfo` e os eventos `video` e `keyframe`; `build.ps1` copia o arquivo novo. O meowcaller da nossa cópia já tinha o vídeo. Python: `midia/video.py` (`Camera` pelo DirectShow do PyAV, `Codificador` libx264 baseline 10 quadros/s com SPS/PPS em cada quadro-chave e sem os delimitadores, `Decodificador` H.264 -> RGB, `listar_cameras`, tudo sem ffmpeg externo); `chamadas_whatsapp.Ponte` (`ligar(video)`, `video`, `escrever_video`, `ler_video`) e `ChamadasWhatsApp` (`ligar(video, camera)`, `atender(camera)`, `ligar_camera`, `desligar_camera`, pedido de vídeo do outro lado aceito na hora, `destino_video`); `EstadoChamada` e `nucleo.chamadas.Chamada` ganham `video`, `camera`, `video_remoto`, `suporta_video`; janela da chamada com `VistaVideo` (640x360), botão e lista de câmeras; menu Chamadas, "Ligar com vídeo" e "Ligar ou desligar a câmera"; opção `video_camera_ao_atender` (desligada) e `chamada_camera`. Testes em `test_chamadas_whatsapp.py`, `test_janela.py`; round trip do codec e listagem da câmera conferidos à mão; a câmera real, a DLL com um par e a imagem na janela NÃO foram vistos em chamada de verdade.
- Saída dos sons de aviso (pedido): `Dispositivos de som` ganha a lista "Saída dos sons de aviso do Aurora Social" (`notificacao_saida`, vazio = padrão do Windows; `midia/dispositivos.notificacao()`/`indice_da_notificacao()`, `definir(..., notificacao=None)`, `ui_dispositivos.escolher` devolve `(mic, saida, aviso)`). `fala.bipe`: os arquivos de som vão para o dispositivo (`sd.play(device=)`) e os sons padrão, que eram `winsound.Beep` (só tocam no padrão do Windows), passam a ser sintetizados (`NOTAS`, `_onda`) e tocados no dispositivo quando há um escolhido; sem escolha, nada muda. Testes em `test_sons.py` e `test_janela.py`. Não ouvido em hardware real.
- Modo de seleção: atalhos e itens de menu de conversa (`_marcar_conversa_lida`, `_arquivar_conversa`, `_fixar_conversa`, `_silenciar_conversa`, `_apagar_conversa`) e de mensagem (`_favoritar_mensagem`, `_apagar_mensagem`, `_copiar`, `_encaminhar`) chamados sem item explícito, com a lista em foco e itens marcados, delegam a `_massa_conversas`/`_massa_mensagens` (`_em_massa_conv`, `_em_massa_msg`). Sem marcas, nada muda. Responder, editar, reagir, detalhes e abrir mídia continuam de um item só. Testes em `test_janela.py`. Não visto no app real.
- Registro da abertura (relato de abrir devagar ou fechar sozinho): `__main__` grava `ambiente:` (Windows, Python, empacotado ou código, pasta de dados, argumentos), `abertura: <etapa> (N s desde o início)` para componentes carregados, aplicativo wx, banco aberto, janela criada e janela mostrada, e o que acontece quando já há outro Aurora Social aberto; `biblioteca do WhatsApp carregada em N s` (neonize); `o Windows está encerrando a sessão`; `fechando a janela (pedido do Windows | da pessoa ou do programa)`; erro não tratado em thread (`threading.excepthook`). A saída de erro do Windows (`SetStdHandle`) passa a ir para `falha-nativa.log` e o Go roda com `GOTRACEBACK=all`: no relato de abrir e fechar em 1 s o log para logo depois do aviso do ffmpeg, ao conectar o WhatsApp já pareado, e uma falha fatal do Go escrevia só na saída de erro do Windows, que sem terminal se perde (`redirecionar_erro_nativo`). A marca `sessao-aberta` agora guarda a hora do último sinal (atualizada a cada 30 s); se a vez anterior não fechou, o aviso diz quando foi o último sinal e se o Windows foi religado depois (`tempo_ligado`, GetTickCount64; com a inicialização rápida o contador pode não zerar). Falha ao montar a janela (banco, janela, contas) agora grava o erro e mostra uma caixa, em vez de sair em silêncio. Testes em `test_abertura.py`. Não visto no app real.
- Corrigido: a janela de escolher o atalho recebia `self.fala` (objeto) onde esperava uma função e dava `'Fala' object is not callable` a cada tecla (log da 26.0); a combinação era guardada mas nada era falado. `configuracoes._atalhos_alterar` passa uma função.
- Registro para os relatos pós-26.1: `atendendo a chamada: janela visivel/minimizada/ativa`, `atalho global X registrado` / `apertado` e, na DLL das chamadas, `relay rx count` a cada 5 s por 40 s (`docs/neonize/mc-whatsmeow-relay-rx-log.diff`). Causas dos relatos (chamada recebida sem áudio; atalho global que não traz a janela) não confirmadas.

## 2026.10.26.1

- Autoria: "Contribuidores do Aurora Social" virou "Juan Mathews Rebello Santos" nos cabeçalhos de copyright de todos os arquivos, no README, nos metadados do Windows (`CompanyName`, `LegalCopyright` em `ferramentas/empacotar.py`), no `Publisher` do desinstalador (`nucleo/instalacao.py`) e no rodapé do guia e das novidades ("Desenvolvido por Juan Mathews Rebello Santos"). Quem já instalou continua com o Publisher antigo até reinstalar ou atualizar.
- Opção `seq_acompanhar` (Mídias, desligada): na sequência de áudios sem janela, `_tocar_proximo_audio` chama `Janela._acompanhar_audio`, que passa a seleção da lista de mensagens para o áudio que vai tocar (`selecao_automatica = False`, sem `SetFocus`), só se a conversa dos áudios está aberta. O primeiro áudio (o da tecla) não muda nada. Entra sozinha na janela de configurações por estar em `config.OPCOES`. Teste em `test_janela.py`. Não visto no app real; se o leitor de tela não ler a troca de seleção com o foco fora da lista, é o esperado (só a seleção muda).
- Gravar pelo atalho (`Janela._gravar_rapido`) não fala mais "Gravando. Aperte ... de novo para parar e enviar. Esc descarta." ao começar (pedido): só o bipe de `gravando` e a barra de status. Continua falado o aviso de que não há microfone (gravar som e microfone sem microfone), porque muda o que sai na gravação. Pausar, continuar, parar e descartar seguem falando. Teste em `test_janela.py`. Não visto no app real.
- Segundo plano fora do Alt+Tab (pedido): ao fechar com "Continuar em segundo plano" (ou pelo item do menu), a janela continuava aparecendo no Alt+Tab. Novo `interface/segundo_plano.py`: `tirar_do_alttab(hwnd)` esconde a janela, põe `WS_EX_TOOLWINDOW` (e tira `WS_EX_APPWINDOW`), mostra minimizada sem ativar e pede o botão da barra de tarefas com `ITaskbarList.AddTab` (ctypes); se o shell recusar, desfaz o estilo (melhor ficar no Alt+Tab do que sumir da barra). `Janela._tirar_do_alttab` chama depois do `Iconize`; `_mostrar_da_bandeja` (ícone, atalho global) e o evento de restaurar da barra de tarefas (`_ao_minimizar`) chamam `_voltar_ao_alttab`. Minimizar pelo botão da janela não muda. Testes só da lógica (estilos e chamadas); a mágica de verdade, botão na barra sem Alt+Tab, NÃO foi vista: o teste automático foi bloqueado e `AddTab` em janela de ferramenta é conhecido de leitura, não confirmado aqui.
- Corrigido (relato): mensagem com link de convite de grupo sem texto, só com a prévia (visto numa mensagem enviada do celular: texto vazio, "Endereço da prévia" com o link), não ganhava o botão de entrar. `nucleo/grupo.entradas_de_links` (regex e rótulos, antes em `whatsapp.py`) agora também lê o `matchedText` da `extendedTextMessage` na chegada, e `Janela._acoes_da_mensagem` soma aos botões guardados os do texto, dos links e da URL da prévia, o que vale também para mensagens já recebidas. `Janela._sem_links_de_convite` tira dos botões de link (Tab) e da lista de links dos detalhes o link que já tem botão de entrar, já que abri-lo só levaria ao navegador. Teste em `test_janela.py`. Por que o texto veio vazio não foi investigado. Não visto no app real.
- Botão de entrar também para canais do WhatsApp: `RE_CANAL_WHATSAPP` (`whatsapp.com/channel/CODIGO`) em `entradas_de_grupo` gera a ação `entrar` com `modo: "canal"` ("Seguir o canal (link)"). `previa_do_convite` chama `_previa_do_canal` (`get_newsletter_info_with_invite`: nome, seguidores, descrição; já participa se o papel é seguidor, administrador ou dono) e `entrar_no_grupo` chama `_seguir_canal` (`follow_newsletter(info.ID)`). A prévia de grupo agora devolve `tipo` (`comunidade` quando `GroupParent.IsParent`) e `_confirmar_entrada` pergunta "Entrar na comunidade X?" / "Entrar no canal X?" ("N seguidores"). Grupos e comunidades já tinham botão pelos links `chat.whatsapp.com`; o Telegram já tratava convites e `t.me/nome` (grupo ou canal). "Entrar em um grupo por link..." (menu Novo) passa a aceitar link de canal por `nucleo.grupo.acao_do_link`. O canal seguido só aparece na lista quando chega mensagem dele (não confirmado). Testes em `test_provedor_whatsapp.py` e `test_nucleo.py`. Não visto no app real.
- Detalhes da conversa: botão "Mensagens favoritas" (pessoa, grupo e canal; `ControleDetalhes.favoritas`, `nucleo.detalhes.favoritas`). Lista da mais nova para a mais antiga com o menu Ver na conversa (Enter), Desfavoritar (`_desfavoritar`, usa a cópia aberta em `jan.cache` e `_favoritar_mensagem`, então avisa a conta no WhatsApp) e copiar. Sem favoritas, fala e avisa. Teste em `test_janela.py`. Não visto no app real.
- Tipo de conversa "Com mensagens favoritas" (`FILTROS_TIPO`, depois de Fixadas): `passa_filtro(..., com_favoritas)` recebe as chaves de `Banco.conversas_com_favoritas()`, consultado em `_ordenar` só com esse filtro ativo; `_favoritar_mensagem` refaz a lista se o filtro está ativo. Arquivadas e trancadas seguem fora, como nos outros tipos. Marcas feitas no celular entram na próxima vez que a lista é refeita. Testes em `test_janela.py` e `test_nucleo.py`. Não visto no app real.

## 2026.10.26.0

- Cancelamento de eco e redução de ruído nas chamadas de voz do WhatsApp (pedido; referência: o WinZapp, que já faz isso, GPL-3.0). `midia/eco.py` (`CancelaEco`) passa o microfone por `livekit.rtc.AudioProcessingModule` (AEC3 e supressor do WebRTC, mais filtro passa-alta; sem controle automático de ganho), a 16 kHz direto (quadros de 10 ms = 160 amostras, sem reamostrar) e entrega como referência o que foi para o alto-falante. Escrito para o fluxo do Aurora Social, só a ideia de segurar a referência veio do WinZapp: o AEC3 só acha eco até ~0,5 s, então a cada 1 s `acoplamento` (correlação cruzada a 8 kHz, janela de 2 s, atraso até 1,5 s) mede o atraso do eco e, passando de 350 ms, a referência é segurada para o eco chegar ~150 ms depois dela (histerese de 50 ms; duas medidas seguidas têm de concordar em 20 ms). Em `chamadas_whatsapp.py`: `_Ligacao.eco` criado em `_iniciar_audio` (opções `chamada_eco` e `chamada_ruido`, Mídias, ligadas), `_enviar` passa o quadro por `_sem_eco` (mudo continua mandando silêncio; qualquer erro manda o quadro como veio e desliga o eco da chamada), `_receber` entrega o quadro tocado como referência, trocar microfone ou saída chama `reiniciar()`. Log a cada 5 s: eco na entrada, atraso e eco na saída. Medido com sinal sintético: 38 dB de redução com eco a 60 ms e ~60 dB com retorno a 800 ms (referência segurada 670 ms). Sem teste com voz real. Dependência nova `livekit>=1.1,<2` (a roda traz a `livekit_ffi.dll`, 25 MB), `collect_all("livekit")` no `Aurora Social.spec` (não empacotado ainda: conferir se a DLL entra), linha em `docs/licencas-de-terceiros.md`. Testes em `test_eco.py` e `test_chamadas_whatsapp.py`.
- Opção `manter_apagadas` (Privacidade, desligada): `modelos.MANTER["apagadas"]` (ligado pela janela em `_carregar_limites_ia` e em `_aplicar_opcao`). Ligada, o REVOKE do WhatsApp (`_tratar_alteracao`) e o evento de apagadas do Telegram (`_ao_mensagens_apagadas`), quando a mensagem não é minha, só põem o extra novo `apagada_pelo_autor` (o texto, links e a mídia ficam; a linha ganha "(apagada pelo autor)") e publicam `MensagemAtualizada(..., "apagada")`; `_ev_atualizada` não descarta a mídia nesse caso. Mensagem minha apagada em outro aparelho segue o caminho de antes. No Telegram o evento não diz quem apagou, então qualquer mensagem de outra pessoa apagada fica guardada. Não recupera o que já foi apagado. Testes em `test_provedor_whatsapp.py` e `test_provedor_telegram.py`. Não visto no app real.
- Resposta em particular a mensagem de grupo (WhatsApp): `Janela._original_de_grupo(x)` acha, pelo `resposta_a`, a mensagem em conversa de grupo da mesma conta (só para conversa privada; cache `_de_grupo`, limpo ao abrir conversa); `_resposta_de_grupo` monta "Ana, no grupo Turma: \"texto\"" para `formatar(respondida=...)`. `_ir_para_respondida` sem original na conversa abre o grupo (`_ir_para_mensagem_do_grupo`, `_mostrar_mensagem`) e guarda `(conversa, id)` em `volta_para`; `_voltar_da_respondida` aceita essas entradas e reabre a conversa de origem. Telegram fica de fora (não há resposta a outro chat). Teste em `test_janela.py`. Não visto no app real.
- Slot de atalho "Copiar a transcrição ou descrição" (`copiar_ia`, menu Mensagens, sem tecla de fábrica): `Janela._copiar_texto_ia` copia `extras["ia"]["texto"]` direto, avisando "Transcrição copiada." ou "Descrição copiada."; sem texto da IA, bipe de erro e "Esta mensagem não tem transcrição nem descrição.". `_copiar_texto` ganhou o parâmetro `aviso`. Teste em `test_janela.py`. Não visto no app real.
- Enter num áudio sem janela: com `falar_quem_toca` desmarcada, `anuncio_reproducao` devolve vazio (antes "Tocando." e a velocidade) e a janela/`comecar` do visualizador só fala se houver texto; na sequência continua "Próximo áudio." só quando a opção da sequência pede. Pausar e continuar com Enter continuam falando "Pausado" e "Tocando". Quem tem a opção marcada no config.json (o responsável tinha) precisa desmarcá-la. Testes em `test_janela.py`.
- Atalhos globais para chamadas: `Janela._ids_globais` (um id de `RegisterHotKey` por função em `ATALHOS_GLOBAIS`) com as funções novas `atender_global` e `recusar_global` (categoria Chamadas, sem tecla de fábrica) além de `mostrar_janela`. `Janela._ao_atalho_global` trata `EVT_HOTKEY` pelo id: `atender_global` só age com a chamada `TOCANDO` ("Nenhuma chamada tocando." senão); `recusar_global` serve também para desligar: com qualquer chamada ativa chama `_desligar_chamada` (recusa se toca, desliga se em curso), senão fala "Nenhuma chamada em andamento.". Combinação já usada por outro programa: o aviso falado diz qual função ficou sem a tecla. Teste em `test_janela.py`. Não visto no Windows real.
- Ocultar contatos duplicados (pedido): opção `ocultar_contatos_duplicados` (Interface, ligada por padrão) e caixa na janela Contatos (`GerenciadorContatos`, parâmetros `ocultar_duplicados` e `ao_ocultar`). `nova_mensagem.sem_duplicados(itens, dados)`: mesma conta e mesmo telefone (do campo ou do endereço @s.whatsapp.net) é a mesma pessoa; sem telefone (só @lid), vale o mesmo nome sem acento nem maiúsculas, mas só some se esse nome já aparece com telefone ou antes dele; nomes iguais com telefones diferentes ficam. Na janela Contatos (todas as contas juntas) usa `entre_contas=True`: o grupo é ignorado e a mesma pessoa em várias contas aparece uma vez (a que fica é a primeira por nome; Editar muda só essa cópia). Aplicado também aos resultados de `buscar` de Nova mensagem e Nova chamada. Só esconde na lista, não apaga nada do banco. Teste em `test_nucleo.py`. Não visto no app real.
- Nova mensagem e Nova chamada: com mais de uma conta, o foco começa na escolha do serviço / conta (antes ia direto para o campo Para). Com uma conta só continua no Para.
- Corrigido (relato): conversa com contato salvo mostrava mensagens da mesma pessoa com autores diferentes, uma com o nome de perfil e outra com o telefone. Causa: em conversa privada o autor é gravado na chegada da mensagem (`converter` usa `Pushname`; o telefone vinha de `conv.nome` quando ainda não havia nome) e nunca passava pelo nome do contato salvo; `_salvar_pessoa`/`_renomear_pelos_contatos` renomeavam só a conversa, não as mensagens (só `_salvar_autor`, de grupo, mexia nelas). Agora `modelos.nome_para_autor(conv)` (nome da conversa, que já prefere o contato salvo; vazio se for só telefone ou "Contato sem nome", para não apagar um nome de perfil) e `modelos.alinhar_autores`: o WhatsApp grava `nome_para_autor(conv)` nas mensagens recebidas (ao vivo, não decifradas e histórico); a janela alinha ao abrir a conversa (cache e banco, `banco.renomear_autor_da_conversa`), em cada mensagem nova (`_ev_nova`) e ao salvar/renomear contato (`_renomear_pelos_contatos`). Vale também para o Telegram, que usa o mesmo caminho da janela. Não cobre contato salvo sob um id diferente do da conversa (ex.: só pelo LID) quando `nome_de_contato` não o acha. Testes em `test_nucleo.py`.

## 2026.10.25.1

- Chamada que "simplesmente é interrompida" sem padrão (relato, e visto no log do responsável, 19:27 a 19:30): a chamada começa boa, com cerca de 16,6 quadros por segundo nos dois sentidos e o aceite automático funcionando, e de repente nada mais chega do outro lado enquanto o nosso microfone segue enviando. No log aparece uma vez `audio RTP did not match an authenticated active participant` no instante em que os quadros param (por exemplo aos 60 s, 914 para 924 quadros, e numa chamada anterior aos 12 s, 76 quadros), com o mesmo SSRC que antes autenticava. O meowcaller só registra a primeira falha. Hipótese ainda não confirmada: o estimador do ROC do SRTP (`RecvRocTracker`) perde o passo (rolagem da sequência de 16 bits, que acontece num momento aleatório porque a sequência inicial é aleatória) e todo pacote seguinte falha. Mudança em `mc-whatsmeow` (`session.go`, `srtp/e2e.go`; diff em `docs/neonize/mc-whatsmeow-roc-resync.diff`): quando a autenticação falha, `UnprotectAudio` tenta ROC+1, ROC-1 e ROC+2; o que autenticar vale (a etiqueta garante que não é pacote falso), o estimador é ressincronizado (`Resync`) e o log diz `recv roc resynchronized`. Se nenhum autenticar, registra `unprotect: authentication failed` com `seq`, `roc_estimado`, `roc_atual`, `ultima_seq` e a contagem (3 primeiras e depois a cada 200), para ver se é mesmo o ROC. Não visto ao vivo.
- Banco de sessão do WhatsApp deixa de dar `database is locked` (logs do outro lado: dezenas de erros logo após parear e até ligar falhando com `encrypt callKey ... database is locked`). A DLL abria o SQLite só com `_foreign_keys=on`: várias goroutines do whatsmeow leem e depois escrevem na mesma transação, o que trava na hora (sem esperar) em modo de diário comum. O `build.ps1` (variante chamadas; cópia em `docs/neonize/build-chamadas.ps1`) troca o DSN de `getDB` por `_foreign_keys=on&_journal_mode=WAL&_busy_timeout=30000&_synchronous=NORMAL&_txlock=immediate`. Teste isolado com o mesmo driver (12 gravadores, 150 transações cada): 1177 falhas em 5,3 s antes; 0 falhas em 0,26 s depois. O banco passa a criar `-wal` e `-shm` ao lado (o backup do Aurora Social já ignora esses). Quem já tem sessão guardada muda para WAL na primeira abertura; voltar à DLL antiga continua lendo o arquivo.
- Chamada entre dois Aurora Social (logs dos dois lados, 25/10, 21:56 a 21:59 dele): quem atendia ficava em chamada mas quem ligou seguia "chamando", sem som dos dois lados. Causa: o meowcaller atende só quando recebe o `<mute_v2>` de quem ligou (`engine.go`, `onCallRaw`), e como chamador ele nunca envia `<mute_v2>` (`BuildMuteV2` não é usado). O `<accept>` nunca saía, então o chamador não recebia o aceite (sem `sinal: ACEITE`), não trocava a chave de mídia para o aparelho que atendeu (`peer SRTCP failed authentication`) e não abria o microfone (`quadros do microfone=0`). Correção na cópia local do meowcaller (`mc-whatsmeow/engine.go`, diff em `docs/neonize/mc-whatsmeow-aceite-sem-mute.diff`): `answer()` agenda, 2 s depois do Atender, o `sendAccept` se o `<mute_v2>` não chegou (`sendAccept` só envia uma vez). Com celular como chamador nada muda, o `<mute_v2>` dele chega antes. Não resolve por si só o caso de o Aurora Social ligar para um celular; isso ainda precisa do teste com o aceite do celular. Não visto ao vivo.
- Corrigido (erro meu na primeira 25.1 de teste, visto no log de uma testadora): "Conectando" e a espera de 20 s pelo som valiam já na fase 3 do meowcaller, mas na chamada de **saída** essa fase vem quando o relay é alocado, com o outro celular ainda tocando (`engine_media.go`, `maybeStartMedia`). O Aurora Social desligava a chamada 20 s depois de ligar, antes de a pessoa atender. Agora a DLL avisa `accepted` quando o meowcaller dispara `OnPeerAccept` (o outro lado atendeu de verdade) e `ChamadasWhatsApp` só mostra Conectando, abre o som e arma a espera nesse momento; na chamada de entrada continua valendo a fase 3 (ela só vem depois do nosso Atender). A DLL também registra o que o WhatsApp mandou (`sinal: oferta/pré-aceite/ACEITE/transporte/recusada/encerrada`, com o aparelho de origem) via `AddEventHandler`, para ver se o aceite chega mesmo quando o celular conta os segundos. Testes: `test_saida_que_so_esta_tocando_nao_e_encerrada_pelo_vigia`, `test_entrada_atendida_sem_som_encerra_explicando`.
- Detalhes da conversa: botão "Limpar a conversa..." (pessoa, grupo e canal; `ControleDetalhes.limpar`). Abre `DialogoLimpeza` com `so_a_conversa=(conta, conversa, nome)`: o título traz o nome, os campos Conta e Conversa não aparecem (o filtro fica preso à conversa) e o resto é igual à limpeza geral (só mídias ou mensagens com as mídias, tipo, dias, tamanho, manter favoritas, total antes de confirmar). Depois de limpar, `Janela._limpar_conversa_com_opcoes` devolve True e os detalhes são refeitos. Não substitui "Limpar conversa" do apagar grupo (`_limpar_conversa`, que apaga tudo sem perguntar filtros). `testes/wx_falso.py` ganhou `SpinCtrl` e `CheckBox`. Testes em `test_limpeza_conversa.py` e `test_janela.py`.
- Chamada de saída do WhatsApp que a outra pessoa atende mas o som nunca começa (relatos de dois usuários: o celular do outro lado conta os segundos e o Aurora Social segue "chamando", sem som dos dois lados; quando o celular liga para o Aurora Social funciona). O meowcaller só marca a chamada como ativa (`ready`) ao decodificar o primeiro RTP vindo do relay (`engine_media.go`, "first RTP decoded"); o `peer_accept` só leva a fase `Connecting`, que a DLL já publicava como evento `state` e o Python ignorava. Agora `ChamadasWhatsApp._tratar` registra as fases no log, mostra CONECTANDO assim que o outro lado atende (`_ao_conectar`), abre microfone e alto-falante nesse momento (`_iniciar_audio`, uma vez por chamada) e vigia: sem `ready` em `ESPERA_AUDIO_S` (20 s) encerra com FALHA e a explicação `SEM_AUDIO` (rede ou firewall bloqueando o áudio). Vale também ao atender uma chamada recebida (`atender`). A causa de o som do relay não chegar não foi achada: o log do meowcaller (`peer accepted outgoing call`, `rekeyed media to answering device`, `first RTP decoded`) fica mudo porque o logger dele é `zerolog.Nop()`; para vê-lo seria preciso reconstruir a DLL passando `meowcaller.WithLogger` (feito em `instalarChamadas`). Testes em `test_chamadas_whatsapp.py`. Não visto no app real.

- DLL das chamadas (`docs/neonize/chamadas-calls.go`, recompilada em `C:\github
eonize-build`): o log do meowcaller, que era `zerolog.Nop()`, passa a ir para o log do cliente (`whatsmeow.Client.Chamadas`, nível WARN para aparecer no `aurora_social.log`, prefixo `chamadas:`; mensagens repetidas só nas 8 primeiras vezes e depois a cada 200). Linhas novas do próprio `calls.go`: chamada criada, cada fase com o tempo, "som do outro lado chegou (primeiro RTP)", encerrada com o motivo, e a cada 5 s os quadros que passaram do outro lado e do microfone (`recebidos`/`enviados`), mais `ligando para…` e as falhas de ligar e atender. Telefones e endereços saem só com os 4 últimos dígitos (`mascarar`). `registrar` usa um mapa `chamadasLogs` sob `chamadasMu` (não toca no mapa `clients`, que o Go não deixa ler e escrever ao mesmo tempo). Só a DLL muda; os `.py` saem iguais. Compilou e carrega, com as mesmas exportações; nenhuma chamada real foi feita com ela.

## 2026.10.25.0

- Tipo de conversa "Menções e respostas" (`FILTROS_TIPO` "citacoes", depois de Não lidas): grupos com mensagem não lida que me menciona ou responde a uma mensagem minha. `Conversa.citacoes` (coluna nova `conversas.citacoes`, esquema 12) com `contar_nova(cita_voce)` (zera a contagem velha quando não havia nada por ler) e `tem_citacao_nao_lida()` (`min(citacoes, nao_lidas) > 0`, então não precisa zerar nos vários lugares que zeram `nao_lidas`). WhatsApp: `_responde_a_mim` marca `citou_voce` também nas respostas (antes só as menções ficavam marcadas; a resposta só era vista pela janela na hora do som) e conta no `_ao_mensagem`. Telegram: conta ao vivo e, ao atualizar as conversas, usa o maior entre o guardado e `unread_mentions_count` do diálogo (cobre as de antes). Sem retroativo no WhatsApp, a pedido. Testes em `test_nucleo.py`. Não visto no app real.
- Segundo plano: `Janela._esconder_na_bandeja` passa a `Iconize(True)` em vez de `Hide()`, então o botão fica na barra de tarefas (o ícone da bandeja continua). `_mostrar_da_bandeja` já restaurava janela minimizada. Abertura com `--segundo-plano` faz `Iconize(True)` antes de `Show()` (em vez de não mostrar), para abrir minimizada sem tomar o foco; isso não foi visto no Windows real. Menu Ferramentas: "Minimizar a janela e continuar em segundo plano". Textos da opção `segundo_plano`, do guia e das novidades ajustados. Substitui o comportamento anterior (sem opção para os dois).
- Apagar a conversa de um grupo e escolher "Apagar aqui e no celular": o aviso `deleteChat` faz o celular tirar a conta do grupo, e o diálogo não dizia isso. `Janela._apagar_conversa` agora mostra, só para `conv.tipo == "grupo"`, um segundo diálogo de alerta ("Apagar também no celular fará você sair do grupo X. Quer continuar?", Não é o padrão); Não cancela tudo, sem apagar nada. Conversas individuais ficam como estavam. Que o celular saia do grupo ao receber o `deleteChat` é o que o responsável observou; o código não chama `leave_group` nesse caminho. Não testado no app real.

- Lista de conversas: quinto item, "Reações às minhas mensagens" (`lista_conversas.ITENS` "reacoes", desligado por padrão). `Janela.reacoes_novas` (chave -> contagem, só na sessão) soma em `_ev_atualizada` cada reação de outra pessoa a uma mensagem minha em conversa que não está aberta, e zera em `_abrir_conversa`. `rotulo(c, valor, previa, reacoes)` mostra "1 reação nova à sua mensagem" / "N reações novas às suas mensagens". `normalizar` passa a pôr desligado o item novo que falta no valor guardado (quem já tinha a lista salva não vê a linha mudar). Testes em `test_lista_conversas.py` e `test_janela.py`. Não visto no app real.
- Lista de conversas: sexto item, "Quem reagiu às minhas mensagens" (`quem_reagiu`, desligado por padrão). `Janela.quem_reagiu` (chave -> [(quem, emoji)], uma entrada por pessoa, a última reação vale) é preenchida junto com `reacoes_novas` e zerada em `_abrir_conversa`. `texto_de_quem_reagiu`: "Ana reagiu com 👍", "Ana (👍) e Bia (❤) reagiram", com "e mais N" depois de três. `rotulo(..., quem_reagiu)`. Não visto no app real.
- Chamadas com o Aurora Social fora da janela (relato: atendida em segundo plano, as pessoas não se ouviam). Causa não reproduzida; hipóteses tratadas: (1) `midia/prioridade.py`: durante a chamada (`Janela._ev_chamada` → `chamada_em_curso(c.ativa)`) o processo sai do modo de eficiência/EcoQoS e do corte do relógio fino (`SetProcessInformation` `ProcessPowerThrottling`), pede `timeBeginPeriod(1)` e `SetThreadExecutionState` (o computador não suspende); as threads de som entram no grupo MMCSS "Audio" (`thread_de_audio`). Tudo em melhor esforço e só no Windows. (2) `chamadas_whatsapp`: microfone ou saída que não abre cai no padrão do Windows (`_abrir`); erro do som ou da DLL não encerra mais as threads (`LIMITE_DE_FALHAS` seguidas; antes um único `escrever_quadro` falho encerrava o envio para sempre, e uma exceção ao abrir deixava a chamada muda dos dois lados sem aviso); o log passa a dizer qual dispositivo abriu e quantos quadros foram enviados e tocados. Testes em `test_prioridade.py` e `test_chamadas_whatsapp.py`. Não visto no app real.
- Corrigido (relato): áudio ou mensagem de voz que o autor apagou para todos continuava tocando no WhatsApp. O evento de apagar (`REVOKE`) só limpava o texto e marcava `apagada`; o tipo continuava voz e o arquivo baixado ficava no disco, então Enter, Control O, a sequência de áudios e Control S ainda o abriam (só o menu de contexto olhava `apagada`). Agora `Janela._abrir_midia` recusa mensagem apagada ("Esta mensagem foi apagada pelo autor."), `_genero_ia` devolve vazio (sem transcrever ou descrever), `_tocar_proximo_audio` pula e `_salvar_midia` ignora. Ao chegar o evento (`_ev_atualizada`, motivo "apagada"), `_descartar_midia_apagada` para o áudio que toca dela e `limpeza.apagar_midia_da_mensagem` apaga o arquivo e a ficha da mídia, mantendo a mensagem marcada como apagada (sem registrar como "limpa"). No Telegram a mensagem apagada já saía inteira, com a mídia. Arquivos de mensagens apagadas antes desta versão ficam no disco, mas não abrem mais. Testes em `test_janela.py` e `test_limpeza.py`.

## 2026.10.24.2

- Corrigido: as mensagens enviadas no WhatsApp chegavam ao destinatário com o selo "IA" e botões de avaliação. O neonize põe o nó `<bot biz_bot="1"/>` em toda mensagem de conversa privada (`shouldAddBotNode`, em `goneonize/main.go`); `ProvedorWhatsApp._uma_conexao` agora define `NEONIZE_BOT_TAG=off` antes de criar o cliente, o que desliga o nó sem recompilar a DLL (a original 0.5.2 já tem a chave).
- Corrigido: Deixar de seguir e Silenciar o canal não faziam nada no Telegram. `ProvedorTelegram` não tinha `administrar_canal`, e o padrão de `Provedor` respondia que a conta não gerencia canais. Agora `_administrar_canal` usa `channels.LeaveChannelRequest` (ou `delete_dialog` fora de canais) e `account.UpdateNotifySettingsRequest`. Depois de deixar de seguir, `ControleDetalhes._manter_ou_apagar_canal` pergunta (Não é o padrão) se mantém o canal na lista ou apaga a conversa e as mensagens locais (`Janela._remover_conversa_local`). Teste com cliente simulado; não verificado com conta real.

## 2026.10.24.1

- Menu Ajuda: `pagina_projeto` (abre `PAGINA_DO_PROJETO`, o GitHub Pages do projeto) e `feedback` (abre `PAGINA_DE_RELATOS`, o formulário `site/relatar.html`), por `Janela._abrir_na_internet` (`webbrowser.open`; se não abrir, mostra o endereço). Slots de atalho sem combinação. Testes `test_menu_ajuda_abre_a_pagina_do_projeto_e_o_feedback` e `test_sem_navegador_o_endereco_e_mostrado`.
- Marcar a conversa como lida sem abri-la. `Janela._marcar_conversa_lida` (conversa em foco ou a do menu de contexto) e `_avisar_leitura`, que chama `marcar_como_lida` do provedor (o WhatsApp manda o recibo de leitura das últimas não lidas, como ao abrir) e zera `nao_lidas`; só avisa quando não há não lidas. Item "Marcar como lida" em `_opcoes_da_conversa` (antes de Arquivar), "Marcar N conversas como lidas" na seleção em massa (`_massa_conversas("lidas")`) e o slot de atalho `marcar_lida` no menu Conversas, sem combinação de fábrica. Testes `test_marcar_conversa_como_lida_*`, `test_menu_de_contexto_da_conversa_tem_marcar_como_lida`, `test_slot_de_atalho_de_marcar_como_lida_*`, `test_selecao_em_massa_marca_como_lidas`. Não visto no app real.
- Ferramentas de grupo do WhatsApp (auditoria contra o WinZapp: faltavam pedidos de entrada, foto do grupo, convite com QR Code, entrar por link digitado e adicionar uma pessoa a um grupo pela conversa dela). Provedor: `pedidos_de_entrada` (`get_group_request_participants` -> `[{id, nome, telefone, quando}]` do mais antigo ao mais novo), `responder_pedidos(cid, ids, aprovar)` (usa `client.update_group_request_participants(jid, [JID...], ParticipantRequestChange.APPROVE|REJECT)`, que só existe na DLL de teste `0.5.2-winzapp-teste.2`: sem a função (`hasattr`) a mensagem diz que precisa da DLL de teste nova; itens com `Error` na resposta são contados e a exceção vira "O WhatsApp não aceitou"), `foto_do_grupo` (`get_profile_picture` + download do endereço), `administrar_grupo(..., "foto", bytes)` (`set_group_photo`; a foto vem de `nucleo/perfil.preparar_foto`), `grupos_que_administro` (`get_joined_groups`, sem comunidades) e `administrar_grupo(..., "adicionar", "id@servidor")` (aceita o endereço da conversa, não só telefone). `_jid_do_convite` aceita `msg=None` para entrar só pelo código. Sinalizadores `PEDIDOS_DE_ENTRADA`, `FOTO_DO_GRUPO`, `LISTA_GRUPOS_ADMIN` e `ENTRA_POR_LINK` em `Provedor` (falso) e `ProvedorWhatsApp` (verdadeiro); o Telegram usa os padrões.
- Interface: `interface/grupo_extras.py` (`DialogoPedidos`, lista de seleção múltipla com Aprovar, Recusar e Atualizar; `DialogoConvite`, link, QR, copiar, salvar PNG e trocar) e `nucleo/grupo.py` (rótulos, `png_do_qr` com segno, `extensao_da_imagem`, `codigo_do_convite`). Detalhes do grupo: "Ver a foto do grupo" e, para administradores, "Pedidos de entrada"; Administrar grupo: "Link de convite e QR Code" (substitui "Link de convite" e "Revogar o link de convite", agora dentro da janela do convite), "Trocar a foto do grupo" e "Pedidos de entrada"; detalhes da conversa com uma pessoa: "Adicionar a um grupo". Menu Novo: "Entrar em um grupo por link" (`Janela._entrar_por_link`, sem atalho). Sem opção nova em `config.OPCOES`: nada aqui é ajustável. Testes: `test_grupo_extras.py`, `test_grupo_extras_janela.py` e `test_entrar_em_grupo_por_link_*` em `test_janela.py`; `wx_falso` ganhou `LB_EXTENDED`, `FD_*` e `SetName`. Não viável agora: modo de aprovação de entrada e "só administradores adicionam" (o `GroupInfo` do neonize não tem esses campos nem há função que os mude). Não verificado ao vivo.
- "Não consegui consultar o GitHub" agora diz o motivo (`atualizacao.motivo_da_falha`): limite de consultas do GitHub por endereço de internet (HTTP 403 ou 429, comum em rede compartilhada), certificado não confiável (data e hora do computador ou antivírus), tempo esgotado, DNS ou resposta inesperada; o log registra a causa. Quando a API recusa, `atualizacao._pelo_site` descobre a versão mais nova pelo endereço `releases/latest` do próprio site do GitHub (sem o limite da API) e monta os endereços do zip e do hash; as novidades dessa versão, nesse caso, só na página dela. Motivo: relato de um usuário da 2026.10.21.0 que não conseguia atualizar por Ajuda, Verificar atualizações ("não conectou ao GitHub"); a causa exata dele não foi vista.
- `ferramentas/publicar.py --publicar` cria a Release comum (`--latest`); `--prerelease` cria o pré-lançamento (antes era o contrário, com `--final`, que continua aceito e não faz nada).

## 2026.10.24.0

- Excluir conta: `DialogoContas._clicou_excluir` não desabilita mais Excluir e Renomear quando não sobra conta (fecha o diálogo antes), devolve o foco à lista quando sobra e `Janela._gerenciar_contas` põe o foco em `lista_conv` ao fechar; antes o foco ficava num botão desabilitado e o NVDA dizia "janela indisponível". Não verificado com leitor de tela.
- Atualização com "Continuar em segundo plano": `Janela._atualizacao_pronta` marca `_saindo` antes de `Close()` (senão `_ao_fechar` vetava e só escondia na bandeja, e `atualizador.aplicar` nunca rodava); desfaz a marca se a pessoa desistir de fechar.

## 2026.10.23.1

- IA de texto: tom, tradução e resumo das não lidas. `catalogo.TONS`/`IDIOMAS`; `prompts.TRADUZIR` e `_TOM` (o tom vale ao redigir); `preparar_texto`/`executar_texto`/`executar_texto_em_ordem` ganham `tom` e `destino`. Opção `ia_tom` (Inteligência artificial); `ia_idioma_traducao` guarda o último idioma. Janela: `_ia_redigir(escolher_tom=)`, `_ia_traduzir_caixa`, `_ia_traduzir_mensagem`, `_ia_resumir_nao_lidas` (usa `marcador_n` ou `nao_lidas`; só manual) e `_escolher_da_lista`; slots `ia_redigir_tom`, `ia_traduzir`, `ia_traduzir_msg`, `ia_resumir_nao_lidas`. Testes em `test_ia.py` e `test_janela.py`.
- IA para redigir, resumir e corrigir textos. Tarefa nova `texto` em `nucleo/ia/catalogo` (todos os provedores aceitam; `MAX_TOKENS`/`MAX_CARACTERES`/`MAX_ENTRADA_TEXTO`), `prompts.instrucoes_de_texto`/`pergunta_de_texto` (CORRIGIR, REDIGIR, RESUMIR_MENSAGEM, RESUMIR_CONVERSA; o texto é dado, não instrução), `provedores.montar_pedido_de_texto` (pedido só de texto nos cinco dialetos) e `servico.executar_texto`/`executar_texto_em_ordem` (mesma ordem, modelos alternativos e passagem ao próximo provedor da mídia). `Janela._ia_texto` junta ordem, chave, consentimento próprio (`ia_consentimento_texto`, separado do de mídia) e thread; corrigir e redigir trocam o texto da caixa (`SelectAll` + `WriteText`, Control Z desfaz) e, se a caixa mudou durante a espera, mostram o texto numa janela; redigir leva as últimas `MENSAGENS_DE_CONTEXTO` (12) como contexto; resumir mostra em `dialogos.mostrar_texto`. Submenu Mensagem, Inteligência artificial, com slots `ia_corrigir`, `ia_redigir`, `ia_resumir_msg` e `ia_resumir_conv` sem atalho. Testes em `test_ia.py` e `test_janela.py`. Não testado com um provedor real.
- Opção `digitar_na_lista` (Interface; `pular` padrão, `campo`): `Janela._digitou_na_lista` (EVT_CHAR das listas de conversas e mensagens) com `campo`, leva o caractere imprimível sem Control/Alt ao campo de busca (conversas) ou à caixa de mensagem (mensagens, com conversa aberta e fora do modo de seleção); senão faz `Skip` e vale a busca por inicial do Windows. Testes `test_digitar_na_lista_*`. Não verificado ao vivo com leitor de tela.
- Rótulo "Salvar cópia da mídia..." trocado por "Salvar a mídia em um arquivo..." (menu Mensagem, contexto, detalhes e visualizadores), para não confundir com copiar.
- Dispositivos de som (saída e microfone) para tocar, gravar e ligar. `midia/dispositivos.py`: a escolha vive em um estado comum (`definir`, `microfone`, `saida`; vazio = padrão do Windows), a lista vem do sounddevice na API padrão sem o "Mapeador de som" e sem repetidos (`listar`), e `parecem_o_mesmo` casa um nome cortado com o completo (o Windows corta em 31 letras; a soundcard e o NTgCalls dão o completo). `Reprodutor._saida_padrao` abre o `OutputStream` com `device=indice_da_saida()`; `FonteMicrofone` usa `indice_do_microfone()`; `FonteSomInterno` escolhe, entre `sc.all_speakers()`, a saída escolhida para o loopback; `chamadas_telegram._escolher` aceita o nome por prefixo. `interface/dispositivos.py` tem a janela (duas listas, "Padrão do Windows" primeiro) e o item de menu Mídias `dispositivos_som` é um slot de atalho sem combinação. A escolha reaproveita as chaves `chamada_microfone` e `chamada_saida`, então a janela da chamada e a nova janela mostram o mesmo; `_escolher_dispositivos` também troca ao vivo se há chamada em curso, e a janela principal chama `dispositivos.definir` ao abrir. Testes: `testes/test_dispositivos.py` e, na janela, `test_escolher_dispositivos_*` e `test_slot_de_atalho_dos_dispositivos_de_som_*`. Não testado com hardware: ouvir/gravar em outro dispositivo.
- Pergunta depois do Não na janela de versão nova, com dois botões: "Não me avise mais sobre essa versão" e "Talvez mais tarde" (a janela em si não mudou: texto somente leitura com as novidades, Sim e Não). `nucleo/atualizacao.deve_avisar_ao_abrir(lancamento, ignorada)`: ao abrir, avisa de uma versão mais nova que a instalada a cada abertura, até a pessoa atualizar ou responder Sim à pergunta; `atualizacao_ignorada` (config) guarda a versão e uma versão mais nova que ela volta a avisar. Substitui `atualizacao_avisada`, que fazia o aviso automático uma única vez por versão. `interface/atualizacao.perguntar_nao_avisar(pai, versao)` é um `wx.MessageDialog` Sim/Não com os rótulos trocados (`SetYesNoLabels`) e "Talvez mais tarde" como padrão, e `texto_da_pergunta` monta o texto; ela só é feita quando a escolha é "nao" (fechar a janela com Esc conta como Não); instalar limpa a escolha e abrir a página de download não a muda. Em Ajuda, Verificar atualizações a janela sempre abre, e escolher "Talvez mais tarde" volta a avisar. A descrição da opção `verificar_atualizacoes` foi reescrita. `test_aviso_ao_abrir_repete_ate_atualizar_ou_marcar_nao_avisar`, `test_pergunta_depois_do_nao_diz_a_versao_e_as_duas_respostas` e, na janela, `test_atualizacao_talvez_mais_tarde_*`, `test_atualizacao_nao_me_avise_mais_*` e `test_atualizacao_so_pergunta_quando_a_escolha_e_nao`.
- Gravar o som do computador junto com o microfone. `midia/gravador.py`: origem `SOM_E_MICROFONE` e `FonteMista` (loopback do WASAPI somado ao microfone: `misturar` reamostra o bloco do microfone para o do som, soma e limita a -1..1); `Gravador(microfone_ligado=)` e a propriedade `microfone_ligado`, que liga e desliga o microfone com a gravação em andamento (desligado, o fluxo segue aberto e é descartado); sem microfone a mistura grava só o som e `aviso`/`microfone_disponivel` dizem isso. `interface/dialogos.gravar_voz(microfone=)`: caixa "Gravar também o &microfone" na janela de gravação (None = sem caixa). A janela do som do computador usa `SOM_E_MICROFONE` com a caixa vinda da opção nova `gravar_som_com_microfone` (Mídias, padrão ligada); o atalho `gravar_som` (Ctrl+Shift+S) segue só com o som e o novo `gravar_som_mic` (Ctrl+Shift+B) grava os dois, sempre com o microfone. Testes: `test_misturar_*`, `test_microfone_liga_e_desliga_durante_a_gravacao`, `test_sem_microfone_a_mistura_grava_so_o_som_e_avisa` e, na janela, `test_janela_do_som_respeita_a_opcao_do_microfone`, `test_atalho_do_som_com_microfone_*`. Não testado com hardware real: a mistura do som interno com o microfone depende de uma saída de som e de um microfone no computador.
- Busca periódica do estado do app no Aurora Social. `ProvedorWhatsApp._iniciar_busca_periodica` (um laço `estado-busca-periodica`, aberto ao conectar) chama `_buscar_mudancas_de_estado` a cada 90 s: `fetch_app_state` de `regular_low` e `regular_high`, que carregam arquivar, fixar, silenciar, favoritar, trancar, ler e apagar mensagem. O que o aviso ao vivo deixar passar chega com atraso em vez de não chegar. Pula a coleção que já está em reparo, para não acumular pedidos ao celular, e não busca desconectado. A ponte do WinZapp faz o mesmo a cada 60 s e a cada list-chats. `test_busca_periodica_do_estado_pula_a_colecao_em_reparo`.
- Estado do app que o celular não devolve: o pedido de cópia (`request_app_state_recovery`) só tem resposta com o WhatsApp aberto na tela do iPhone e `_recuperar_colecao` desistia depois de 90 s (log de 23/10 19:45: `o celular não respondeu ao pedido do estado regular_low`), deixando as mudanças do celular sem chegar até o reinício. Agora, sem resposta, `_tentar_de_novo` (um laço por coleção, `estado-nova-tentativa`) confere a cada 180 s se a coleção já voltou e, se não, pede a cópia de novo, até 20 vezes (cerca de uma hora). O log diz `estado X voltou a sincronizar (tentativa N)`, `estado X recuperado com a cópia do celular` ou `desisti de recuperar o estado X`. A fala de aviso agora diz que ele tenta de novo a cada poucos minutos. `test_estado_fora_de_sincronia_tenta_de_novo_ate_o_celular_responder`.
- O estado do app (arquivar, fixar, lida...) que sai de sincronia no meio do uso é reparado sozinho. Com outro aparelho conectado também escrevendo no estado (como a ponte do WinZapp), a coleção `regular_low` do Aurora Social deu `Failed to sync app state after notification: failed to decode app state regular_low patches: failed to verify patch v29: mismatching LTHash` (log de 23/10 19:35) e as mudanças feitas no celular, como arquivar, deixaram de chegar até o próximo reinício, que é quando `_conferir_estado` rodava. O ouvinte do registro do whatsmeow (`_ouvir_falhas_do_pareamento`) agora reconhece esse erro (`colecao_fora_de_sincronia`) e chama `_reparar_em_segundo_plano`, que roda `_reparar_colecao` numa thread, no máximo uma vez a cada 120 s por coleção. `test_erro_de_estado_fora_de_sincronia_numa_notificacao_e_reconhecido` e `test_reparo_do_estado_nao_se_repete_antes_do_intervalo`.
- Trancar e destrancar conversas só pelo celular. Saíram o item de menu "Tra&ncar ou destrancar a conversa", o atalho, a opção da seleção em massa, o item do menu de contexto e `Janela._trancar_conversa`. Ficam o tipo Trancadas, o código secreto (`codigo_trancadas`, `trancadas_exigir_codigo`) e o aviso `ChatLockEv` do celular (`_ao_trancar`). `trancadas_locais`, que guardava a tranca feita aqui, é esvaziada ao carregar a lista e essas conversas voltam a destrancadas, porque o celular é quem manda.
- Ler uma conversa no celular zera as não lidas no Aurora Social mesmo com a confirmação de leitura ligada. Nesse caso o celular avisa os outros aparelhos com um recibo de leitura comum (tipo `READ`) cujo `MessageSource.IsFromMe` é verdadeiro, e `_ao_recibo` só tratava o tipo `READ_SELF`: o recibo com remetente eu caía em `if estado is None or origem.IsFromMe: return` e sumia (visto no log da ponte do WinZapp de 23/10 18:23, 36 recibos `read` com o próprio identificador como participante). Agora `READ` e `PLAYED` com `IsFromMe` valem como lida e ouvida por mim. `test_ler_no_celular_chega_como_recibo_de_leitura_meu` e `test_leitura_de_quem_recebeu_minha_mensagem_nao_zera_as_nao_lidas`.
- Arquivar e desarquivar uma conversa do WhatsApp no Aurora Social agora avisa o celular. `ProvedorWhatsApp.arquivar_conversa` manda o aviso de estado `archive` (coleção `regular_low`, versão 3, `ArchiveChatAction` com `lastMessageTimestamp` da conversa), do mesmo jeito que `fixar_conversa` e `silenciar_conversa`; antes só valia no Aurora Social (a fala dizia "só no Aurora Social"). `testes/test_provedor_whatsapp.py::test_arquivar_e_desarquivar_aqui_avisa_o_celular`.
- Bloquear e desbloquear pessoas e a lista de bloqueados. `Provedor.PODE_BLOQUEAR`, `bloqueados()` -> `[(id, nome, telefone)]`, `esta_bloqueado(conversa_id)` e `bloquear(conversa_id, bloquear=True)`; os erros vêm como `ErroBloqueio` (texto para a pessoa). WhatsApp: `get_blocklist` e `update_blocklist` do neonize; a lista pode guardar o LID, então a comparação passa pelo número (`_numero_do_jid`) e o desbloqueio usa o endereço que consta na lista. Telegram: `contacts.GetBlockedRequest` (paginado), `GetFullUserRequest(...).full_user.blocked`, `BlockRequest` e `UnblockRequest`; só ids de usuário (positivos). `interface/bloqueados.py`: `GerenciadorBloqueados` (lista das contas juntas, Desbloquear, Bloquear alguém, Atualizar) e `alternar` (confere, pergunta e inverte), sempre fora da thread da interface. Menu Contatos: "Contatos bloqueados..." e "Bloquear ou desbloquear a pessoa desta conversa..."; menu de contexto da conversa privada: "Bloquear ou desbloquear...". Testes em `testes/test_bloqueados.py` e `test_janela.py`.
- Enquete de canal do WhatsApp (`@newsletter`): `_votar_enquete` não tenta mais votar, avisa que o Aurora Social ainda não vota nelas. O log de 23/10 13:44 mostrava `BuildPollVoteError: original message secret key not found`: mensagens de canal não têm a chave secreta das enquetes comuns e o neonize não tem voto de canal.
- Lista de conversas configurável (nome, serviço, não lidas e trecho da última mensagem; ligar, desligar e ordem). `nucleo/lista_conversas.py` (sem wx): `ITENS`, `normalizar`, `ativos`, `alternar` (recusa o último ativado), `mover`, `rotulo` (fixada e silenciada vêm sempre depois do serviço, ou do nome; sem nada a mostrar vale o nome), `previa_da_mensagem` (80 caracteres, "Você:" e o autor nos grupos) e `padrao()` (trecho desligado, para a leitura de hoje não mudar). Valor guardado em `lista_conversas` (`{ordem, ocultos}`), no backup (`EXTRAS`, validado por `opcoes_validas`) e aplicado por `_aplicar_opcao`. `Banco.ultimas_mensagens()` (uma consulta; lida em segundo plano só quando o trecho está ligado) e `Janela.previas` (atualizada em `_ev_nova` e em `_ev_atualizada`). `modelos.rotulo_conversa` passa a delegar. `interface/lista_conversas.py` (`DialogoListaConversas`, usado pela janela de configurações, com valor pendente em `ModeloConfiguracoes.lista_pendente`, e pelo menu Exibir, com efeito imediato) e o botão "Lista de conversas" na categoria Interface. Menu Exibir, submenu "Lista de conversas": uma caixa por informação, "Ordem das informações..." e "Restaurar o padrão". Testes em `testes/test_lista_conversas.py` e `test_janela.py`.
- Editar o próprio perfil. `Provedor.PODE_EDITAR_PERFIL`, `PERFIL_SOBRENOME`, `meu_perfil()` -> `{nome, sobrenome, recado}` e `salvar_perfil(mudancas, foto)` -> `(feitos, [(campo, motivo)])`; `ErroPerfil` (texto para a pessoa) só quando nem tentou. WhatsApp: `get_me().PushName`, `get_user_info(eu).UserInfo.Status`, `set_profile_name`, `set_status_message` e `set_profile_photo`, um passo de cada vez para dizer qual falhou. Telegram: `GetFullUserRequest(InputUserSelf).about`, `account.UpdateProfileRequest` (só os campos que mudaram; `None` não altera) e `photos.UploadProfilePhotoRequest` com `upload_file`. `nucleo/perfil.py` (sem wx): limites por serviço, `mudancas`, `validar`, `resumo` e `preparar_foto` (OpenCV: recorta o centro em quadrado, 640 px, JPEG 90; lê nomes com acento via `np.fromfile`). `interface/perfil.py` (`DialogoPerfil`) e o fluxo em `Janela._editar_perfil` (lê em segundo plano, valida, reabre a janela com o digitado se houver problema e grava em segundo plano). Menu Ferramentas: "Editar o meu perfil...". Sem remover foto. Testes em `testes/test_perfil.py` e `test_janela.py`.
- Corrigido o voto em enquete do WhatsApp: o `MessageInfo` do `build_poll_vote` só levava `MessageSource` e `ID`, e o neonize (protobuf com campos obrigatórios) recusava com `EncodeError`. `whatsapp.info_da_mensagem` preenche todos os campos (os JIDs vazios também). O log de 23/10 13:27 mostra as duas falhas; o cliente falso dos testes não serializava, por isso não aparecia (teste novo serializa de verdade).
- Mídia e documento enviados como resposta. `Provedor.enviar_arquivo(conversa_id, anexo, legenda, resposta_a, mencoes)`: o WhatsApp monta a mídia à mão com o `ContextInfo` da citação (`_contexto_da_resposta`, tirado de `_mensagem_de_texto`, que agora o reutiliza) e o Telegram passa `reply_to`. A mensagem local já mostra a resposta; a resposta só é limpa depois do último anexo colado, e o texto que sobrar vai como mensagem de texto, ainda citando. O aviso "A mídia vai sem citar a mensagem respondida" saiu. Resposta a status continua só de texto. Não verificado nos serviços reais: só testes com clientes simulados.
- Menção (@) em grupo. `nucleo/mencoes.py` acha e troca os trechos "@Nome" do texto. Na caixa, um @ digitado no começo ou depois de espaço, numa conversa de grupo, abre `dialogos.escolher_membro` (filtro + lista); os membros vêm de `detalhes_do_grupo` (thread própria, guardados por conversa). Ao enviar, `enviar_texto` e `enviar_arquivo` recebem `mencoes=[{id, nome, usuario}]`: o WhatsApp troca "@Nome" por "@número" e põe o JID em `mentionedJID` (a mensagem guardada mantém o texto digitado); o Telegram troca por "@usuario" quando a pessoa tem e, senão, usa `InputMessageEntityMentionName`. Não verificado nos serviços reais.

## 2026.10.23.0

- Minha mensagem de voz (ou áudio) tocada por quem recebeu passa a ter o estado **reproduzida**, depois de enviada, entregue e lida: a linha da lista, lida ao passar pela mensagem, e "Estado" nos detalhes dizem o estado mais avançado (`modelos.REPRODUZIDA`, no WhatsApp pelo recibo de tipo 6 e pelo histórico). Nos detalhes de uma conversa com uma pessoa a linha do recibo diz "Reproduzida a ..." (antes "Ouvida"). Ao abrir o banco, as mensagens minhas que já tinham o recibo de reproduzida guardado (e ficaram como "lida") passam a "reproduzida" (`Banco._atualizar_esquema`, uma vez e sem custo depois). O log passa a registrar "recibo de reproduzida" e os recibos de tipo desconhecido que ignora, para investigar se o WhatsApp não mandar o recibo (a pessoa pode ter a confirmação de leitura desligada). No Telegram não há esse aviso para quem envia.
- Texto do campo "Para" (Nova mensagem e Nova chamada) e dos participantes de um grupo novo: pede o telefone no formato internacional (+55 51 99999 8888) e diz que, no Brasil, só o DDD e o número também serve. Conferido em `modelos.normalizar_telefone`: sem o `+`, com 10 ou 11 dígitos assume `+55`; com `+` vale o número como está (outros países exigem o `+`). Os participantes de grupo novo agora passam pela mesma normalização (antes o WhatsApp usava os dígitos como vieram e o Telegram punha só um `+`).
- Nova mensagem só escolhe a pessoa (`contatos.DialogoEscolherPessoa`, que a Nova chamada também usa) e abre a conversa com ela, com o foco na caixa de digitar; a janela com o campo de texto limitado saiu (junto com a colagem de mídia dentro dela). Enter no campo Para sem ninguém na lista vale o que foi digitado (telefone ou @usuário). Gerenciar contatos ganhou o campo "Buscar contato" (nome sem acento nem maiúscula, ou parte do telefone).
- Telegram sem pedir "api id" e "api hash" a quem instala. `ferramentas/empacotar.py` grava `aurora_social/_credenciais.py` (fora do git) com as credenciais do projeto, tiradas de `AURORA_SOCIAL_API_ID` e `AURORA_SOCIAL_API_HASH`, da configuração deste computador ou do arquivo dos testes, empacota e apaga o arquivo. `config.credenciais_telegram` usa primeiro as embutidas (`credenciais_embutidas`), depois as da configuração e só então a janela pergunta. Sem credenciais na hora de empacotar, o script avisa. Observação: as credenciais ficam dentro do executável, como em outros clientes de código aberto; como todos compartilham o mesmo api id, o Telegram pode limitar o conjunto se alguém abusar.
- Áudio que não é gravação direta (encaminhar uma voz, colar um .ogg) aparecia como enviado e nunca chegava. No log de 22/10 os dois envios eram `audio ... 50176 bytes`: mensagem de áudio comum (`PTT` desligado) com o tipo `audio/ogg`, sem `codecs=opus`. A causa provável (não confirmada com o celular) é esse tipo: o WhatsApp aceita o envio e o destino descarta. Agora `envio.preparar` manda Ogg com Opus como áudio com `audio/ogg; codecs=opus` (também o WAV/FLAC convertido), Ogg que não é Opus (Vorbis) vai como documento, e a duração de M4A vem do cabeçalho MP4. Encaminhar uma voz que não é Ogg/Opus deixa de falhar: segue como arquivo. O log do envio passa a dizer o tipo e a duração enviados.
- Menu reorganizado. Novo primeiro submenu, **Novo**: Nova mensagem, Nova chamada, Nova enquete, Novo contato, Novo status ou história, Nova conta, Novo grupo, Novo canal e Nova comunidade (as chaves de atalho de `nova_msg`, `nova_enquete`, `postar_status` e `adicionar_conta` não mudaram; entram `nova_chamada`, `novo_contato`, `novo_grupo`, `novo_canal` e `nova_comunidade`, sem tecla). Novo submenu **Ir para**: lista de conversas, lista de mensagens, campo editável (era "Escrever mensagem", para não parecer uma mensagem nova), filtros de serviço ou conta e de tipo, e mensagem respondida. O menu **Contas** deixou de existir: Gerenciar contas e "Reconectar as contas" (era "Conectar as contas de novo") foram para o início de Ferramentas. Ordem: Novo, Ir para, Mensagens, Conversas, Contatos, Chamadas, Mídias, Exibir, Ferramentas, Ajuda. Nova chamada reaproveita a busca da Nova mensagem sem o texto (`DialogoNovaMensagem(com_texto=False)`) e Novo contato é o mesmo Adicionar de Contatos (`contatos.adicionar_contato`).
- Configurações reorganizadas. A categoria **Interface** junta "Mostrar status de presença no título da janela" (era "Mostrar o status no título da janela", renomeada para não se confundir com os status do WhatsApp), "Avisar chamadas do WhatsApp" e o botão **Conteúdo falado**, que abre uma janela com as caixas `falar_novas`, `falar_novas_outras_conversas`, `falar_novas_fora_do_aurora_social`, `confirmar_envio`, `falar_reacoes` e `falar_descricoes`. Nova categoria **Mensagens**, com o que era de Leitura e de Escrita. Avisos, Leitura e Escrita deixaram de existir. `Opcao` ganhou o campo `grupo` (um botão da categoria que abre as opções juntas; a busca continua achando todas); `ModeloConfiguracoes.grupos` e `opcoes_do_grupo` alimentam o botão (`DialogoGrupoOpcoes`), e o que se marca nele vale como pendente até OK ou Aplicar.
- Criar grupo, canal e comunidade (`nucleo/criar_conversa.py`, `interface/criar_conversa.py`, `Provedor.CRIA` e `Provedor.criar_conversa`). WhatsApp: `create_group` (com `GroupParent(IsParent=True)` para a comunidade, aprovação para entrar) e `create_newsletter`; a descrição do grupo entra por `set_group_topic`; a conversa nova já é registrada e publicada. Telegram: `CreateChannelRequest` com `megagroup` (grupo, com `forum` se pedido) ou `broadcast` (canal); participantes por `InviteToChannelRequest`. Nome de até 25 letras no WhatsApp (grupo e comunidade), 128 no Telegram. Só testado com serviços simulados: falta criar de verdade nos dois serviços.
- Grupos do Telegram com tópicos. O grupo é uma conversa só na lista (data e não lidas somam os dos tópicos) e cada tópico é uma conversa `<grupo>#<tópico>` ("Grupo › Tópico", Geral = 1) que a janela esconde da lista: ao abrir o grupo, `Janela._escolher_topico` pergunta o tópico e abre a conversa dele. Esc dentro de um tópico volta para a lista de tópicos do mesmo grupo (`_esc_da_conversa`), e Esc nela fecha o grupo. `GetForumTopicsRequest` traz os tópicos, os não lidos e se o tópico está fechado (somente leitura); as mensagens vêm de `iter_messages(reply_to=tópico)`, o Geral filtra o que é de outro tópico (`topico_da_mensagem`); enviar num tópico responde ao tópico; marcar como lido usa `ReadDiscussionRequest`; mensagem nova de um tópico que ainda não existe cria a conversa. Conversas comuns não mudam. Só testado com um Telegram simulado: falta ver ao vivo num grupo com tópicos (em especial o Geral, as respostas e o marcar como lido). Criar e renomear tópicos não está feito.
- A opção `enter_envia` ("Enter na caixa de digitar envia a mensagem") passa a vir **ligada**: Enter envia, como sempre foi, Shift Enter quebra a linha e Control Enter também envia. Desmarcada, só Control Enter envia e Enter quebra a linha. Isto substitui o padrão que entrou antes (Control Enter envia, Enter quebra); o resto do que aquela mudança trouxe (função de atalho `enviar_msg`, Enter passando pelo controle) continua.
- Sons: seis eventos novos na tela de Sons (`gravando`, `gravacao_parada`, `voto_enquete`, `voto_enviado`, `escondido`, `voltou`), com bip padrão, som no pacote Aurora Social (`ferramentas/gerar_sons.py`) e ligação no código. Gravar por atalho e a janela de gravação deixam de usar os sons de mensagem recebida e enviada (agora `gravando`, curto, e `gravacao_parada`, que de fábrica toca o som de enviada); a espera antes de gravar subiu de 0,3 para 0,4 s para o bipe não entrar na gravação. O voto de alguém numa enquete sua toca `voto_enquete` (no Telegram, que não diz quem votou, quando o total de votos sobe), o seu próprio voto toca `voto_enviado`, e esconder e trazer a janela de volta tocam `escondido` e `voltou`.
- Atalhos para funções que não tinham slot: "Pausar ou continuar a gravação por atalho" (`gravar_pausa`), "Descartar a gravação por atalho" (`gravar_descartar`) e "Personalizar os atalhos..." (`abrir_atalhos`, abre Configurações na categoria Atalhos). Todas nascem sem tecla, prontas para receber uma. Pausar a gravação por atalho deixa o trecho de fora (`Gravador.pausar`).
- Backup e restauração levam o mapa de atalhos personalizados (`atalhos`, parte Configurações): na volta só entra o que serve (função em texto, combinação que existe e pode ser atalho, na forma canônica, sem repetir a mesma combinação) e os menus e botões se atualizam na hora. "Abrir o Aurora Social ao entrar no Windows" nunca vem de um backup (é uma entrada do computador, com o caminho do programa dele).
- Enquetes do WhatsApp: os votos não somavam. Visto ao vivo no log: `voto em enquete que não consegui decifrar (TypeError)`. A causa é um erro do neonize 0.5.2: `DecryptPollVote` ficou fora da lista de funções da DLL cujo retorno vira `bytes`, e `decrypt_poll_vote` levanta `TypeError: expected bytes, LP_Bytes found`. `whatsapp.consertar_decifrar_voto` põe o tratamento que faltava (uma vez por biblioteca) e o log agora diz o motivo de um voto que não decifra. Votos dados antes desta correção não voltam: foram descartados.
- Enquetes, etapa 2: criar. Mensagens, "Criar uma enquete..." abre `interface/nova_enquete.py` (pergunta, opções acrescentadas com Enter, Remover e Mover, "Permitir várias respostas" e, no Telegram, "Votos anônimos"); `modelos.erro_da_enquete` valida (2 a 12 opções no WhatsApp, 2 a 10 no Telegram, 100 letras por opção, 255 na pergunta, sem repetição). WhatsApp: `build_poll_vote_creation` com `VoteType.SINGLE` ou `MULTIPLE` (o prazo das mensagens temporárias também vale: `com_expiracao` conhece `pollCreationMessage`); Telegram: `InputMediaPoll` com `Poll`. A enquete criada volta como mensagem enviada, com as opções já guardadas, e entra na lista como qualquer outra. Falhas viram aviso. Só testado com serviços simulados: falta criar e votar ao vivo nos dois serviços (no WhatsApp, em particular, confirmar que o neonize guarda o segredo das enquetes que o próprio Aurora Social cria, para decifrar os votos dos outros).
- Enquetes, etapa 1 (ver e votar; criar fica para a etapa 2). Os dados ficam em `extras["enquete"]` da mensagem (`modelos.enquete_de`: pergunta, opções, máximo de respostas, votos por pessoa, contagem do serviço, meus votos, encerrada, anônima). A linha da lista diz "enquete: pergunta, N opções, M votos, seu voto: X (Enter para ver e votar)"; Enter (ou Mensagens, Ver e votar na enquete) abre `interface/enquete.py`: opções com contagem e porcentagem numa `wx.CheckListBox`, Votar, Tirar meu voto, Atualizar e Ver quem votou. Telegram: `enquete_do_telegram` lê a enquete e os `PollResults`, `SendVoteRequest` vota, e `UpdateMessagePoll` mantém a contagem em dia (`Banco.mensagem_da_enquete` acha a mensagem pelo número da enquete). WhatsApp: `enquete_do_whatsapp` lê a pergunta e as opções; cada voto chega como `pollUpdateMessage` e `_tratar_voto` o decifra com `decrypt_poll_vote` (o neonize guarda o segredo da enquete ao recebê-la; o voto traz o SHA-256 de cada opção marcada, que vira a posição); `build_poll_vote` monta o nosso. Votos dados com o Aurora Social fechado chegam ao reconectar, como as mensagens; enquetes anteriores ao pareamento ou sem segredo guardado não decifram. Só testado com serviços simulados: falta ver ao vivo com uma enquete de verdade nos dois serviços.
- Enviar mensagem passa a ser Control Enter por padrão, como no Telegram Web e no Gmail; Enter quebra a linha. Nova função de atalho `enviar_msg` (menu Mensagens, "Enviar a mensagem digitada", Control Enter de fábrica, trocável) e nova opção `enter_envia` (Escrita, desligada): ligada, o Enter envia como antes. O Enter continua passando pelo controle (`EVT_TEXT_ENTER` decide: `_enter_na_caixa`), para o leitor de tela fechar a palavra. O Control Enter, que o campo de texto recebe antes da tabela de aceleração, é tratado em `_tecla_caixa`. O botão Enviar e as falas (edição, mídia colada) dizem a tecla em uso. Alt M deixou de ser reservado e a barra de menu virou apenas "Menu" (Alt sozinho já abre).
- Atalhos: Alt com uma letra (por exemplo Alt R) passa a ser aceito; só Alt M (abre o menu) e Alt E (botão Enviar) ficam reservados. A janela de escolher a combinação não tem mais letras de acesso nos botões, porque Alt R apertado ali acionava o botão Remover em vez de ser lido.
- "Falar de quem é o áudio que toca" (`falar_quem_toca`) saiu de Avisos e do menu Exibir e foi para Configurações, Mídias, logo antes das opções "Na sequência de áudios", com o nome "Ao tocar o primeiro áudio, falar de quem é e a duração". O comportamento é o mesmo.
- Chamadas de voz do WhatsApp deixam de ser uma opção experimental: saiu a caixa `chamadas_whatsapp` e o meowcaller liga sozinho antes de conectar sempre que a DLL do neonize o tiver (`WhatsApp._preparar_chamadas`). Sem a DLL de teste nada muda. A opção "Avisar chamadas do WhatsApp" passa a valer só quando o Aurora Social não consegue atender. "Depois de um áudio, tocar o próximo" voltou a se chamar "Sequência de áudios" (opção e item do menu Mídias).
- Saem de Avisos as opções "Som ao receber mensagem" (`som`) e "Som de chamada" (`toque_chamada`): cada som já se liga e desliga na tela de Sons. Quem as tinha desligadas fica com os eventos correspondentes (nova, nova_aberta, nova_grupo, toque, chamando) desativados nos pacotes (`pacotes_de_som.migrar_liga_desliga`, roda uma vez). O item "Som ao receber mensagem" do menu Exibir saiu junto.
- A caixa "Mostrar as teclas de atalho nos controles" passou da categoria Leitura para o topo de Configurações, Atalhos.
- Textos mais claros nos menus e nas configurações de mídias. As escolhas soltas ganharam título: Mídias, Quando baixar as mídias (Só quando eu abrir, Automaticamente ao receber) e Exibir, Como cada mensagem é lida. Itens renomeados, por exemplo: Enter em áudio -> Ao tocar um áudio: só tocar ou abrir o player; Áudios em sequência -> Depois de um áudio, tocar o próximo; Passo da velocidade -> Quanto a velocidade muda a cada vez; Limite do download automático -> Tamanho máximo do download automático; Confirmar downloads grandes -> Perguntar antes de baixar arquivos grandes. Na lista de atalhos, as escolhas agrupadas aparecem com o título (Quando baixar as mídias: Só quando eu abrir). As teclas aparecem em português (Seta para a esquerda, Seta para a direita, Seta para cima, Seta para baixo, Espaço) nos menus, nos botões, na tela de atalhos e na fala; a combinação guardada continua no nome em inglês (`atalhos.exibir` faz a troca). Os atalhos agora sempre valem por uma `wx.AcceleratorTable`; o nome vai depois do Tab do menu e, para as setas e o Espaço, que o wx não entende em português, entre parênteses no fim do texto.
- Regra fixa de envio de arquivos: o botão e o menu de anexar mandam sempre como documento (`envio.preparar(..., como_documento=True)`), nos dois serviços; o colado com Control V (`colado=True`) segue como mídia, convertendo o que dá (BMP e GIF parado viram PNG em `colagem._converter_imagem`; WAV e FLAC viram Ogg/Opus na hora do envio no WhatsApp) e, para foto, vídeo e áudio que não dá (HEIC, GIF animado, MKV, AVI, WEBM, WMV), mostra uma janela dizendo que vai como documento (`Anexo.sem_conversao`). Encaminhar e postar status não mudaram.
- WAV e FLAC no WhatsApp: o arquivo ia como mensagem de áudio (`audio/x-wav`), que o WhatsApp não toca, e o envio aparecia como feito sem chegar ao destino. Agora, pelo botão ou menu de anexar, o arquivo vai como documento; colado na caixa (Control V, `Anexo.colado`), é convertido para Ogg/Opus e vai como áudio comum (`envio.converter_para_opus`, que junta os canais do estéreo). Os tipos MIME de M4A (antes `audio/mpeg`) e AAC (antes `audio/vnd.dlna.adts`) também foram corrigidos. No Telegram nada mudou. Não verificado com um destinatário de verdade.

- Atalhos personalizáveis (`nucleo/atalhos.py`, `interface/atalhos.py`,
  `interface/teclas.py`). Todo item de menu entra num `Registro` (padrão tirado
  do rótulo) e aceita outra combinação, guardada em `config["atalhos"]` só
  quando difere do padrão. Configurações ganha a categoria Atalhos: busca por
  função ou tecla, lista no estilo da lista de eventos de som, Alterar (janela
  em que se aperta a combinação), Remover e Restaurar o padrão/todos. Tecla
  repetida é recusada com aviso e a opção de substituir (a outra função fica
  sem atalho); Enter, Esc, Tab, Control C/V/X/A/Z/Y, Alt F4 e letras soltas não
  servem. A opção `mostrar_atalhos` (ligada) escreve o atalho no nome dos itens
  de menu e dos botões; desligada, o nome fica limpo e uma
  `wx.AcceleratorTable` mantém os atalhos valendo.
- Gravar por atalho: Control Shift M (microfone) e Control Shift S (som do
  computador) iniciam a gravação e o segundo aperto para e envia a nota de voz
  na hora, sem janela; Esc, fechar a conversa ou fechar o programa descartam.
  Os botões e os novos itens "em uma janela" do menu Mídias continuam abrindo
  a janela de gravação.
- Segundo plano: a opção `segundo_plano` faz o botão de fechar esconder a
  janela e deixa um ícone na área de notificação (`interface/bandeja.py`,
  `wx.adv.TaskBarIcon`; menu Abrir e Sair). Sair de verdade é `_sair()`
  (menu, Control Q, botão Sair, menu do ícone). A função de atalho global
  "mostrar_janela" (sem tecla de fábrica) usa `RegisterHotKey`; se outro
  programa já a usa, o Aurora Social avisa. Uma segunda abertura do programa
  aciona um evento nomeado (`nucleo/instancia.py`) em vez de dizer que já está
  aberto, e a primeira mostra a janela.
- Abrir ao entrar no Windows: a opção `iniciar_com_windows` grava a chave
  `Run` do usuário (`nucleo/inicializacao.py`) com `--segundo-plano`; com o
  segundo plano ligado a janela nem aparece. Pelo código-fonte a entrada chama
  o `iniciar-aurora_social.bat`, que agora repassa os argumentos.
- Gravação de voz (`dialogos.gravar_voz`): a janela abre pronta, com o foco em "Gravar", e só começa a gravar quando a pessoa aperta o botão (antes começava sozinha). Gravando há "Pausar"/"Continuar" ao lado de "Parar de gravar"; `Gravador.pausar()`/`continuar()` mantêm a captura aberta e descartam o trecho da pausa. "Gravar de novo" volta ao início, sem começar sozinho. Só há teste automático do `Gravador`; a janela não foi vista no app real.

- Enter na caixa de digitar passa pelo controle, como no WinZapp: a caixa ganha `TE_PROCESS_ENTER` e o envio sai do `EVT_TEXT_ENTER`; o `_char_hook` só deixa o Enter seguir (`Skip`). Shift+Enter e Control+Enter quebram a linha em `_tecla_caixa`. O leitor de tela vê o Enter e fecha a última palavra digitada. Saem a opção `enter_chega_ao_leitor` (era experimental), o atraso de 10 ms e a limpeza da quebra de linha (`_enviar_depois_do_enter`). A opção "Enter na caixa fecha a palavra digitada" some das Configurações.

- Corretor ortográfico (F7, menu Mensagens, "Verificar ortografia da
  mensagem"). `nucleo/ortografia.py` usa o verificador do Windows
  (ISpellChecker, por ctypes, sem dependência nova): dicionários dos idiomas
  instalados e "Adicionar ao dicionário" grava no dicionário pessoal do
  Windows. `Revisao` percorre os erros um a um, verificando o texto de novo a
  cada troca; `interface/ortografia.py` mostra palavra, frase, campo "Trocar
  por", sugestões e os botões Trocar, Trocar todas, Ignorar, Ignorar todas e
  Adicionar. Opções (categoria Escrita): idioma do corretor e "Avisar de
  erros de ortografia ao enviar" (desligada: pergunta Corrigir, Enviar assim
  mesmo ou Cancelar). Sem o dicionário no Windows, o corretor avisa.

- Chamadas de voz do WhatsApp (experimental, opção "Chamadas de voz do
  WhatsApp (experimental)", desligada por padrão). `provedores/chamadas_whatsapp.py`
  liga o meowcaller (MIT; protocolo por engenharia reversa) que vai dentro da
  DLL de teste do neonize (`goneonize/calls.go`, receita em
  `docs/neonize/COMO-CONSTRUIR.md`): o mesmo cliente e o mesmo login das
  mensagens, sem segundo pareamento. A DLL expõe `CallsConfigure` (antes de
  conectar), `CallsNextEvent`, `CallDial`, `CallAnswer`, `CallHangup`,
  `CallReadAudio` e `CallWriteAudio` (quadros PCM s16le de 1920 bytes, 16 kHz);
  o Python liga o microfone e a saída pelo sounddevice. O estado sai como
  `EstadoChamada`, igual ao Telegram. Com a opção ligada, o aviso antigo ("só
  avisa") não aparece. Visto ao vivo só no experimento, sem o app.

## 2026.10.21.0

- Resposta a botões e listas de mensagens de empresa (erro 479). O whatsmeow
  (`send.go`, `getButtonTypeFromMessage`) acrescentava `<biz><buttons_response/>`,
  `<list_response/>` ou `<interactive_response/>` ao envio; o WhatsApp Web não
  manda esse nó nas respostas (`WAWebSendMsgCreateFanoutStanza`: o biz só existe
  para mensagens interativas nativas e no modo de privacidade), só o atributo
  `mediatype` do `enc`. A DLL de teste do neonize (`Backup
eonize-0.5.2-teste`)
  vem sem o nó (`docs/neonize/sem-no-biz-whatsmeow-send.go.diff`). Embrulhar a
  resposta em `documentWithCaptionMessage` tira o nó e o servidor aceita, mas a
  empresa ignora: o embrulho experimental de `_variantes_da_acao` foi removido.
  Visto ao vivo: lista da Equatorial. Sem a DLL de teste (neonize oficial) as
  respostas voltam a dar 479.

- Registro sem telefones nem textos. `config.mascarar_texto` troca
  `5551999998888@s.whatsapp.net`, `...@lid`, `...-1577...@g.us` e
  `+5551999998888` pelo fim (`...8888@...`, `+55...8888`; o número antes do
  traço do grupo é de quem o criou) e `FormatadorSemTelefones` passa todo o
  texto do registro, exceção incluída, por ela (o log do usuário tinha
  telefones nos avisos "mensagem não decifrada" e nos do whatsmeow).
  `forma_sem_textos` no registro "mensagem interativa:" (guardava os 80
  primeiros caracteres do texto das mensagens de empresa; agora só chaves e
  nomes de tipo).

- Barras de progresso (`interface/progresso.JanelaDeProgresso`, um `wx.Dialog`
  sem modal com `wx.Gauge`; Cancelar e Esc só quando há `ao_cancelar`; sem
  Enter padrão): o NVDA só toca os bipes da barra de uma janela em primeiro
  plano. Usada em: atualização (`Janela._atualizar`: baixar vai a 90%, extrair
  a 100%; `atualizador.baixar(.., cancelado)` apaga o parcial e
  `atualizador.extrair(.., progresso)`), `instalacao.com_espera(pai, titulo,
  trabalho(progresso))` (instalar, criar portátil, backup do desinstalar; o
  instalador de um arquivo só dá 40% à extração do zip embutido),
  `nucleo/instalacao`: `faixa`, cópia do programa e dos dados por bytes e
  arquivos (`instalar`, `criar_portatil`, `extrair_pacote` com
  `progresso(pct, texto)`), `backup.criar` e `backup.restaurar`
  (`progresso(pct, texto)` por arquivo; `Janela._barra_de_tarefa`),
  downloads pedidos e envios por arquivo (`_barra_de_transferencia`: só abre
  depois de 1 s e abaixo de 90%; fecha em `MidiaBaixada` e `_fim_do_envio`).
  Opção `barra_de_progresso` (Mídias, ligada) vale para as transferências;
  com a barra aberta, não se fala "N por cento". Nem a fala nem o rótulo
  levam a porcentagem (o NVDA decide pela configuração dele, como no
  WinZapp): `JanelaDeProgresso.atualizar` só troca o rótulo e só chama
  `falar` quando a etapa muda; os callers passam etapas ("Baixando a versão
  X", "Copiando as mídias"), sem número.

- Áudio M4A/AAC: a libsndfile não abre AAC; o `Reprodutor` decodifica com o
  PyAV para um WAV temporário e toca normalmente (entra na sequência). Se nem
  assim abrir, `FormatoNaoSuportado` e a janela usa o outro motor.
- Abrir grupo: `_rever_mencoes_do_grupo` roda em segundo plano e avisa a tela
  por `MensagemAtualizada` (motivo `mencao`); quem continua sem nome só é
  procurado de novo após 10 min (`_mencoes_tentadas`). A edição lê as menções
  do texto novo e a revisão corrige as guardadas com nome mas texto com número.
- Sons: `sd.play` de várias threads corrompia o PortAudio; há `_trava_som`.
  Sons de até 2 s são pré-carregados na RAM em segundo plano (`fala.py`,
  `_pre_carregados`, conferidos por mtime). O stderr vai para o
  `falha-nativa.log` (`os.dup2`) e a marca `sessao-aberta` avisa no log se a
  vez anterior não fechou normalmente.
- Mensagem só com link e prévia: a prévia vem antes do endereço (`_so_link`).
- Opção `enter_chega_ao_leitor`: espera de 40 para 10 ms.

## 2026.10.20.0

- Menus: o Menu único com submenus continua, em nova ordem (`_criar_menus`):
  Mensagens (Nova mensagem em primeiro), Conversas, Contatos, Chamadas,
  Contas, Mídias, Exibir, Ferramentas (backup, restaurar, configurações,
  instalar, criar portátil, desinstalar, sair) e Ajuda (com Depurar como
  submenu). Botão `botao_sair` ("Sair", sem tecla de acesso) entre a busca e
  a lista (ordem de Tab). `comecar` põe o foco na lista de conversas, no
  topo; some `ultima_conversa` e `_guardar_lista` (a posição dentro de cada
  conversa, `banco.posicao`, continua). Contas: `adicionar_conta` pelo menu abre
  `_escolher_servico_e_adicionar` (a mesma escolha da primeira conta) e
  `_gerenciar_contas` abre `interface/gerenciar_contas.DialogoContas`
  (`wx.CheckListBox`: marcada = ativa; botões Excluir e Renomear), que
  substitui Ativar ou desativar, Remover e os dois "Adicionar conta do ...".
  `Contas.renomear` grava `apelido` (e `nome_servico`) na configuração;
  `ContaPronta` não o sobrescreve. Os caminhos "Menu, X" da ajuda e das
  mensagens viraram "X" ou "Ferramentas, X". `wx_falso.MenuBar` guarda os
  menus para o teste da ordem.
- Mensagens temporárias. Modelo: `Conversa.temporaria_s` (segundos, 0 =
  desligado) e `Mensagem.expira` (timestamp); colunas novas no banco
  (esquema 11, com índice parcial `mensagens_por_expira`) e
  `Banco.mensagens_expiradas`. `modelos`: `PERIODOS_TEMPORARIAS` por serviço,
  `texto_periodo(seg, servico)`, `texto_temporaria`, `expira_em`; marca
  "(temporária)" em `formatar` e linha em `detalhes`.
  WhatsApp: `_prazo(ctx)` lê `contextInfo.expiration` em `converter` e
  `converter_historico`; `_ao_receber` guarda o prazo visto na conversa e
  `_tratar_alteracao` trata `ProtocolMessage.EPHEMERAL_SETTING`
  (`_temporaria_mudou`, com aviso); `definir_temporaria` chama
  `SetDisappearingTimer` da DLL direto (`_NewClient__client`, prazo em
  nanossegundos e hora em milissegundos: o `set_disappearing_timer` do
  neonize converte errado); `com_expiracao` põe o prazo nas mensagens que o
  Aurora Social envia (texto simples vira `extendedTextMessage`; mídia com prazo
  é montada à mão). Telegram: `prazo_da_mensagem` (`ttl_period`), prazo do
  diálogo em `_atualizar_conversas`, `MessageActionSetMessagesTTL` em
  `_ao_receber` e `definir_temporaria` (`SetHistoryTTLRequest`). Janela:
  `_apagar_expiradas` (ao abrir e a cada minuto, via
  `limpeza.apagar_mensagem`, que registra para não voltar), título, e
  Detalhes da conversa com a linha e o botão. Opção
  `temporarias_apagar_aqui` (Privacidade, ligada). Falta ver no app real.
- Correção: o status da pessoa no título quebrava com data inválida (o
  "visto por último" escondido vem como a data zero do Go, negativa, e o
  Windows recusa `time.localtime`), o que abortava abrir mídia, baixar e
  transcrever: `hora_legivel` e `_ultima_vez` aceitam só datas válidas e
  `_status_da_conversa` não deixa o título derrubar nada.
- Grupos do WhatsApp com participante só em LID: `quem_enviou` nunca devolve
  o endereço `@lid` ("Participante final NNNN" se nada acha);
  `Janela._nome_do_remetente` também pergunta ao provedor
  (`nome_de_participante`, sem rede); `conversa_aberta` de grupo enfileira
  `_completar_autores` (agenda, nomes vistos e `_aprender_do_grupo`, grava
  com `renomear_autor` e publica `ev.AutoresAtualizados`, que a janela aplica
  ao cache e à lista).
- Áudio ao fundo: `_pular_audio` (Control Shift Esquerda/Direita 5 s, Page
  Up/Down 30 s, em Menu, Mídias; fala `posição de duração`). O player em
  janela já tinha as setas.
- Envio por arquivo registra no log quantos avisos de avanço foram gerados.

- Backup com senha leva as chaves dos provedores de IA: `backup.criar` grava
  `ia_chaves.json` (`CHAVES_IA`, só com `senha` e a parte configurações) com as
  chaves lidas do `Cofre`; `restaurar(.., resultado)` as devolve ao cofre
  (`_restaurar_chaves`, só provedores conhecidos, DPAPI de novo) quando a
  parte configurações é restaurada com senha, e preenche
  `resultado["ia_chaves"]`. A janela diz quantas voltaram; o diálogo do
  backup explica a regra.

## 2026.10.19.1

Instalar a partir de uma cópia portátil e criar cópia portátil.

- Desinstalar oferece o backup: `interface.instalacao.oferecer_backup`
  (Sim/Não/Cancelar, depois `DialogoBackup`, onde salvar e `backup.criar`;
  falha ou desistência cancelam a desinstalação). Vale no menu (com
  `banco.copiar_para`) e em `--desinstalar` (cópia do arquivo pelo SQLite).
- Atalhos: as pastas do menu Iniciar e da área de trabalho vêm de
  `SHGetKnownFolderPath` (`instalacao._pasta_conhecida`), não de
  `%USERPROFILE%\Desktop`: com a área de trabalho no OneDrive o atalho
  ia para uma pasta que ninguém vê. A desinstalação apaga dos mesmos lugares.
- Instalador de um arquivo só: `aurora_social/instalador.py` (entrada
  `ferramentas/empacotar/instalar.py`) abre `mostrar_boas_vindas(fonte, ..)`
  sem "usar sem instalar"; Instalar e Criar cópia portátil extraem o
  `Aurora Social.zip` embutido (`instalacao.extrair_pacote`, em
  `%LOCALAPPDATA%\Aurora Social-instalador`, apagado no fim) e usam a lógica de
  sempre. `ferramentas/empacotar.py` gera programa (spec `Aurora Social.spec`,
  agora com `upx=False`, `cv2` e `emoji`), `Aurora Social.zip` (+ `.sha256`) e o
  `Aurora Social.exe` instalador (spec `Instalador.spec`, um arquivo só);
  `publicar.py` anexa os três e as notas mandam baixar o `Aurora Social.exe`. A
  página do GitHub Pages aponta o botão para ele.
- Janela da atualização (`interface/atualizacao.DialogoAtualizacao`): texto
  somente leitura e focado com a versão oferecida, o tamanho e as novidades de
  cada versão publicada desde a em uso (`Lancamento.historico`, montado em
  `atualizacao.mais_nova` a partir de `## Novidades da versão X` das notas,
  `novidades_do_corpo`), depois Tab para Sim (baixa e instala) e Não; sem o
  zip ou fora do executável, "Abrir a página de download" e Fechar. A
  verificação ao abrir (opção `verificar_atualizacoes`) agora abre essa janela,
  uma vez por versão (`atualizacao_avisada`); antes só falava. Sai a
  pergunta extra de `_atualizar`.
- O zip da Release passou a se chamar sempre `Aurora Social.zip` (e
  `Aurora Social.zip.sha256`): `/releases/latest/download/Aurora Social.zip` aponta para
  a versão mais nova (só vale para Release que não seja pré-lançamento).
  `atualizacao._arquivos` ainda aceita o nome antigo com a versão.
- Tela de boas-vindas (`interface/instalacao.mostrar_boas_vindas`): no
  executável que não é instalado, sem pasta `dados` e sem
  `sem-boas-vindas.txt`, antes de tudo (depois do `wx.App`): Instalar, Criar
  cópia portátil, Guia de uso, Usar sem instalar (com a opção de não mostrar
  de novo) e Fechar. `fluxo_instalar` e `fluxo_criar_portatil` (também usados
  pelo menu) rodam o trabalho numa thread com `wx.ProgressDialog`.
- Atualizador (`nucleo/atualizador.py`): `atualizacao.Lancamento` ganha
  `url_zip`, `url_hash`, `nome_zip`, `tamanho` (assets
  `Aurora Social-<v>.zip` e `.sha256` do `publicar.py`). `baixar` (só https de
  github.com, confere o SHA-256), `extrair` (exige `Aurora Social/Aurora Social.exe`,
  recusa caminhos fora da pasta) e `aplicar`, que grava `atualizar.bat` ao
  lado e o roda separado: espera a pasta liberar (até 90 s), renomeia a atual
  para `.antiga`, põe a nova, devolve `dados`, `instalado.txt` e
  `sem-boas-vindas.txt` e abre o exe. Sobras (`.atualizacao`, `.antiga`) saem
  na abertura seguinte (`limpar_restos`). A janela oferece o botão em Ajuda,
  Verificar atualizações, só no executável e se a Release tem os dois
  arquivos.
- `nucleo/instalacao.py`: modos `desenvolvimento`, `portatil` e `instalado`
  (marca `instalado.txt` na pasta do programa). Instalar copia a pasta para
  `.nova`, troca a instalação anterior pelo nome (se estiver em uso, desfaz e
  avisa), cria atalhos (`WScript.Shell` por PowerShell, falha vira aviso) e a
  entrada em `HKCU\...\Uninstall\Aurora Social` com `Aurora Social.exe --desinstalar`.
  Sem administrador: `%LOCALAPPDATA%\Programs\Aurora Social`.
- Dados: `config.pasta_dados()` usa a pasta `dados` ao lado do executável
  quando existe (só congelado). Ao levar dados de um lugar para o outro,
  bancos pelo `_copia_consistente`, sem `logs`/`temp`, e
  `_acertar_caminhos_das_midias`; os dados anteriores de quem instala ficam
  em `Aurora Social.antes-da-instalacao-<data>`.
- Menu principal: Instalar, Criar cópia portátil e Desinstalar (explicam
  quando não se aplicam). `--desinstalar` abre sem janela principal; a pasta do
  programa é apagada por um `cmd` separado após 4 s.
- Testes: `testes/test_instalacao.py`.

## 2026.10.19.0

Leitura dupla do NVDA na lista de conversas, busca das configurações, vídeo
por quadros e IA automática.

- `nome_de_participante` (listas de quem recebeu, abriu ou reproduziu) usa
  `_dados_mencao(.., rede=False)`: agenda, apelido por qualquer endereço e
  mensagens guardadas, sem consultar a rede (a lista pode ser grande).
- Opção `enter_chega_ao_leitor` (desligada): no Enter da caixa o `_char_hook`
  faz `evt.Skip()` (o controle recebe o `WM_CHAR` que o NVDA usa para fechar
  a palavra digitada) e `wx.CallLater(10, _enviar_depois_do_enter)` envia o
  texto (o `strip()` tira a quebra de linha) e limpa a caixa. Padrão: Enter
  tratado no hook, que engole o `WM_CHAR`.
- Evento de som `mencao_ou_resposta` (18º). `extras["citou_voce"]`: o WhatsApp
  marca em `_ao_receber` (`_cita_voce`: `mentionedJID` com o telefone ou o LID
  de `get_me()`), o Telegram usa `message.mentioned`; `guardar_extras` mantém
  a marca. `Janela._cita_voce` soma a resposta a mensagem minha (cache ou
  banco). Em `_ev_nova` o som substitui `nova_grupo`/`nova_aberta` e não
  depende de `som`; passa pelo filtro de conversa muda. Som do Aurora Social:
  `E6`+`C6` descendo, 0,79 s; bips: 1047, 1319 e 1047 Hz.
- Tom padrão de "chamando": `fala.DURACAO_TOM_DE_CHAMADA_MS` = 1500 ms
  (antes 400); a janela repete a cada 3 s (`_repetir_toque`).
- Evento de som `reacao_recebida` (17º): `EVENTOS_SOM`, bip em `fala._tocar`
  (1319 e 1568 Hz), `ferramentas/gerar_sons.py` (`E6` e `G6`, 0,45 s) e
  `aurora_social/sons/reacao_recebida.ogg`; `Janela._ev_atualizada` toca quando
  `motivo == "reacao"` numa mensagem minha, com emoji e de outra pessoa,
  depois do filtro de conversa muda.
- Menções só com telefone: `_lembrar_apelido(.., alternativo)` guarda o nome
  de perfil sob `Sender` e `SenderAlt` e `_aprender_par` registra o par
  LID/telefone de cada mensagem; `_formas_do_endereco` junta o endereço, o
  telefone, os LIDs do mapa e `get_lid_from_pn`, e `_dados_mencao` procura o
  apelido e `banco.nome_do_remetente` por todos eles. `_reavaliar_mencoes`
  (chamada em `carregar_mensagens` de grupos, até 300 por vez) refaz as
  menções que ficaram com o telefone e regrava o texto e os extras.
- Progresso de download e envio. `ev.ProgressoEnvio`; `Janela._ev_progresso_envio`
  (título "enviando mídia N%", barra de situação, fala no passo de
  `midias_passo_progresso`; some em `MensagemNova(enviada_daqui)`, falha ou
  100%). Telegram: `send_file(progress_callback=)`. WhatsApp: a DLL de teste
  ganhou `DownloadAnyToFile` (whatsmeow `DownloadToFile`, direto no disco),
  `UploadFile` (`UploadReader` com um arquivo temporário que conta o que
  escreve, 0 a 10 %, e o que lê ao enviar, 10 a 100 %), `TransferProgress` e
  `TransferCancel` (patch em `docs/neonize/transferencias-main.go.diff`;
  `_binder.py`/`client.py` do venv ganharam `download_any_to_file`,
  `upload_file`, `transfer_progress`, `transfer_cancel`, `tem_transferencias`).
  `baixar_arquivo` usa isso quando `tem_transferencias()` (progresso pelo
  tamanho do `.parte`, Esc cancela na DLL); `_enviar_arquivo` usa para
  arquivos ≥ `LIMITE_ENVIO_POR_ARQUIVO` (8 MiB), montando a mensagem de foto,
  vídeo, áudio ou documento com `_mensagem_de_midia(up=)`. Sem a DLL de teste
  tudo cai nos caminhos antigos. Não testado com uma conta real.
- Publicar status e histórias: `Provedor.PODE_PUBLICAR_STATUS` e
  `publicar_status(texto, anexo, publico)`. WhatsApp: envia para
  `status@broadcast` (texto com `ExtendedTextMessage` e fundo verde, foto com
  `send_image`, vídeo com `_mensagem_de_midia`) numa thread e guarda o status
  em "Meu status" (`_guardar_meu_status`); quem vê é a privacidade de status
  da conta. Telegram: `stories.SendStoryRequest` com `InputPeerSelf`,
  mídia enviada por `upload_file` e regra `AllowContacts`/`AllowAll`.
  `nucleo/publicar_status.validar` confere (WhatsApp: texto ≤ 700 ou foto ou
  vídeo; Telegram: foto ou vídeo, legenda ≤ 200) e
  `interface/publicar_status.DialogoPublicarStatus` é a janela; atalho
  Ctrl+Shift+U. Resultado por `ev.Aviso`. Não testado com contas reais: o
  envio ao `status@broadcast` pelo neonize e a história sem Premium são as
  dúvidas.
- Histórias do Telegram nas conversas de status (mesmo desenho do WhatsApp):
  `GetAllStoriesRequest` (até 5 páginas) em `_buscar_historias`, chamada ao
  fim de `_atualizar_conversas` e por `UpdateStory` (`_ao_historia`, no máximo
  a cada 10 s). Cada pessoa vira `Conversa(id="status:<peer>", tipo="status")`
  e cada `StoryItem` uma `Mensagem` (id = id da história, `tipo_de_historia`,
  `dados_da_midia_de_historia`); `nao_lidas` = histórias acima de
  `max_read_id`; o que sumiu do servidor sai do banco. `_carregar` lê do
  banco; `_baixar` usa `GetStoriesByIDRequest` (`_midia_da_historia`);
  `_marcar_lida` manda `ReadStoriesRequest`; `_reagir` usa
  `stories.SendReactionRequest`; `responder_status` envia `SendMessageRequest`
  com `InputReplyToStory`. Não testado com histórias reais.
- Prévia de link buscada pelo Aurora Social (`nucleo/previa_links.py`), opções
  `previa_receber` e `previa_enviar` (desligadas; `LIGADAS`/`definir`).
  `buscar(url, baixar)` só abre http/https cujo nome resolva a endereços
  globais (`endereco_publico`, também em cada redirecionamento por
  `_SoPublico`), com 5 s e 400 KB, lê `og:*`, `twitter:*`, `description` e
  `<title>` (`ler_previa`) e nunca levanta. Recebida: `Janela._previa_da_recebida`
  (só ao vivo, texto, não minha, sem prévia) busca numa thread e grava com
  `_previa_pronta`. Enviada no WhatsApp: `_previa_ao_enviar` põe `matchedText`,
  `title` e `description` no `ExtendedTextMessage` e guarda a prévia na
  mensagem. No Telegram `send_message(link_preview=LIGADAS["enviar"])`: com a
  opção desligada a mensagem sai sem a prévia que o servidor montaria.
- Prévia de link: `extras["previa"]` ({url, titulo, descricao, site}), vinda do
  `ExtendedTextMessage` (`matchedText`, `title`, `description`) no WhatsApp
  (`previa_do_whatsapp`) e do `web_preview` no Telegram (`previa_do_telegram`);
  `guardar_extras(.., previa=)` a mantém quando outros extras são regravados.
  `modelos.trecho_da_previa` entra em `formatar` conforme a opção
  `previa_links` (`MODO_PREVIA`: completa, titulo, nenhuma) e `detalhes` a
  mostra sempre. Sem buscar a página na rede. Para mensagens enviadas daqui o
  WhatsApp não ganha prévia (isso exigiria abrir o link).
- Status do WhatsApp como conversas: `PREFIXO_STATUS` (`status:<jid>`), uma
  `Conversa(tipo="status")` por autor e os status como `Mensagem`s dela
  (`_guardar_status` agora grava a ficha, para baixar a mídia; publica
  `MensagemNova(silenciosa=True)`; `nao_lidas` = não vistos).
  `_limpar_status_antigos` apaga o que passou de 25 h (na conexão e a cada
  status). `marcar_como_lida` manda o recibo ao chat `status@broadcast`
  (`_enviar_leitura`). `responder_status` envia à conversa do autor um
  `ExtendedTextMessage` com `contextInfo(remoteJID="status@broadcast")`
  (`RESPOSTA_A_STATUS` no `resposta_a`, que não vai para o banco); curtir usa
  `reactionMessage` com `MessageKey(remoteJID="status@broadcast")` enviada ao
  autor. Janela: filtro `status` em `FILTROS_TIPO` (`passa_filtro` deixa os
  status só nele; `rotulo_conversa` diz "não vistos"), menu da conversa só
  com Abrir e Apagar status, `_enviar_texto` responde ao status selecionado
  e anexos/gravação são recusados. A tabela `status` antiga ficou sem uso.
  Não testado com status reais; Telegram (histórias) é a próxima etapa.
- Pacotes de sons e tela própria de Sons. `nucleo/pacotes_de_som.py`: pacotes
  `padrao` (bips do sistema, valor `fala.BIP`), `aurora_social` (arquivos de
  `aurora_social/sons`, gerados por `ferramentas/gerar_sons.py`: Ogg estéreo ≤ 2 s,
  sem silêncio no início, termina em zero, pico ≈ 0,45) e `p:<nome>`
  (pastas em `sons/pacotes/<nome>` com `<evento>.<ext>`). `mapa(pacote,
  desativados)` vira o `{evento: valor}` de `fala.definir_sons` (o pacote
  Padrão usa `BIP` explícito, então um evento desativado não silencia os que
  herdam o tom dele). `EstadoDeSons` guarda o que a tela mudou (pacote,
  eventos ativados/desativados, arquivos, pacotes a criar/excluir) e só grava
  em `aplicar()`, que importa os arquivos (`importar_arquivo`, nome do evento
  + extensão) e entrega `aplicador("sons_pacotes", {ativo, desativados,
  erros})`; `Janela._aplicar_opcao` grava `pacote_de_sons` e
  `sons_desativados`. As opções `som_*` saíram de `config.OPCOES`;
  `migrar_antigos` cria o pacote "Personalizado" a partir delas.
  `DialogoConfiguracoes._criar_sons`: Choice do pacote, ListBox dos eventos
  (Enter/Espaço alternam, tratados em `_ao_tecla`), Ouvir som e, só em
  personalizados, Procurar som; Novo e Excluir pacote. O backup leva
  `pacote_de_sons` e `sons_desativados` (EXTRAS) e a pasta `sons`. O spec do
  PyInstaller precisa de `datas` com `aurora_social/sons`.
- `modelos.LIMITE_IA_NA_LINHA` virou um dicionário (`descricao`: foto,
  figurinha e vídeo, padrão 0 = inteira; `transcricao`: voz, áudio e PDF,
  padrão 1000), definido por `definir_limites_ia` a partir das opções
  `ia_linha_descricao` e `ia_linha_transcricao` (`Janela._carregar_limites_ia`).
- `_ia_pronto` fala o texto da IA inteiro (sem o corte de 1500 letras); no modo
  automático fala sempre, menos em conversa muda (`_conversa_muda`), sem
  depender de `falar_novas`.
- `midias_passo_progresso` (25, 20, 10, 5, 1 ou 0 = não falar): o passo da fala
  do avanço do download em `_ev_progresso_midia`. O WhatsApp só informa 0 e
  100 (`download_any` baixa tudo na memória), então só o Telegram usa.
- Fala das mensagens novas por lugar: `falar_novas` (conversa aberta),
  `falar_novas_outras_conversas` e `falar_novas_fora_do_aurora_social` (janela
  sem foco, `IsActive()` falso, qualquer conversa); `Janela._deve_falar_nova`
  decide em `_ev_nova` e no resumo da sincronia. Independentes de `som`.
  `Config._carregar` liga as duas novas uma vez para quem já tinha
  `falar_novas` e não tinha as chaves novas no arquivo.
- Avisos de chamada do WhatsApp (o Aurora Social ainda não atende): o provedor
  registra `CallOfferEv`/`CallAcceptEv`/`CallTerminateEv` (`_ao_chamada`,
  `_ao_chamada_atendida`, `_ao_chamada_encerrada`; vídeo se a árvore do pacote
  tem a tag `video`; chamadas minhas em outro aparelho e em grupo ficam de
  fora). A linha na conversa é uma `Mensagem` de tipo `OUTRO` com id
  `chamada-<callID>` e `nao_lidas += 1`, publicada silenciosa; ao fim vira
  perdida, recusada ou atendida (com duração) via `MensagemAtualizada(
  "chamada")`. `ev.ChamadaWhatsApp` leva a janela `DialogoAvisoDeChamada`
  (OK e Conversar, sem bloqueio; opção `avisar_chamadas_whatsapp`); textos
  em `nucleo/chamadas.py` (`texto_na_conversa`, `texto_do_aviso`,
  `texto_do_fim`). Não testado com chamada real.
- Detalhes de mensagem de grupo: `modelos.detalhes(.., grupo, contagens)` troca
  a lista por "Enviada em" e "Recebida/Aberta/Reproduzida por N pessoas"
  (`pessoas_por_recibo`, `ROTULOS_RECIBO`, `texto_pessoas`).
  `dialogos.mostrar_texto(.., botoes_extra=[(rotulo, funcao(janela))])` põe
  os botões depois do texto. `detalhes.ControleRecibos` monta um botão por
  assunto com gente e abre `DialogoLista` (membro, telefone, data e hora);
  `_MembrosDeRecibo` reaproveita `ControleDetalhes._menu_membro`, então o
  menu é o dos membros do grupo; "Iniciar conversa" fecha os detalhes e abre
  a conversa (`abrir_conversa`). Só WhatsApp (o Telegram não guarda recibos
  por membro).
- `Janela._opcoes_midia`: o menu de contexto da mensagem com mídia ganha
  "Reproduzir/Abrir ..." (`ROTULOS_ABRIR`) e "Salvar cópia" ou "Baixar sem
  abrir", logo depois dos itens da IA, para o Enter configurado como IA ou
  só baixar não tirar o acesso a abrir.
- Reações e emojis: `nucleo/emojis.py` (pacote `emoji`, nomes em português
  pelo `demojize(language="pt")`, sem tons de pele; busca por início de
  palavra, sem acento, com `SINONIMOS`; `RAPIDOS`). `interface/emojis.py`:
  `DialogoEmoji` (busca + lista, seta para baixo na busca vai à lista) e
  `escolher_reacao` (rápidas + "Outro emoji..." + "Tirar"). Janela:
  `_reagir` (Ctrl+Shift+G e menu de contexto) e `_inserir_emoji` (Ctrl+.).
  `Provedor.PODE_REAGIR`/`reagir(msg, emoji)`: WhatsApp monta com
  `build_reaction` (autor = eu se a mensagem é minha, senão o remetente) e
  envia; Telegram usa `SendReactionRequest` (`ReactionInvalidError` avisa).
  As duas guardam a reação em `extras["reacoes"]` com `"minha": True` e
  publicam `MensagemAtualizada(motivo="reacao", quem="Você")` (a janela não
  fala as minhas). Telegram recebe `UpdateMessageReactions` (`_ao_reacoes`:
  `recent_reactions`, ou só a contagem em grupos grandes). `emoji>=2.14` em
  `requirements.txt`.
- Status no título: `ev.Presenca(conta_id, conversa_id, estado, quando, aprox,
  quem)`; `Provedor.observar_presenca` / `parar_presenca` (chamados ao abrir e
  ao fechar a conversa, só com a opção `status_no_titulo`). WhatsApp: abrir
  envia `send_presence(AVAILABLE)` (uma vez) e `subscribe_presence` (privadas);
  fechar volta a `UNAVAILABLE`; `PresenceEv` (online/`LastSeen`) e
  `ChatPresenceEv` (digitando/gravando/parou, com o nome nos grupos) viram
  `Presenca`. Telegram: `_ler_status` lê `user.status` ao abrir e
  `events.UserUpdate` (registrado por último em `_conectar`) traz online,
  visto por último (ou "recentemente", "na última semana", "no último mês"),
  digitando, gravando e enviando. `Janela._status_da_conversa` monta o
  sufixo do título com `modelos.texto_presenca`; "digitando" expira em 10 s
  se o "parou" não vier.
- Pareamento que falhava sem aviso: o registro mostrava
  `Failed to handle code pair notification` (código) e `Failed to pair device:
  invalid device identity HMAC` (QR, a chave ADV do QR já não era a do
  cliente depois de o servidor girá-la ou de um código ter sido pedido).
  `ProvedorWhatsApp._ouvir_falhas_do_pareamento` liga um `logging.Handler` em
  `whatsmeow.Client` (só enquanto `_pareando`) que publica
  `ev.PareamentoFalhou(conta_id, "codigo"|"qr")`; a janela avisa e chama
  `Contas.reiniciar_pareamento` (para, apaga a sessão se puder e liga de novo
  num fio), no máximo 3 vezes por janela. Escolher o QR depois de gerar um
  código também reinicia (`DialogoPareamento.codigo_gerado`).
  `DialogoPareamento.reiniciou()` limpa QR, código e a tela cheia.
- `DialogoPareamento`: o `RadioBox` virou uma página inicial com dois botões
  (`botao_telefone`, `botao_qr`); `_ir_para("inicio"|"codigo"|"qr")` troca de
  página (Voltar em cada uma). A página do telefone pede formato internacional
  (o campo e a mensagem de número inválido dizem isso). Ir para "qr" abre
  `JanelaQrCheia` na hora (`_tela_cheia(esperar=True)`), com "Aguardando o QR
  Code" até o QR chegar; o QR que chega com a página inicial aberta só fica
  guardado.
- Vídeo por quadros: `catalogo.video_nativo` (só o Gemini) e `aceita(.., "video")`
  agora vale para quem lê imagens; `provedores_da_tarefa("video")` lista os cinco.
  `nucleo/ia/video.grade_de_quadros` (OpenCV, import tardio; `opencv-python-headless`
  entrou em `requirements.txt` e em `docs/licencas-de-terceiros.md`) monta um
  JPEG com 4/9/12 quadros (perfil curto/médio/detalhado) com a hora desenhada em
  cada um. `servico.executar` usa a grade quando o provedor não é nativo ou o
  vídeo passa de 14 MB (`Resultado.via_quadros`, `prompts.instrucoes(.., quadros=n)`).
  `executar_em_ordem(.., ordem_audio=)` soma "Fala no vídeo" transcrevendo o
  próprio mp4 (`mime="video/mp4"`) pelos provedores de áudio. `montar_pedido`
  recusa vídeo inteiro para quem não é nativo.
- IA automática: opção por conversa em `ia_automatica_conversas` (lista de
  `[conta, conversa]`, vai na parte "contas" do backup), alternada no menu de
  contexto da conversa (`_alternar_ia_auto`). `_ev_nova` chama `_ia_automatica`
  para mensagens recebidas (não minhas, não da sincronia). Opções `ia_auto_audio`
  e `ia_auto_imagem`. `_ia_processar(x, auto=True)`: sem janelas nem perguntas
  (sem provedor, chave ou consentimento, só retorna), baixa com
  `midias.baixar(x, automatica=True)` (`_ia_pendentes` guarda `(x, auto)`) e no
  máximo 2 pedidos ao mesmo tempo (`_ia_vagas`). `_ia_pronto(.., auto)`: erro só
  na barra de situação; resultado na barra e falado (sem interromper) se
  "Falar mensagens novas" estiver ligado e a conversa não estiver muda.

- `janela.ListaDeTextos`: `wx.ListCtrl` de uma coluna com a interface do
  `wx.ListBox` (`Set`, `Append`, `Delete`, `SetString`, `GetSelection`,
  `SetSelection`, `HitTest` que devolve só o índice). `lista_conv` passou do
  ListBox para ela, pelo mesmo motivo da lista de categorias das
  configurações: o ListBox faz o NVDA falar o item em foco duas vezes. O duplo
  clique virou `EVT_LIST_ITEM_ACTIVATED`; `testes/wx_falso.py` ganhou um
  `ListCtrl` falso.
- `DialogoConfiguracoes._ao_tecla`: seta para baixo no campo de busca foca o
  primeiro controle dos resultados (ou a lista de categorias, sem busca ou sem
  resultado).

## 2026.10.18.0

Copiar por tipo de conteúdo e colar mídia na caixa.

- `modelos.conteudos_copiaveis(msg)` lista `(tipo, rótulo, valor)` com um item
  por tipo de conteúdo (legenda/texto, mídia, cada link); sem nada, cai no
  texto falado. `_menu_mensagem` monta os itens "Copiar ..." a partir dela e
  `_copiar_conteudo` copia texto/endereço ou o arquivo baixado (`wx.FileDataObject`
  e, na foto, também `BitmapDataObject`, num `DataObjectComposite`).
  Control Shift C segue copiando `texto or conteudo`.
- Colar na caixa (`EVT_TEXT_PASTE` → `_ao_colar`): lista de arquivos do
  Explorer, ou bitmap quando não há texto na área de transferência (salvo em
  PNG na pasta temporária), vira `envio.Anexo` em `Janela.anexos`, sem enviar.
  Texto puro segue o fluxo normal (`evt.Skip()`). Enter (`_enviar_texto` →
  `_enviar_anexos`) manda cada anexo; o texto da caixa é a legenda do primeiro
  que aceita (não áudio/voz), senão vai como texto depois. Esc na caixa
  (`_sair_da_caixa`) descarta; abrir/fechar conversa também.
- A leitura da área de transferência foi para `interface/colagem.py`
  (`ler`, `colar`, `descartar`), usada pela caixa da janela e pelo campo
  Mensagem de `DialogoNovaMensagem`, que agora devolve
  `(conta_id, destino, texto, pessoa, anexos)`; `_nova_mensagem` põe os anexos
  em `Janela.anexos` antes de `_enviar_texto`. Esc no campo remove a mídia.
- Salvar o conteúdo da conversa (`_salvar_conversa`, menu de contexto da
  lista e Menu, Conversa): `nucleo/exportar.gravar_zip` grava `conversa.txt`
  (UTF-8 com BOM) e `midias/<data>_<id>_<nome>` das mídias baixadas e não
  limpas, numa thread; o aviso final vem por `wx.CallAfter`. Pasta lembrada
  em `pasta_exportar`; `dialogos.escolher_destino_zip`.
- `modelos.quem_enviou` (nome da conversa privada, agenda, nome guardado,
  telefone) substitui "Desconhecido" na lista, na fala e no arquivo salvo;
  `formatar(..., quem=)` recebe o resultado de `Janela._quem_enviou` (com
  cache, limpo ao abrir conversa ou mexer nos contatos). No estilo "autor só
  quando muda" o remetente também conta como mudança.
- Modo de seleção (Control Espaço / Espaço / Esc em `_char_hook`):
  `modo_conv`/`marc_conv` (chaves) e `modo_msg`/`marc_msg` (ids); o prefixo
  "Marcada: " entra nos rótulos (`_com_marca`) e os `_preencher_*` atualizam
  no lugar. Com marcas, os menus de contexto viram `_opcoes_em_massa_conv/msg`
  (`_massa_conversas`, `_massa_mensagens`; uma pergunta só ao apagar). A
  seleção de mensagens zera ao abrir ou fechar a conversa.
- Apagar conversa de grupo: `dialogos.escolher_acao_grupo` (limpar, apagar
  da lista, sair, sair e apagar). `_limpar_conversa` usa `limpeza` (todas as
  mensagens, favoritas incluídas) e mantém a conversa; `_sair_do_grupo` chama
  `Provedor.sair_do_grupo` (`SAI_DE_GRUPO`; WhatsApp `leave_group`, Telegram
  `delete_dialog`) numa thread e só tira da lista se deu certo.
- WhatsApp: em mensagem `IsFromMe` o `Pushname` é o da própria conta; deixa
  de ser passado a `_conversa` (as duas chamadas ao vivo), e `_conversa`
  renomeia conversa privada que ficou com o nome da conta.
- WhatsApp: `ChatMarkAsReadEv` passa a ser tratado (`_ao_marcar_lida`): zera
  `nao_lidas` se não há mensagem mais nova que a marca (`messageRange`). Os
  recibos de outro aparelho meu (lida/ouvida) agora vão para o log, para
  diagnosticar a marca de ouvida.
- Atualização: `nucleo/atualizacao.py` lê as Releases do GitHub
  (`consultar`, `mais_nova`, `e_mais_nova`); `Janela._verificar_atualizacoes`
  (Ajuda, e 8 s depois de abrir se `verificar_atualizacoes`); só avisa, não
  instala. `ferramentas/publicar.py` monta o zip, o SHA-256 e as notas
  (`lancamento/`) e, com `--publicar`, chama `gh release create`
  (pré-lançamento por padrão).
- Backup e restauração: `nucleo/backup.py` (zip com `pyzipper`, AES-256 com
  senha opcional; partes configuracoes, contas, conversas, midias;
  `criar`, `ler_manifesto`, `restaurar`, `aplicar_pendente`). Configurações
  se aplicam na hora por `_aplicar_opcao`; o resto vai para `restauracao/` e
  `__main__` chama `aplicar_pendente` antes de abrir o banco, guardando o
  anterior em `antes-da-restauracao/`, e acerta os caminhos de `midias`.
  `Banco.copiar_para` usa a API de backup do SQLite. `OPCOES_FORA`
  (depuração e exigência do código) nunca são restauradas. Nova dependência:
  `pyzipper`. Telas em `interface/backup.py`. Ao terminar, `_reiniciar`
  fecha a janela e um `cmd` separado (`timeout` + `start`) abre outra instância.
- Sons dos eventos: `config.EVENTOS_SOM` gera as opções `som_<evento>`
  (categoria Sons, `Opcao.som`); valor "" (padrão), "desligado" ou caminho.
  `fala.definir_sons`/`acao_do_som`/`bipe(tipo, valor=None)`; arquivo toca
  por `soundfile` + `sounddevice` (`_tocar_arquivo`, 15 s no máximo) e cai
  no beep se falhar. O valor é o nome do arquivo em `config.pasta_sons()`
  (`importar_som` copia para lá); caminho completo antigo ainda vale. A pasta
  `sons/` vai na parte configuracoes do backup e volta na hora; arquivo que
  sumiu cai no beep. Menu Ajuda, Abrir a pasta de sons. `DialogoConfiguracoes._criar_som` (caixa + Ouvir);
  `Janela._carregar_sons` ao abrir e ao mudar uma opção `som_*`.
- Contatos recebidos: `whatsapp.telefones_do_vcard` e `contatos_da_mensagem`
  (um item por TEL, `waid=` dá o id) entram em `mencoes` (nome, telefone, id)
  nos dois caminhos de conversão; o texto traz o telefone. Telegram:
  `msg.contact` gera o mesmo item e o telefone no texto.
- `modelos.conteudo`: tipo `OUTRO` com texto descritivo (contato, enquete...)
  mostra só o texto; "mensagem sem suporte ainda" só para o não reconhecido
  (texto vazio ou "tipo do WhatsApp: ...").
- Encaminhar: `nucleo/encaminhar.py` (`preparar` → `Item` texto ou arquivo,
  `destinos`, `filtrar`); `interface/encaminhar.py` (`DialogoEncaminhar`,
  CheckListBox com busca e marcas persistentes); `Janela._encaminhar`
  (Ctrl+Shift+E, menu de contexto e modo de seleção) reenvia por
  `enviar_texto`/`enviar_arquivo` da conta de cada destino. Não usa o
  encaminhamento nativo (sem o rótulo "Encaminhada"); mídia só se baixada.
- Responder em particular: `Janela._responder_em_particular` abre/cria a
  conversa privada de `pessoa_da_mensagem` e põe a mensagem do grupo em
  `resposta_a`; `_mensagem_de_texto` do WhatsApp, quando a citada está em
  outra conversa, copia texto/autor dela e põe `contextInfo.remoteJID`.
  Só onde o provedor sabe achar o telefone (WhatsApp).
- Mais eventos de som: `nova_aberta`, `nova_grupo`, `desconectada`,
  `reconectada`, `falha_envio`, `download_pronto`, `tarefa_pronta`
  (`config.EVENTOS_SOM`). `fala.HERDA` faz o evento tocar o som (e seguir a
  escolha) de outro quando não tem escolha própria (`tom_padrao`,
  `acao_do_som` recursivo). `_ev_estado` guarda `_caiu` para só tocar
  "reconectada" depois de uma queda.
- Conversas somente leitura: `Conversa.somente_leitura` (coluna nova no
  banco). WhatsApp: canais sempre; grupos por `_conferir_escrita` (anúncio
  sem ser admin, ou 403 = saí) ao abrir (`conversa_aberta`) e ao mudar o
  grupo. Telegram: `somente_leitura_do_telegram(entidade)`. Janela:
  `_mostrar_conversa(True, False)`, `_somente_leitura()` barra
  responder/enviar/anexar, `_ev_conversas` reage à mudança, e
  `encaminhar.destinos` as ignora.
- Editar mensagem: `Provedor.JANELA_EDICAO`/`editar_mensagem` (WhatsApp:
  `edit_message` do neonize com `_mensagem_de_texto`, mantendo a citação;
  Telegram: `edit_message`); sucesso vira `MensagemAtualizada("editada")`,
  falha vira `Aviso`. Janela: `_pode_editar`, `_editar_mensagem` (F2),
  `_salvar_edicao`, `_cancelar_edicao`, rótulo "Editando sua mensagem";
  a caixa guarda o rascunho enquanto edita.
- Detalhes da conversa: `nucleo/detalhes.py` (`classes`, `midias`,
  `estatisticas`, `linhas_de_uso`; filtros foto/vídeo/link/documento/
  figurinha/contato/voz/áudio); `interface/detalhes.py` (`ControleDetalhes`,
  `DialogoTexto`, `DialogoLista`, `DialogoAdministrar`); `Janela`:
  `_detalhes_da_conversa` (Ctrl+I), `_opcoes_da_conversa` (itens do menu
  compartilhados com membros e grupos em comum), `_garantir_conversa`,
  `_ver_na_conversa`. Provedores: `dados_do_contato`, `detalhes_do_grupo`,
  `detalhes_do_canal`, `grupos_em_comum`, `administrar_grupo`,
  `administrar_canal`. Telegram: `_administrar` (nome, descrição, direitos
  padrão do grupo, adicionar, remover, promover, link, sair).
  `administrar_canal` só no WhatsApp.
- Entrar em grupos: ações do tipo `entrar` em `extras["acoes"]`
  (`whatsapp.entradas_de_grupo`: `groupInviteMessage` e links
  chat.whatsapp.com; `telegram.entradas_do_telegram`: t.me/+, joinchat e
  t.me/nome). `Janela._tocar_acao` desvia para `_entrar_no_grupo` (prévia
  em thread, confirmação, `entrar_no_grupo`). Provedores:
  `previa_do_convite` e `entrar_no_grupo` (neonize `join_group_with_invite`/
  `with_link`, `get_group_info_from_*`; Telethon `CheckChatInvite`,
  `ImportChatInvite`, `JoinChannel`).
- Provedores de IA: pacote `nucleo/ia` (`catalogo`: provedores, capacidades,
  limites; `prompts`; `provedores`: `montar_pedido`/`ler_resposta` puros para
  Gemini, OpenAI, Claude, Groq e OpenRouter, transcrição multipart na OpenAI
  e Groq; `servico`: `executar`, `testar`, HTTP por urllib; `cofre`: chaves
  cifradas com DPAPI em `ia_chaves.json`, fora do backup). Opções
  `ia_audio/imagem/video/pdf/perfil` e `ia_modelos`/`ia_consentimento` em
  `Config`. Janela: `_opcoes_ia`, `_ia_processar` (consentimento, download
  prévio por `_ia_pendentes`, thread), `_ia_pronto` (grava `extras["ia"]`),
  `_ia_ver`; `modelos.trecho_da_ia` na linha e `conteudos_copiaveis`.
  Configurações: bloco de chaves/modelos em `_criar_ia`, `_IaParaConfig`.
  Ordem de tentativa: `ia_ordem` (tarefa → provedores ligados, em ordem;
  substitui as opções `ia_audio/imagem/video/pdf`), `servico.executar_em_ordem`
  (passa ao próximo em `PROXIMO_PROVEDOR`), lista de modelos por GET
  (`pedido_de_modelos`, `ler_modelos`, `listar_modelos`, cache
  `ia_lista_modelos`), `cadeia_de_modelos` (automático) e a caixa combinada
  de modelos em `_criar_ia`. `ia_ordem` e `ia_modelos` entram no backup.
  `servico.enviar_pela_rede` manda `User-Agent: Aurora Social/<versão>` (a Groq,
  atrás da Cloudflare, dava 403 erro 1010 ao User-Agent do Python e parecia
  chave recusada) e `_erro_http` lê o corpo (o Gemini responde 400 a chave
  inválida).
  A tela de IA ficou com a ordem das tarefas e um botão por provedor que abre
  `DialogoProvedorIA` (chave, combo de modelo, Obter modelos, Testar).
  Opções `enter_audio/imagem/video/pdf` (abrir, baixar ou ia) em
  `Janela._enter_na_midia`; `_opcoes_ia` é o primeiro item de `_menu_mensagem`.
  Fica para depois: modo automático por conversa, vídeo para outros
  provedores (quadros), arquivos acima de 14 MB, perguntas de acompanhamento.
- `_enviar_arquivo` foi dividido: `_enviar_anexo` recebe o anexo já preparado.
- `_rotular_caixa` monta o rótulo da caixa (resposta e mídias coladas).

## 2026.10.17.0

Foco inicial na conta.

- `Janela.comecar` põe o foco em `cx_conta` (antes `lista_conv`) ao abrir.
- `_preencher_conversas` atualiza a lista no lugar (`SetString`/`Append`/
  `Delete`) e só repõe a seleção se o índice mudou, em vez de `Set()` a cada
  mudança de ordem: o NVDA repetia o nome da conversa durante as atualizações.
- Menu de contexto na lista de conversas (`_menu_conversa`, botão direito ou
  tecla Menu/Shift+F10): Abrir, Arquivar/Desarquivar, Salvar como contato
  (só pessoas) e Depurar conversa (só com a depuração ligada). Age sobre a
  conversa selecionada; `_arquivar_conversa`, `_salvar_pessoa` e
  `_depurar_conversa` aceitam `conv`.
- Trancar pelo Aurora Social (`_trancar_conversa`; Menu, Conversa, e no menu de
  contexto): marca `Conversa.trancada` só no Aurora Social, como o arquivar do
  WhatsApp. As trancadas por aqui ficam em `trancadas_locais` na config e são
  reaplicadas em `_juntar_conversas` (o Telegram recria as conversas a cada
  leitura). Destrancar tira da lista; uma trancada no celular destrancada aqui
  só vale até o celular mudar. Se o celular destranca uma conversa trancada
  aqui, ela continua trancada aqui até ser destrancada aqui.
- Limpeza de mídias e mensagens (Menu, Mídias, Limpar mídias e mensagens):
  `nucleo/limpeza.py` (`Filtros`, `selecionar`, `apagar`), `interface/limpeza.py`
  (`DialogoLimpeza`). Escolhe entre só as mídias baixadas ou as mensagens
  (com as mídias delas); filtros: conta, conversa, tipo (inclui texto), idade
  em dias e tamanho mínimo. Mostra a contagem e o espaço e só apaga depois do
  Sim.
- Registro do que foi limpo: tabela `limpas` (`alvo` 'mensagem' ou 'midia'),
  `Banco.registrar_limpeza`, `foi_limpa`, `apagar_mensagens`, `apagar_fichas`,
  `mensagens_para_limpar`, `todas_midias`. `salvar_mensagens` e
  `Janela._mesclar`/`_ev_nova` descartam mensagens limpas; `GerenteMidias.baixar`
  e `_abrir_midia` recusam mídias limpas (`TEXTO_LIMPA`); a ficha de download
  do WhatsApp é apagada. Só um novo pareamento
  (`Contas.parear_de_novo` -> `esquecer_limpezas`) ou remover a conta
  (`apagar_conta`) zera o registro.
- Apagar conversa (menu de contexto da lista, `Janela._apagar_conversa`,
  `Banco.apagar_conversa`, `armazem.apagar_conversa`): tira do banco a
  conversa, mensagens, recibos, fichas, mídias (arquivos e pasta) e posição, e
  registra em `apagadas` a data da última mensagem (`ate`). Conversas e
  mensagens com `data <= ate` são descartadas em `salvar_conversas`,
  `salvar_mensagens`, `_juntar_conversas`, `_mesclar` e `_ev_nova`; a
  conversa volta quando chega mensagem mais nova. Novo pareamento
  (`esquecer_limpezas`) e remover a conta zeram o registro. Só local: a
  conta não é afetada.
- Conversa apagada no celular (WhatsApp): o whatsmeow emite `events.DeleteChat`
  na sincronia de estado, mas o neonize não o repassava. A DLL de teste ganhou
  o evento 51 (`ChatDeleteEv`, mensagem `ChatDelete` no proto, `case
  *events.DeleteChat` em `goneonize/main.go`, `neonize/events.py` e
  `aioze/events.py`). `WhatsApp._ao_apagar_conversa` tira a conversa do
  provedor e publica `ev.ConversaApagadaNoCelular`; `Janela._ev_conversa_apagada`
  apaga aqui como em "Apagar conversa" (`_remover_conversa_local`), mas só se a
  conversa não tem mensagem mais nova que o aviso (margem de 5 s).
- Apagar no Aurora Social e no celular (WhatsApp): "Apagar conversa..." pergunta
  "Apagar aqui e no celular", "Apagar só aqui" ou "Cancelar" quando a conta
  está conectada (`Provedor.APAGA_NA_CONTA`). `WhatsApp.apagar_conversa` monta o
  aviso de estado `deleteChat` (REGULAR_HIGH, versão 6, faixa de mensagens até a
  última guardada, apagando também as mídias do celular: índice "1") e o manda com
  `send_app_state`, numa thread; o resultado é falado. Exigiu corrigir a DLL
  de teste: `DecodePatchInfo` do neonize comparava ponteiros de enum
  (`PatchInfo_X.Enum()`) e nunca casava, deixando o tipo do patch vazio, e não
  tratava REGULAR_HIGH/REGULAR_LOW. Corrigido em `utils/decoder.go` (branch
  `fix/patchinfo-type` do worktree neonize-fix). O Telegram não entra: apagar
  o diálogo lá sai de grupos e canais.
- Conversas fixadas e silenciadas: `Conversa.fixada` e `silenciada_ate` (0 com
  som, -1 para sempre, senão o timestamp; `Conversa.silenciada()`), colunas
  novas no banco (esquema 10). Fixadas vão para o topo (`_ordenar`) e o
  rótulo ganha ", fixada" e ", silenciada"; tipos novos Fixadas e Silenciadas
  em `FILTROS_TIPO`; conversa silenciada fechada não avisa mensagem nova
  (`_conversa_muda`). WhatsApp: histórico (`pinned`, `muteEndTime`), avisos
  ao vivo `ChatPinEv`/`ChatMuteEv` (DLL de teste, eventos 47 e 48) e a
  conferência de 60 s agora lê Arquivada, Fixada e MutedUntil do armazém numa
  consulta só (`_ajustes_no_celular`). Telegram: `d.pinned` e
  `notify_settings.mute_until` (sem aviso ao vivo; vale a cada leitura).
- Fixar e silenciar pelo Aurora Social (Menu, Conversa, e no menu de contexto):
  `Janela._fixar_conversa` e `_silenciar_conversa` (8 horas, 1 semana ou
  sempre) mudam aqui na hora e avisam a conta numa thread
  (`fixar_conversa`/`silenciar_conversa` nos provedores). WhatsApp manda
  `pin_v1` (versão 5, REGULAR_LOW) e `mute` (versão 2, REGULAR_HIGH) com
  `send_app_state`; Telegram usa `ToggleDialogPinRequest` e
  `UpdateNotifySettingsRequest`. Se o serviço não aceita, a fala avisa que
  ficou só no Aurora Social.
- Voz ouvida nos dois sentidos: `Janela._marcar_ouvida` agora chama
  `Provedor.marcar_ouvida`. WhatsApp manda o recibo `PLAYED` (ou `PLAYED_SELF`
  com a confirmação de leitura desligada, para só os próprios aparelhos
  saberem) com `mark_read`; Telegram usa `messages.ReadMessageContents`
  (`channels.` nos canais). Do celular para cá, o WhatsApp já tratava o
  recibo `played-self`; o Telegram ganhou o aviso ao vivo
  (`UpdateReadMessagesContents` e a versão de canal, `_ao_conteudo_lido`,
  `Banco.mensagens_por_id`), que antes só valia ao carregar a conversa.
- Mensagem do WhatsApp que não deu para decifrar (`UndecryptableMessageEv`,
  `WhatsApp._ao_indecifravel`): registra o aviso no log (id, conversa,
  remetente, modo) e deixa no lugar da mensagem uma marca do tipo
  `AGUARDANDO` ("mensagem ainda não recebida"), sem alerta. O whatsmeow pede de
  novo ao remetente; quando a de verdade chega, com o mesmo id, ela substitui
  a marca (`INSERT OR REPLACE` e o cache por id). Eventos que só trazem
  controle e eram ignorados sem rastro agora deixam uma linha no log.
- Apagar mensagem nos dois sentidos (Menu, Mensagem, e menu de contexto da
  lista de mensagens): `Janela._apagar_mensagem` pergunta e tira a mensagem
  daqui na hora (`limpeza.apagar_mensagem`: apaga a mídia, a mensagem e
  registra em `limpas`, então não volta por histórico nem nova leitura). As
  minhas têm "Apagar para todos" (`revoke_message`) ou "só para mim"; as dos
  outros, só "para mim" (aviso de estado `deleteMessageForMe`, versão 3,
  REGULAR_HIGH, com a mídia). Telegram: `delete_messages(revoke=...)`. Do
  celular para cá: a DLL de teste ganhou o evento 52 (`MessageDeleteForMeEv`,
  `events.DeleteForMe`) e o Telegram usa `events.MessageDeleted`; ambos
  publicam `ev.MensagemApagadaNoCelular` (`Janela._ev_mensagem_apagada`).
  "Apagar para todos" feito pelo remetente continua aparecendo como "mensagem
  apagada", como no WhatsApp.
- Tipos do WhatsApp que apareciam como "mensagem sem suporte ainda":
  `ptvMessage` (mensagem de vídeo: vira vídeo e baixa pela ficha como
  `videoMessage`), `contactsArrayMessage` ("N contatos: nomes"),
  `eventMessage` ("evento: nome, início, fim, local, link, descrição" ou
  "evento cancelado"), `productMessage` ("produto: título, preço, link") e
  `secretEncryptedMessage` (edição cifrada de evento ou enquete: passa a ser só
  controle, `SO_CONTROLE`, em vez de uma linha vazia). As mensagens antigas
  que já estavam guardadas como "tipo do WhatsApp: ..." não mudam.
- Contato do Aurora Social reconhecido pelo WhatsApp: `WhatsApp.salvar_contato`
  manda o aviso de estado `contact` (coleção `critical_unblock_low`, versão 2)
  com `ContactAction(fullName, firstName, pnJID, lidJID quando conhecido,
  saveOnPrimaryAddressbook=False)`, o mesmo do WhatsApp Web ao adicionar um
  contato: o celular reconhece a pessoa e nada é gravado na agenda do
  aparelho. Chamado ao adicionar e editar contatos e ao salvar a pessoa da
  conversa (`contatos.avisar_conta`, em segundo plano). "Trazer das contas"
  não devolve nada à conta, e remover um contato do Aurora Social não o remove do
  WhatsApp. O Telegram fica de fora.
- Salvar quem enviou a mensagem como contato (Menu, Contatos, e menu de
  contexto da lista de mensagens, nas mensagens recebidas com remetente):
  `Janela._salvar_autor`, `Provedor.pessoa_da_mensagem` (o endereço LID do
  remetente vira o telefone) e `Banco.renomear_autor`, que põe o nome nas
  mensagens já guardadas e no cache. Também avisa a conta
  (`contatos.avisar_conta`). Só no WhatsApp: o Telegram não guarda o remetente.
- Mensagens favoritas: chave `favorita` nos extras (`extras_de`), "(favorita)"
  na linha, `Janela._favoritar_mensagem` (Menu, Mensagem, Ctrl+Shift+F, e menu
  de contexto). No WhatsApp vai e vem com a conta: aviso de estado `star`
  (versão 2, REGULAR_HIGH) e o evento 53 da DLL de teste (`MessageStarEv`,
  `events.Star`), mais `WebMessageInfo.starred` no histórico. No Telegram vale
  só no Aurora Social (`Provedor.FAVORITA_NA_CONTA`).
- Limpeza: caixa "Manter as mensagens favoritas" (ligada por padrão,
  `Filtros.manter_favoritas`, `Banco.favoritas`): as favoritas e as mídias
  delas ficam fora de `selecionar`.
- Estado do aplicativo fora de sincronia (`mismatching LTHash`): depois de
  mandar avisos de estado daqui, as coleções `regular_high` e
  `critical_unblock_low` ficaram sem aplicar os avisos do celular (favoritar,
  desfavoritar...) e recusavam os daqui (409). A DLL de teste ganhou
  `FetchAppState` (`NewClient.fetch_app_state(nome, full_sync)`, nova no
  `_binder.py` e no `client.py`). `WhatsApp._conferir_estado` roda ao
  conectar: sincroniza cada coleção e, se ela não bate, baixa de novo;
  `_enviar_estado` faz o mesmo e repete o envio uma vez quando o WhatsApp
  recusa por conflito. Na sincronia completa só os estados (arquivada,
  fixada, silenciada, favorita) são aplicados: apagar conversa e apagar
  mensagem do celular só valem ao vivo (`FromFullSync` é ignorado).
- Causa do `mismatching LTHash`: o celular reescreve registros antigos do
  estado (troca de endereço telefone/LID, nova chave) e o whatsmeow não
  consegue conferir o patch, mesmo com a coleção baixada do zero
  (tulir/whatsmeow#858; ferramenta de diagnóstico em
  `goneonize/cmd/diag`, que mostra as mutações do patch que falha). O
  caminho oficial é pedir ao celular uma cópia nova: a DLL de teste ganhou
  `RequestAppStateRecovery` (`NewClient.request_app_state_recovery`), que o
  `_recuperar_colecao` usa depois do download completo e espera até 90 s
  (`ESPERA_DA_RECUPERACAO`). O iPhone responde na hora com o WhatsApp
  aberto; senão a pessoa é avisada para abri-lo e o Aurora Social tenta de novo ao
  reconectar. A reparação roda numa thread própria (`_conferir_estado`).
- Resposta cujo original o próprio Aurora Social tirou: a linha diz "em resposta a
  uma mensagem que foi limpa deste computador" ou "de antes de a conversa ser
  apagada", e "Ir para a mensagem respondida" explica o motivo
  (`Janela._motivo_do_original_ausente`), em vez de "mais antiga". Mais
  envelopes do WhatsApp abertos (`EMBRULHOS`: menção a todos, spoiler,
  pergunta...).
- Configurações > Privacidade: a leitura da conta (`privacidade.ler`, que vai ao
  serviço) roda em thread (`_trocar_conta_priv`, `_priv_lido`); a categoria
  abre na hora com as caixas apagadas e "Lendo a privacidade da conta...".
  O resultado fica em cache enquanto a janela está aberta.
  A categoria Privacidade passou para a última posição da lista
  (`nucleo/configuracoes.categorias`), depois de Avançado.

## 2026.10.16.9

Nova mensagem, contatos do Telegram e rótulos para o NVDA.

- Nova mensagem (Ctrl+N): `DialogoNovaMensagem` (a conta só aparece se há 2+
  conectadas), `nucleo/nova_mensagem.py` (`tipo_de_destino`, `candidatos`),
  provedor `resolver_destinatario` (Telegram: `get_entity`) e
  `id_do_telefone` (WhatsApp). Abaixo do campo Para, lista de contatos e
  conversas que filtra enquanto se digita (nome ou dígitos do telefone).
- Contatos do Telegram: `contatos_da_conta` lê `contacts.GetContacts` (sem
  bots nem apagados); o botão do gerenciador passa a ser "Trazer das contas".
- Janelas novas criam o rótulo ANTES do controle (o NVDA usa o texto anterior
  como nome do campo): `DialogoContato` e `DialogoNovaMensagem`.

## 2026.10.16.8

Privacidade das contas.

- Privacidade do WhatsApp e do Telegram em Configurações > Privacidade
  (`nucleo/privacidade_conta.py`; provedor `privacidade()`,
  `definir_privacidade()`, `privacidade_status()`): visto por último, online,
  recado (`status` no whatsmeow), confirmação de leitura e quem adiciona a
  grupos; aplicar relê e confere. Status (stories) só leitura: o whatsmeow
  só tem `GetStatusPrivacy`.
- Telegram: `GetPrivacy/SetPrivacy` com as chaves StatusTimestamp, About e
  ChatInvite, e `GlobalPrivacySettings.hide_read_marks`; `valor_das_regras`,
  `ErroPrivacidade`.

## 2026.10.16.7

Contas ativáveis.

- `ativa` (padrão verdadeiro) no registro da conta; `Contas.ativar/
  desativar/esta_ativa`; `iniciar_salvas` e `reconectar` pulam as
  desativadas (continuam em `Contas.contas`, para o serviço ser conhecido);
  menu Contas > Ativar ou desativar contas (`wx.MultiChoiceDialog`).

## 2026.10.16.6

Fala configurável na sequência de áudios.

- `modelos.anuncio_sequencia` e as opções `seq_falar_proximo/tipo/quem/
  duracao/velocidade/fim` (Mídias; o fim vem de `_fim_da_sequencia`, só com
  2+ áudios na sequência). Na sequência elas substituem `falar_quem_toca`,
  que fica só para o 1º áudio.
- Padrão de falar pouco: `falar_novas`, `confirmar_envio`, `falar_reacoes`,
  `falar_quem_toca` e `seq_falar_*` vêm desmarcadas (quem já salvou mantém).

## 2026.10.16.5

Conversas trancadas, busca e código secreto.

- `Conversa.trancada` (WhatsApp "Trancar conversa"; coluna nova): vem do
  `locked` das conversas do pacote de histórico. Fora de todos os tipos, só
  no tipo `trancadas`. O neonize 0.5.2 não repassa o `lockChatAction` e o
  whatsmeow não o guarda (`chat_settings` só tem mudo, fixada e arquivada):
  sem estado ao vivo, a menos do neonize de teste (ver `Backup/`).
- Busca de conversas (`campo_busca`, `modelos.casa_busca`) e código secreto
  das trancadas (`nucleo/codigo_secreto.py`: PBKDF2 com sal, só o resumo no
  config). Digitar o código na busca libera o tipo Trancadas (no fim da
  caixa de tipos); trocar de filtro, Ctrl+Shift+T, minimizar ou reabrir
  escondem. Opção `trancadas_exigir_codigo` (Privacidade, padrão ligada);
  sem código definido elas ficam escondidas. O código é definido em
  Configurações > Privacidade (`ModeloConfiguracoes.erro_codigo/
  acao_codigo`); mudar ou desligar pede o código atual e não há
  redefinição: parear o WhatsApp de novo apaga o código
  (`_limpar_codigo_trancadas`).
- Arquivadas e trancadas (fechadas) não avisam: `_conversa_muda` em
  `_ev_nova` e `_ev_atualizada` (sem som, fala nem texto na barra).

## 2026.10.16.4

Filtros da lista e conversas arquivadas.

- Filtros da lista de conversas: duas caixas acima da lista (`cx_conta`:
  todas, serviço e, com 2+ contas do serviço, cada conta; `cx_tipo`: todas,
  não lidas, pessoais, grupos, canais, arquivadas). `modelos.passa_filtro`,
  `opcoes_de_conta`, `FILTROS_TIPO`; valores `filtro_conversas` (tipo) e
  `filtro_conta` (só no config). Alt+4/Alt+5. `Janela.conversas` é só o que
  passa (mais a aberta); sem nenhuma, a lista avisa.
- `Conversa.arquivada` (coluna nova no banco). Telegram: duas buscas
  (`folder=0` e `folder=1`, a principal não traz as arquivadas) e
  `arquivar_conversa` (`edit_folder`); item de menu Arquivar/desarquivar
  (`_arquivar_conversa`; WhatsApp: só local). WhatsApp: o neonize não repassa
  o aviso de arquivar, mas o whatsmeow grava o estado em `chat_settings`;
  `_conferir_arquivadas` lê `chat_settings.get_chat_settings` a cada 60 s,
  no F5 e depois de um pacote de histórico (a 1ª leitura de cada conversa
  vale; depois só uma mudança do celular conta). Arquivadas só aparecem no
  tipo Arquivadas.

## 2026.10.16.3

Mensagens carregadas por conversa e listas de transmissão.

- Opção `mensagens_por_conversa` (Leitura, 50 a 5000, padrão 1200): vira o
  `LIMITE_MEMORIA` da janela (`_limite_memoria`). `Opcao.numero` é novo:
  opção numérica digitada (wx.SpinCtrl na janela de configurações; o modelo
  limita ao intervalo).
- Listas de transmissão do WhatsApp (`@broadcast`) deixam de aparecer como
  conversa; mensagens recebidas por lista vão para a conversa de quem as
  enviou; o envio para uma lista avisa que não é aceito
  (`ListaDeTransmissao`).

## 2026.10.16.2

Agenda de contatos própria.

- Tabela `contatos` no banco (`salvar_contato`, `remover_contato`,
  `contatos`, `nome_de_contato` com cache). `interface/contatos.py` tem o
  gerenciador (Adicionar, Editar, Remover, Trazer das contas) e o diálogo
  "Salvar a pessoa desta conversa". O nome vale nas conversas privadas
  (`_juntar_conversas`) e no `_nome_contato` do WhatsApp; Telegram: só nas
  conversas. Nada é gravado na conta (local).
- Provedor: `contatos_da_conta()` (WhatsApp lê `get_all_contacts`) e
  `id_do_telefone()`.

## 2026.10.16.1

Menções como botões e nomes melhores nas menções.

- Menções viram botões "Pessoa: nome" na ordem do Tab. Nome da menção:
  agenda, pushname visto nas mensagens, participantes do grupo
  (`_aprender_do_grupo`, 1 consulta por grupo a cada 10 min), autor
  guardado no banco (`nome_do_remetente`) e nome verificado de empresa.

## 2026.10.16.0

Edições, mensagens apagadas e reações do WhatsApp deixam de ser descartadas.

- Eram `protocolMessage` e `reactionMessage`, tratadas como "só controle".
  `_tratar_alteracao` (antes de `converter`) aplica a mudança à mensagem já
  guardada e publica `MensagemAtualizada` (`reacao`, `editada`, `apagada`).
- Reação: uma por pessoa (trocar de emoji substitui; texto vazio tira).
  Guardada em `extras.reacoes` com o jid de quem reagiu. A linha da mensagem
  ganha "reações: 👍 de Ana" (até 3; com mais, a contagem); os detalhes
  listam todas. Reação a mensagem minha é falada (opção `falar_reacoes`).
- Edição: troca o texto e marca `extras.editada`; a linha ganha "(editada)".
- Apagar para todos: limpa o texto e os links, marca `extras.apagada` e a
  mensagem passa a ser lida como "mensagem apagada". A mídia já baixada
  continua no armazém.
- `modelos.atualizar_extras` muda só as chaves dadas, sem perder links nem
  botões. Mensagem que não está guardada (anterior ao Aurora Social) é ignorada.
- Áudio e mensagem de voz: ao começar a tocar, o leitor de tela fala o que é
  e de quem ("Tocando mensagem de voz de Ana, 12 segundos", mais "a 1,5x"
  fora da velocidade normal), no tocar sem janela e no player em janela
  (`modelos.anuncio_reproducao`). Na sequência de áudios, "Próximo áudio" e
  o anúncio saem numa fala só: antes eram duas e a segunda cortava a
  primeira (cada fala interrompe a anterior), então não se ouvia de quem era.
- O anúncio de quem é o áudio que toca é opcional: opção
  `falar_quem_toca` (padrão ligada), no menu Exibição e em Configurações,
  Avisos. Desligada, fala só "Tocando" (e a velocidade, se não for a normal).
  `falar_reacoes` também entrou no menu Exibição, junto das outras.
- Voz e áudio recebidos já tocados: a linha da mensagem diz "ouvida" ao
  andar pela lista ("mensagem de voz, 12 segundos, ouvida"). Marcado
  (`extras.ouvida`, `Janela._marcar_ouvida`) quando começa a tocar no
  Aurora Social, com ou sem janela, e guardado no banco. Também chega de fora: no
  WhatsApp, o recibo `PLAYED_SELF` (toquei no celular) vira
  `MensagemAtualizada(motivo="ouvida")`; no Telegram, `media_unread` falso ao
  receber. Não entra em citações nem em mensagens minhas; mensagens antigas
  sem informação não dizem "não ouvida".
- Áudios em sequência ganhou um terceiro modo, `bloco`: toca os áudios
  seguidos e para na primeira mensagem que não for áudio (3 áudios, um
  texto, 2 áudios: toca os 3 e para). `sim` continua tocando todos da
  conversa, pulando o que não é áudio, e é o padrão; `nao` toca um só.
- Ainda de fora: votos de enquete (cifrados com a chave da enquete) e o
  histórico de edições (só o texto mais novo fica).
- Telegram não foi mexido: o Telethon entrega reações e edições por outros
  eventos, que ainda não são tratados.
- Não verificado com um WhatsApp real: os eventos foram montados a partir
  das definições do neonize.

## 2026.10.15.6

Mensagens de grupo que o Aurora Social não mostrava.

- Causa: quando alguém fala num grupo depois de trocar a chave de envio (o
  que acontece a cada tanto tempo, ao entrar gente ou trocar de aparelho), o
  pacote traz duas partes cifradas, a chave (`pkmsg` ou `msg`) e o conteúdo
  (`skmsg`), e o whatsmeow entrega **dois eventos com o mesmo ID**: primeiro
  só a chave, depois o texto. `_ao_receber` marcava o ID como visto antes de
  saber se havia conteúdo, e descartava o segundo evento, o do texto.
- Nos logs de 14/10: das 292 mensagens que chegaram, os pacotes com uma só
  parte (`skmsg`) foram todos guardados (285 de 285) e os de duas partes
  nenhum (0 de 27). No grupo WinZapp havia 92 respostas a mensagens que o
  Aurora Social nunca guardou.
- Agora o ID só entra em `_vistas` depois que `converter` devolve uma
  mensagem. O evento repetido com conteúdo continua sendo ignorado.
- Mensagens perdidas antes desta versão não voltam sozinhas (o WhatsApp não
  as reenvia). Reações, votos e edições continuam sem aparecer.

## 2026.10.15.5

Chamadas de voz 1 a 1 no Telegram (interface acessível).

- `nucleo/chamadas.py` (sem wx): estados (`CHAMANDO`, `TOCANDO`,
  `CONECTANDO`, `EM_CHAMADA`, `ENCERRADA`), motivos de encerramento,
  `Chamada` (com o tempo em chamada), `apresentar` (título, texto, fala,
  botões visíveis em ordem de Tab, foco e som de cada estado),
  `motivo_da_excecao` e as durações para mostrar e para falar.
- `provedores/chamadas_telegram.py`: `ChamadasTelegram`, sobre o py-tgcalls
  3.x (NTgCalls), na thread e no cliente Telethon do provedor. Liga, atende,
  recusa, desliga, silencia e troca microfone e saída de som no meio da
  chamada; recusa sozinha uma segunda chamada recebida. Sem o py-tgcalls as
  chamadas ficam desligadas e nada mais muda (`suporta_chamadas` falso).
  Microfone e saída são os do Windows, vistos pela NTgCalls, sem FFmpeg.
- `Provedor`: `ligar`, `atender_chamada`, `encerrar_chamada`,
  `silenciar_chamada`, `trocar_dispositivos`, `dispositivos_de_audio` e
  `suporta_chamadas`. Evento novo `EstadoChamada`.
- `interface/chamada.py`: `DialogoChamada`, uma janela só que muda de estado.
  Foco em Atender ao tocar e em Desligar nos outros estados; Esc recusa ou
  cancela, mas não desliga uma chamada já conectada.
- Janela principal: menu Chamada (Ligar Ctrl+Shift+L, Janela da chamada
  Ctrl+Shift+J, Silenciar Ctrl+Shift+K, Tempo, Desligar Ctrl+Shift+H);
  pergunta antes de fechar o Aurora Social com uma chamada aberta. Opção "Som de
  chamada" (`toque_chamada`) e dispositivos guardados em `chamada_microfone`
  e `chamada_saida`. Sons novos: `toque`, `chamando`, `desligada`.
- **Cuidado com o COM**: listar microfones e saídas pela NTgCalls na thread
  da interface derruba o processo (o wx inicia o COM no modo dele). Os
  nomes são listados só na thread do provedor (`atualizar_dispositivos`) e
  `dispositivos()` devolve o cache. Reproduzido fora do app com um
  `wx.App` e corrigido com uma thread separada.
- `__main__`: `faulthandler` grava em `logs\\falha-nativa.log` onde cada
  thread estava quando uma biblioteca nativa derruba o processo.
- Só conversas privadas do Telegram. Não há aviso de chamada perdida na
  conversa, nem vídeo, nem chamada pelo WhatsApp.
- Testado com um py-tgcalls simulado e com a janela simulada; chamada real
  de saída de 45 s medida no experimento 9 (docs/decisoes.md). **Não
  verificado**: chamada recebida, leitura pelo NVDA da janela da chamada,
  troca de dispositivo no meio da chamada e quedas de rede.

## 2026.10.15.4

- Grupo renomeado com o Aurora Social fechado (ou sem receber o aviso) continuava
  com o nome antigo: o aviso da 2026.10.15.3 só vale ao vivo. Agora o WhatsApp
  é consultado (`get_joined_groups`) no fim da sincronia ao conectar e a cada
  atualização manual das conversas (`_atualizar_nomes_de_grupos`), e os grupos
  com nome diferente são corrigidos. Grupos sem conversa local são ignorados.
  O Telegram já refazia os nomes ao conectar.
- Não verificado com um WhatsApp real: depende de `get_joined_groups` trazer
  o nome atual de todos os grupos.

## 2026.10.15.3

- Grupo renomeado não aparecia no Aurora Social: o nome só era buscado enquanto
  estava como "Grupo". WhatsApp: passa a ouvir `GroupInfoEv` (campo `Name`)
  e `JoinedGroupEv` (`GroupInfo.GroupName`, reenviado ao entrar/reconectar) e
  troca o nome da conversa já conhecida (`_renomear_grupo`). Telegram: passa a
  ouvir `events.ChatAction` e usa `new_title`. A janela atualiza o rótulo
  "Mensagens de ..." e o título quando a conversa aberta muda de nome.
- Só vale para mudanças que acontecerem com o Aurora Social aberto (ou que o
  WhatsApp reenviar ao reconectar). Não verificado com um WhatsApp real: os
  campos foram conferidos nas definições do neonize, e a entrega do evento
  `GroupInfoEv` depende do servidor.

## 2026.10.15.2

Janela de configurações (etapa 4).

- `nucleo/configuracoes.py`: `ModeloConfiguracoes`, sem wx: categorias (com
  "Avançado" por último), busca por `config.buscar_opcoes`, valores
  pendentes (voltar ao valor atual desfaz) e `aplicar`, que entrega as
  mudanças na ordem de `config.OPCOES` (o passo da velocidade antes da
  velocidade).
- `interface/configuracoes.py`: `DialogoConfiguracoes`. Busca no alto,
  categorias numa lista vertical, opções da categoria como CheckBox ou
  Choice; a descrição é falada pelo programa 0,4 s depois do foco (F1
  repete; a opção `falar_descricoes`, padrão ligada, desliga a fala
  automática), e não é um texto da janela: o NVDA lê todos os textos fixos ao
  abrir a janela. `wx.Accessible` foi tentado e derrubou o processo. OK,
  Cancelar e Aplicar. Com
  busca, a categoria "Resultados da busca" aparece primeiro.
- Janela principal: Menu, Configurações... (Ctrl+,). `_aplicar_opcao` usa os
  mesmos efeitos e avisos falados dos menus e mantém os itens de menu
  marcados. Os menus de hoje continuam.
- Cobre só as opções que já existem em `config.OPCOES`; sons de eventos,
  backup e ordem das informações entram nas próximas versões.
- Não verificado com leitor de tela: a ordem de Tab e a leitura dos
  controles foram conferidas só por teste de fumaça com o wx real.

## 2026.10.15.1

Velocidade do áudio.

- `midia/velocidade.py`: escala de 0,25x a 3x, em passos de 0,25, 0,5 ou 1
  (`valores`, `ajustar`, `proxima`, `rotulo`) e `Esticador` (WSOLA em numpy:
  trechos de 32 ms, corte escolhido por correlação normalizada; muda o
  tempo sem mudar o tom). Custo de ~1% de CPU; medido só com senoides e a
  amostra de voz, sem ouvido humano.
- `Reprodutor.velocidade`: 1,0 lê direto do arquivo; outro valor passa pelo
  esticador, vale na hora (tocando ou não); posição, `ir_para` e fim de
  arquivo acompanham. No MediaCtrl (vídeo, m4a) usa `SetPlaybackRate`, e o
  tom pode acompanhar.
- Opções `audio_passo_velocidade` (0,25 / 0,5 / 1) e `audio_velocidade`
  (padrão 1x); trocar o passo leva a velocidade ao valor mais próximo
  permitido.
- Janela: Menu, Mídias, Áudio mais rápido (Ctrl+Shift+Up), mais lento
  (Ctrl+Shift+Down), Velocidade normal (Ctrl+Shift+0), Velocidade do áudio...
  e Passo da velocidade do áudio... Vale também para o áudio que já está
  tocando. No player: botões Mais rápido e Mais lento e as teclas + e -.
- A velocidade é única (vale para todos os áudios) e fica entre sessões.

## 2026.10.15.0

Links e botões de endereço pelo Tab.

- `modelos.itens_de_link(msg)`: links do texto ou da legenda (e os escondidos
  em `extras.links`) mais os botões de endereço do Telegram (`extras.botoes`),
  só http/https, sem repetir endereço. Rótulos "Link: ..." e "Botão: ...".
- Janela: até 12 `wx.Button` (`botoes_link`) criados logo depois dos botões
  de resposta, na ordem de Tab; aparecem para a mensagem selecionada, em
  qualquer tipo (texto, foto, vídeo, áudio, documento). Enter no botão abre
  no navegador (`dialogos.abrir_link`) e fala "Abrindo no navegador.".
  `_atualizar_botoes` agora considera ações e links na mesma chave.
- `formatar`: "com N links (Tab)" para qualquer tipo (antes só mídia, "com
  link (Enter)"). A lista de links dos detalhes segue existindo, inclusive
  para além dos 12 botões.
- Enter na lista de mensagens: mídia (inclusive com link na legenda) abre a
  mídia; mensagem só de texto abre `dialogos.mostrar_mensagem` (texto somente
  leitura, Copiar texto e Fechar; Esc fecha). Os detalhes ficam só em Alt
  Enter (e no menu Mensagem). `_copiar_texto` é comum a Control Shift C e à
  caixa. Mensagem local ainda "enviando" continua abrindo os detalhes.
- Não verificado com o NVDA.

## 2026.10.14.16

Etapa 3b: enviar arquivos e gravar nota de voz.

- `midia/gravador.py`: `Gravador` (iniciar/parar/cancelar) com duas fontes.
  Microfone: sounddevice, mono, 48 kHz (ou a taxa padrão, reamostrada).
  Som interno: loopback do WASAPI pela `soundcard` (a sounddevice do Windows
  não tem loopback), downmix para mono. A fonte abre dentro da thread da
  gravação (COM e PortAudio numa thread só). Grava em WAV temporário e, ao
  parar, converte em blocos para Ogg/Opus 48 kHz mono. Sem limite de memória;
  `maximo_segundos` para sozinho. Medida: saída muda < -50 dBFS é avisada.
- `midia/envio.py`: `preparar` devolve `Anexo` (tipo, MIME, duração,
  dimensões, tamanho). MP4/MOV pelo leitor próprio (`mp4.ler`), HEVC avisa,
  MKV/AVI/BMP/HEIC/GIF vão como documento, limite de 2 GB, voz exige Ogg/Opus.
- `Provedor.enviar_arquivo(conversa_id, anexo, legenda)`. WhatsApp: foto e
  documento pelo neonize; vídeo e áudio/voz montados à mão com `upload`
  (como nos experimentos); roda numa thread própria para o upload não travar
  a fila de texto. Telegram: `send_file` (voz com `DocumentAttributeAudio`,
  vídeo com `DocumentAttributeVideo`). O arquivo enviado é copiado para o
  armazém da conversa (gravações temporárias são movidas) e registrado em
  `midias`, para abrir sem baixar. `_registrar_enviada` é o trecho comum de
  `_enviar` no WhatsApp e no Telegram.
- `EnvioFalhou.tipo`: a janela casa a mensagem local "enviando" pelo texto e
  pelo tipo (numa mídia, aceita outro tipo de mídia se o serviço classificar
  diferente).
- Janela: botões Anexar arquivo, Gravar do microfone e Gravar som do
  computador depois de Enviar (sem tecla de acesso: Alt abre o Menu); itens
  em Menu, Mídias (Ctrl+Shift+A, M, S). O texto da caixa vira legenda de
  foto, vídeo e documento. `dialogos.gravar_voz`: grava ao abrir, Parar,
  Ouvir, Enviar, Gravar de novo, Descartar (Esc).
- Mídia enviada não cita a mensagem respondida (a resposta continua
  pendente para o próximo texto). NÃO verificado no WhatsApp/Telegram reais:
  só testes com clientes simulados; o loopback foi verificado no computador
  de desenvolvimento (tom de 440 Hz tocado e recuperado a 440 Hz).
- Dependências novas: soundcard, numpy (já vinha com o neonize).

## 2026.10.14.15

- Botões de resposta viram controles de verdade (`wx.Button`, até 12, criados
  logo depois da lista de mensagens para ficarem na ordem de Tab). Aparecem só
  quando a mensagem selecionada tem botões/opções (`_atualizar_botoes`, chamado
  ao mudar a seleção e ao refazer a lista); o foco só é movido se o botão
  focado deixar de existir. A linha da mensagem ganha "com N botões (Tab)".
- Sem janela de confirmação, também no caminho pelos Detalhes. O resultado é
  falado quando chega: "Enviado: X" (a resposta aparece na conversa) ou o aviso
  de falha de sempre (`_acoes_enviadas` casa conta, conversa e rótulo).
- Variante EXPERIMENTAL tentada antes das outras para `buttonsMessage`: a
  resposta vai dentro de `documentWithCaptionMessage`. Motivo: o pacote do
  celular, como o servidor o repassou (log DEBUG de 20:29), traz `<biz>` vazio,
  sem o filho `<buttons_response/>` que o whatsmeow acrescenta ao nosso, e o
  servidor preserva filhos do `<biz>` em outras mensagens (`<buttons/>`,
  `<interactive>`). O whatsmeow só olha dentro de ViewOnce/ViewOnceV2/Ephemeral.
  NÃO verificado: se o servidor aceita, se o tipo/mediatype calculado muda e se
  a empresa entende a resposta embrulhada. O log nomeia a variante aceita.

## 2026.10.14.14

- Teste real: modelo (`templateButtonReplyMessage`) foi aceito e entendido;
  `buttonsResponseMessage` foi recusado com 479 nas três variantes, mesmo
  citando a mensagem inteira. Como o conteúdo vai criptografado, a recusa é do
  pacote (stanza), possivelmente do nó `<biz><buttons_response/>` que o
  whatsmeow acrescenta. Para ver os pacotes: opção "Registro técnico detalhado
  do WhatsApp" (menu Depurar, vale na próxima abertura), que põe o lado em Go
  em nível DEBUG (`_ligar_log_detalhado`).

## 2026.10.14.13

- Resposta de botão: o servidor devolveu 479 (formato recusado) ao enviar um
  `buttonsResponseMessage` citando só o texto. O celular cita a mensagem
  inteira (`quotedMessage.buttonsMessage` com os botões), responde na conversa
  LID e inclui `messageSecret`. Agora a mensagem com botões guarda
  `extras.original` (JSON sem miniaturas) e a resposta tenta, nesta ordem,
  "como o celular (conversa LID)", "citando a mensagem inteira" e "citação
  simples", passando à seguinte só se o erro for 479. O log diz qual variante
  foi aceita ou recusada. Só vale para mensagens que chegarem depois desta
  versão (as antigas só têm a citação simples).

## 2026.10.14.12

- Log de envio falhado agora traz o tipo, a mensagem e o traceback do erro e,
  nas respostas de botão, o tipo/id/índice do botão ("resposta de botão: ...").

## 2026.10.14.11

PR #12: menu Depurar.

- `nucleo/depuracao.py`: `texto_mensagem` e `texto_conversa`.
- Tabela `depuracao` (esquema 7) e `Banco.depuracao` (modo, `config.depuracao`,
  padrão desligado): `guardar_depuracao` mantém as 500 mais recentes;
  desligar apaga (`limpar_depuracao`).
- WhatsApp: `estrutura_bruta` (sem miniaturas nem chaves de mídia) guardada
  no caminho ao vivo e no histórico; `depurar_conversa` mostra como o nome foi
  achado. Telegram ainda sem estrutura original.
- Janela: menu Depurar (mensagem Ctrl+Shift+D, conversa, modo);
  `dialogos.mostrar_depuracao` com Copiar tudo e Salvar em arquivo
  (`config.pasta_depuracao`: C:\logs no Windows).
- `estrutura_interativa` passou a usar `_limpar`, compartilhado.

## 2026.10.14.10

PR #11: tocar nos botões de resposta e nas listas do WhatsApp.

- `extras.acoes`: `acoes_do_whatsapp` guarda botões de resposta rápida de
  modelo (`modelo`), `buttonsMessage` (`botoes`), `quick_reply` de mensagem
  interativa (`fluxo`) e linhas de `listMessage` (`lista`).
- `Provedor.responder_acao(msg, acao)`; WhatsApp monta
  `templateButtonReplyMessage` (selectedID/DisplayText/Index),
  `buttonsResponseMessage`, `listResponseMessage` ou
  `interactiveResponseMessage`, citando a mensagem original.
- Janela de detalhes: lista "Botões de resposta e opções"; Enter confirma
  ("Enviar o botão ... para ...?") e envia. `EnvioFalhou.devolver_texto`
  evita devolver o rótulo do botão à caixa de digitação.
- Não verificado no WhatsApp real: só o modelo de resposta rápida tem dados
  reais no log; `fluxo`, `lista` e `botoes` seguem o protocolo, sem teste real.
  Ainda sem toque: `single_select` do fluxo nativo, pagamento, ligar.

## 2026.10.14.9

PR #10: nome verificado de empresas.

- `_consultar_empresas`: o whatsmeow grava o nome verificado (`BusinessName`)
  no armazenamento de contatos ao rodar `get_user_info`, mas não o devolve em
  `UserInfo.VerifiedName`. Agora, depois da consulta, lê-se
  `contact.get_contact(jid).BusinessName`. O log "consulta de empresa" mostra
  quantas conversas tiveram nome.

## 2026.10.14.8

PR #9: links escondidos, botões de link e menções.

- `Mensagem.extras` (JSON: `links`, `botoes`, `mencoes`) e coluna `extras` no
  banco, esquema 6 (migração automática).
- Foto, vídeo, áudio e documento com link na legenda: a linha diz "com link
  (Enter)", o Enter abre os detalhes com os links e Ctrl+O abre a mídia (`tem_links`).
- WhatsApp: nome de conversa nunca é o código interno. `_nome_contato` resolve
  LID→número, tenta agenda > perfil > nome de empresa > telefone e, sem nada,
  "Contato sem nome" (`parece_codigo`, `SEM_NOME`). Conversas já guardadas com
  código são renomeadas na próxima mensagem. Canais (`newsletter`) viram
  conversa do tipo `canal`, com o nome vindo de `get_newsletter_info`.
- Detalhes da mensagem: recibos (entregue/lida) mostram o nome de quem recebeu
  (`Provedor.nome_de_participante`; WhatsApp usa `_nome_contato`), senão
  "+telefone" ou "Contato sem nome", nunca o JID.
- WhatsApp, mensagens de empresa: `texto_estruturado` lê botões, modelos,
  interativas (header/body/footer), listas, respostas a botões e pedidos como
  texto; `botoes_do_whatsapp` extrai botões de link (modelo e `cta_url`).
  Tipo não reconhecido continua `OUTRO`, mas o texto traz o nome do campo
  ("tipo do WhatsApp: ...") e vai para o log. Nome verificado da empresa
  (`nome_verificado`) vira nome da conversa/autor; conversas só com telefone
  tentam de novo a cada mensagem.
- WhatsApp: mensagem interativa sem texto (ex.: `payment_info`) vira "mensagem
  interativa: solicitação de pagamento"; a primeira mensagem ao vivo de uma
  conversa só com telefone grava se o perfil e o nome verificado vieram.
- Registro: a primeira linha de cada execução traz a versão e a pasta do código,
  para sabermos qual compilação gerou o log.
- WhatsApp, pelo diagnóstico do projeto: fotos/vídeos de álbum (`associatedChildMessage`)
  e comentários (`commentMessage`) passam a aparecer (envelopes); cabeçalho
  de álbum, aviso de grupo mencionado em status e aviso de histórico são
  ignorados (controle); convite de grupo vira "convite para o grupo: nome";
  botões e opções de lista aparecem no texto ("Botões: ...", "Opções: ...").
  A consulta de nome de empresa agora também roda em lote para as conversas
  do histórico que só têm telefone (`_consultar_empresas`).
- WhatsApp: mensagens de empresa com botões/lista gravam no log o formato
  (`estrutura_interativa`, linha "mensagem interativa: ..."), sem imagens nem
  textos longos, para implementarmos o toque nos botões com dados reais.
- WhatsApp: conversa só com telefone consulta `get_user_info` (na fila) e usa
  o nome verificado da empresa, se vier; o resultado da consulta vai para o
  log ("consulta de empresa para ...").
- WhatsApp, conversa privada: remetente sem nome de perfil usa o nome da
  conversa como autor (antes: "Desconhecido").
- Telegram: entidades `MessageEntityTextUrl`/`Url` (posições em UTF-16),
  `Mention` (@usuario, resolvido com `get_entity`, com cache e no máximo 10
  buscas novas por lote) e `MentionName`; botões só de link, nos formatos novo
  (`InlineButtonTypeUrl`) e antigo (`KeyboardButtonUrl`) do Telethon.
- WhatsApp: `mentionedJID` do `ContextInfo`; nome = agenda > perfil > nome
  verificado de empresa > telefone (também em `_nome_contato`); `@número` do
  texto vira `@nome`; endereços LID viram o número quando conhecido.
- Janela de detalhes: listas Links, Botões de link e Pessoas mencionadas; na
  pessoa, Enter abre a conversa (criada vazia se não existir; passa a existir
  no primeiro envio, nos dois provedores).

## 2026.10.14.0

Etapa 3a: receber e abrir mídias.

- `midia/armazem.py`: mídias só em `%APPDATA%\Aurora Social\midias\<conta>\
  <hash da conversa>\<id>_<nome>`; apagadas com a conta.
- `nucleo/midias.py` (`GerenteMidias`): downloads em threads próprias, com
  progresso, cancelamento e registro na tabela `midias`; baixa ao receber
  conforme a opção `midias_baixar` (`demanda` ou `automatico`, limite
  `midias_limite_auto_mb`).
- Provedores: `baixar_arquivo()` no Telegram (`download_media`) e no WhatsApp
  (`download_any` com a ficha guardada); arquivo escrito como `.parte` e
  renomeado ao fim.
- Banco, esquema 4: tabela `fichas` (dados de download do WhatsApp, sem
  miniatura nem citação), gravada para mensagens novas e do histórico.
- `midia/reprodutor.py`: áudio com soundfile + sounddevice, lendo aos poucos;
  `interface/visualizadores.py`: imagem, áudio, vídeo (`wx.media.MediaCtrl`),
  texto e documento, todos em janelas do app.
- Menu: Mensagem (abrir, baixar, salvar cópia) e submenu Mídias.
- Dependências novas: soundfile, sounddevice.
- Telegram: download em partes de 512 KB, 8 em paralelo; log com a velocidade.
- Vídeo (MediaCtrl) começa a tocar sozinho mesmo sem o aviso de "carregou".
- Título da janela mostra o progresso da sincronia (`ProgressoSincronia`) e
  dos downloads.
- Janela: Esc fecha a conversa (só as conversas ficam); a caixa de digitar
  fica visível enquanto a conversa está aberta e o rascunho é guardado ao sair.
- Detalhes da mensagem: lista de links (http, https, www) que abrem no
  navegador padrão com Enter ou Espaço.
- Menu de contexto/Mensagem: Ir para a mensagem respondida (busca no banco
  se estiver fora da lista); Esc volta para a resposta.
- Respostas citam, depois do texto, um trecho da original (do banco, se fora da
  lista). Opção `audio_sequencia` (padrão sim): ao fim de um áudio sem janela
  toca o próximo áudio/voz da conversa.
- Conversa com não lidas abre sempre no marcador (mesmo com uma só); sem não
  lidas, reabre no ponto em que você parou (na última, se parou no fim). Banco na versão 5
  (tabela `posicoes`). A lista de conversas lembra a conversa selecionada.
- Atalhos: Alt+1 conversas, Alt+2 marcador de não lidas (na conversa) ou
  próxima conversa com não lidas (na lista), Alt+3 mensagens. Saem Ctrl+1,
  Ctrl+2 e Ctrl+U; Ctrl+N fica reservado para nova conversa.
- Vídeo (MediaCtrl) não repete mais: a nova tentativa de Play só vale antes
  de o vídeo andar; ao acabar e voltar ao início, marca como terminado.
- Conversa com não lidas abre com o foco no item "Início das mensagens não
  lidas" (com a contagem); seta para baixo lê a primeira. O foco só vai para a
  lista depois que a seleção está no lugar (uma fala só).
- Nada move a seleção da lista de mensagens sozinho (envio, mensagens
  novas, recargas): mensagens novas são só acrescentadas ao fim da lista.
- Opção `audio_janela`: Enter em áudio/voz toca sem janela (padrão) ou abre o
  player em janela; Enter pausa, Esc para.
- Lista de conversas só é refeita quando algo muda (o NVDA repetia o foco
  durante a sincronia).
- WhatsApp: se a conexão cair sem pedido, reconecta sozinho (esperas de 3 a
  120 s); se o histórico estava chegando, avisa "sincronia interrompida em N%"
  (título, fala) e oferece conectar de novo.

## 2026.10.13.0

- Menu único "Menu" com submenus (`wx.Menu.AppendSubMenu`); atalhos mantidos.
- `aurora_social.VERSAO` passa a `ano.mês.dia.dígito`; `versao_valida()`.
- `config.OPCOES`: registro de opções (chave, rótulo, categoria, padrão,
  descrição) e `buscar_opcoes()`, base da janela de configurações.
- Pasta temporária própria (`%APPDATA%\Aurora Social\temp`), limpa ao abrir e ao
  fechar.
- Banco, esquema 3: tabelas `recibos` (por participante), `status` (status
  do WhatsApp) e `midias` (arquivos baixados).
- WhatsApp: recibos de entrega, leitura e reprodução gravados com hora;
  `status@broadcast` vai para a tabela `status`, não para as conversas.
- `nucleo/paginas.py`: guia e novidades gerados com a versão atual.

## 2026.10.12

Etapas 1 e 2 (Telegram e WhatsApp com texto, histórico e pareamento
acessível), PRs #2 a #6.
