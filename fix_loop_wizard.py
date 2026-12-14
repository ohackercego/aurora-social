# Loop infinito do passo acessibilidade: o _atualizar() recalcava _passoAtual
# = _primeiroPendente() a cada checagem, anulando o avanco manual do CONTINUAR
# (e uma leitura instavel fazia voltar). Fix:
#  - _atualizar() NAO mexe mais no _passoAtual (so atualiza o estado)
#  - o pulo pro primeiro pendente acontece so na primeira medicao
#  - latch de acessibilidade: uma vez vista ativa, permanece verde
p = r"C:\Users\azure\Downloads\protect\meprotect\app\lib\screens\setup_screen.dart"
s = open(p, encoding="utf-8").read()

# 1. campos novos
s = s.replace(
    """  Map<String, bool> _estado = {};
  bool _carregando = true;
  bool _aguardandoRetorno = false;""",
    """  Map<String, bool> _estado = {};
  bool _carregando = true;
  bool _aguardandoRetorno = false;
  bool _primeiraMedicao = true;
  bool _acessVista = false; // latch: acessibilidade vista ativa permanece verde""",
)

# 2. _atualizar sem reset do passo + latch
s = s.replace(
    """  Future<void> _atualizar() async {
    final estado = await SetupBridge.checkAll();
    if (!mounted) return;
    setState(() {
      _estado = estado;
      _carregando = false;
      _passoAtual = _primeiroPendente();
    });""",
    """  Future<void> _atualizar() async {
    final estado = await SetupBridge.checkAll();
    if (!mounted) return;
    if (estado['accessibility'] == true) {
      _acessVista = true;
    }
    setState(() {
      _estado = estado;
      _carregando = false;
      // o pulo para o primeiro passo pendente so vale na primeira medicao;
      // depois, o progresso do usuario (CONTINUAR) nunca e desfeito
      if (_primeiraMedicao) {
        _passoAtual = _primeiroPendente();
        _primeiraMedicao = false;
      }
    });""",
)

# 3. passoOk da acessibilidade com latch
s = s.replace(
    """      return _voltouDoPasso1 || _estado['accessibility'] == true;
    }""",
    """      return _voltouDoPasso1 || _estado['accessibility'] == true;
    }
    if (_passos[i]['chave'] == 'accessibility') {
      return _acessVista || estado == true;
    }""",
)

open(p, "w", encoding="utf-8").write(s)
print("latch + sem reset ok")
