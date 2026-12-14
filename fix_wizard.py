# Me Protect — correções do setup wizard:
# 1. Passo 1 (config restrita) nunca completava: dependia da acessibilidade (passo 2!)
#    -> agora completa quando o usuario confirma que liberou (ou acessibilidade ativa)
# 2. Nao re-detectava ao VOLTAR das configuracoes do sistema -> WidgetsBindingObserver
# 3. Texto do passo acessibilidade prometia leitura do WhatsApp; o servico real e o de
#    pareamento Wi-Fi automatico (AdbPairingAccessibilityService) -> texto honesto
import re

p = r"C:\Users\azure\Downloads\protect\meprotect\app\lib\screens\setup_screen.dart"
s = open(p, encoding="utf-8").read()

# 1. classe observa o ciclo de vida
s = s.replace(
    "class _SetupScreenState extends State<SetupScreen> {",
    """class _SetupScreenState extends State<SetupScreen>
    with WidgetsBindingObserver {
  bool _voltouDoPasso1 = false;""",
)

# 2. registrar observer + re-checar no resumed
s = s.replace(
    """  @override
  void initState() {
    super.initState();
    _atualizar();
  }""",
    """  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _atualizar();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // voltando das configuracoes do sistema: re-detecta tudo na hora
    if (state == AppLifecycleState.resumed) {
      _atualizar();
    }
  }""",
)

# 3. passo 1: ok se confirmou OU acessibilidade ativa
s = s.replace(
    """    final estado = _estado[_passos[i]['chave']];
    if (_passos[i]['chave'] == 'restrictedSettings') {
      // "configuração restrita" não tem como detectar por API: se a
      // acessibilidade já foi aceita, a restrita também foi liberada
      return _estado['accessibility'] == true;
    }""",
    """    final estado = _estado[_passos[i]['chave']];
    if (_passos[i]['chave'] == 'restrictedSettings') {
      // "configuração restrita" não tem detecção por API (o Android não
      // expõe): considera liberado quando o usuário confirma que fez,
      // ou quando a acessibilidade (que depende dela) já está ativa
      return _voltouDoPasso1 || _estado['accessibility'] == true;
    }""",
)

# 4. marcar confirmacao do passo 1 na acao
s = s.replace(
    """      case 'restrictedSettings':
        await SetupBridge.openAppInfo();
        break;""",
    """      case 'restrictedSettings':
        await SetupBridge.openAppInfo();
        _voltouDoPasso1 = true;
        break;""",
)

# 5. texto honesto do passo acessibilidade
s = s.replace(
    """      'explicacao': 'Permite que o Me Protect leia a tela do WhatsApp para '
          'analisar a conversa e avisar se for golpe. É ele também que '
          'permite o botão flutuante "Analisar conversa". Nas Configurações, '
          'procure "Me Protect" na lista de serviços de acessibilidade e '
          'ative.',""",
    """      'explicacao': 'Permite o pareamento Wi-Fi automático que habilita a '
          'gravação das chamadas, e a automação que abre o aviso de golpe '
          'durante as ligações. Nas Configurações, procure "Me Protect" na '
          'lista de serviços de acessibilidade e ative o serviço.',""",
)

# 6. no passo 1, apos voltar, mostrar CONTINUAR (o botao de abrir continua disponivel)
s = s.replace(
    """          if (!_passoOk(_passoAtual))
            FilledButton.icon(
              onPressed:
                  _aguardandoRetorno ? null : () => _acaoDoPasso(_passoAtual),
              icon: _aguardandoRetorno
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.open_in_new),
              label: Text(_aguardandoRetorno
                  ? 'Aguardando você conceder...'
                  : passo['botao'] as String),
            )
          else
            FilledButton.icon(
              onPressed: () => setState(() => _passoAtual = _passoAtual + 1),
              icon: const Icon(Icons.arrow_forward),
              label: const Text('CONTINUAR'),
            ),""",
    """          if (!_passoOk(_passoAtual))
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                FilledButton.icon(
                  onPressed:
                      _aguardandoRetorno ? null : () => _acaoDoPasso(_passoAtual),
                  icon: _aguardandoRetorno
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.open_in_new),
                  label: Text(_aguardandoRetorno
                      ? 'Aguardando você conceder...'
                      : passo['botao'] as String),
                ),
                // passo 1: nao ha como o Android reportar a liberação —
                // deixa o usuario seguir quando confirmar que fez
                if (_passos[_passoAtual]['chave'] == 'restrictedSettings' &&
                    _voltouDoPasso1)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: OutlinedButton.icon(
                      onPressed: () =>
                          setState(() => _passoAtual = _passoAtual + 1),
                      icon: const Icon(Icons.arrow_forward),
                      label: const Text('JÁ LIBEREI — CONTINUAR'),
                    ),
                  ),
              ],
            )
          else
            FilledButton.icon(
              onPressed: () => setState(() => _passoAtual = _passoAtual + 1),
              icon: const Icon(Icons.arrow_forward),
              label: const Text('CONTINUAR'),
            ),""",
)

open(p, "w", encoding="utf-8").write(s)
print("setup_screen.dart corrigido (6 patches)")
