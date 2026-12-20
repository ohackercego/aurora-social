# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Navegador interno simples: abre um link dentro do Aurora Social pelo WebView2
(Edge), em vez do navegador padrao do Windows. So a pagina, Voltar, Avancar,
Recarregar e Fechar - sem barra de endereco, porque a pessoa so chega aqui
por um link, nunca digita um endereco a mao.

O "import wx.html2" fica dentro das funcoes, nunca no topo do arquivo: um
wx falso (testes que poem sys.modules["wx"]) nao e um pacote de verdade e
quebraria so de importar este modulo, mesmo sem usar WebView nenhum."""
import json
import logging
import os
import re

import wx

from aurora_social import NOME, config
from aurora_social.nucleo import sites_navegador as sites

log = logging.getLogger("aurora_social.navegador")

MANIPULADOR = "aurora_socialNavegador"
# O foco fica dentro da pagina, que e um controle do Edge: as teclas nem
# chegam ao wx (por isso o menu e o Esc da janela nao respondiam, e o Alt
# ficava com o Edge, que fazia o NVDA demorar). O script pega as duas na
# pagina e avisa o Aurora Social: Esc fecha e Alt, sozinho, abre o menu.
SCRIPT_DAS_TECLAS = """
(function () {
  var so_alt = false;
  window.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !e.altKey && !e.ctrlKey && !e.shiftKey) {
      e.preventDefault();
      window.%(m)s.postMessage('fechar');
    } else if (e.key === 'Alt') {
      so_alt = true;
      e.preventDefault();
    } else {
      so_alt = false;
      var a = %(atalhos)s;
      for (var i = 0; i < a.length; i++) {
        var t = a[i];
        if (e.ctrlKey === t.c && e.altKey === t.a && e.shiftKey === t.s &&
            (e.key.length === 1 ? e.key.toUpperCase() : e.key) === t.k) {
          e.preventDefault();
          window.%(m)s.postMessage(t.x);
          break;
        }
      }
    }
  }, true);
  window.addEventListener('keyup', function (e) {
    if (e.key === 'Alt') {
      e.preventDefault();
      if (so_alt) { window.%(m)s.postMessage('menu'); }
      so_alt = false;
    }
  }, true);
})();
"""

# Lembrar o que a pessoa marca e preenche, e a senha. So a pagina de cima
# (nao os quadros dentro dela). Manda ao Aurora Social so o que a PESSOA mexeu
# (evento confiavel); o que o proprio script devolve a pagina nao conta.
# O Aurora Social devolve tudo pelas duas funcoes do fim (__tzRestaurar e
# __tzPreencherSenha), depois que a pagina carrega, e elas ficam atentas
# ate 15 s a campos que a pagina monte depois.
SCRIPT_DOS_SITES = r"""
(function () {
  if (window.top !== window) { return; }
  var M = window.%(m)s;
  // so eventos da pessoa (o flag e dos testes automaticos)
  function confiavel(e) { return e.isTrusted || window.__tzTeste === true; }
  var IGNORAR = /^(password|hidden|file|submit|button|image|reset)$/i;
  var SENSIVEL = /(card|cartao|cart[aã]o|cvv|cvc|otp|token|pass|senha|cpf|iban)/i;
  function campos() {
    return Array.prototype.slice.call(
      document.querySelectorAll('input,select,textarea'));
  }
  function visivel(el) {
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  }
  function chave(el) {
    var t = (el.type || el.tagName || '').toLowerCase();
    var id = el.name || el.id;
    if (!id) { id = '#' + campos().indexOf(el); }
    if (t === 'radio') { return 'r:' + id; }
    if (t === 'checkbox') { return 'c:' + id + ':' + (el.value || ''); }
    return 't:' + id;
  }
  function guardavel(el) {
    var t = (el.type || '').toLowerCase();
    if (IGNORAR.test(t)) { return false; }
    var ac = (el.getAttribute('autocomplete') || '').toLowerCase();
    if (ac.indexOf('cc-') === 0 || ac === 'one-time-code') { return false; }
    return !SENSIVEL.test((el.name || '') + ' ' + (el.id || '') + ' ' + ac);
  }
  function valorDe(el) {
    var t = (el.type || '').toLowerCase();
    if (t === 'checkbox') { return el.checked ? '1' : '0'; }
    if (t === 'radio') { return el.checked ? (el.value || '') : null; }
    return el.value;
  }
  var fila = {}, relogio = null;
  function enviarCampos() {
    relogio = null;
    var f = fila; fila = {};
    M.postMessage(JSON.stringify({t: 'campos', c: f}));
  }
  function mexeu(e) {
    if (!confiavel(e)) { return; }
    var el = e.target;
    if (!el || !el.tagName || !/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) { return; }
    if (!guardavel(el)) { return; }
    var v = valorDe(el);
    if (v === null) { return; }
    fila[chave(el)] = v;
    if (relogio) { clearTimeout(relogio); }
    relogio = setTimeout(enviarCampos, 800);
  }
  document.addEventListener('change', mexeu, true);
  document.addEventListener('input', mexeu, true);

  function definir(el, valor) {
    var proto = el.tagName === 'SELECT' ? HTMLSelectElement.prototype :
      el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype :
      HTMLInputElement.prototype;
    var d = Object.getOwnPropertyDescriptor(proto, 'value');
    if (d && d.set) { d.set.call(el, valor); } else { el.value = valor; }
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
  }
  function restaurar(dados) {
    campos().forEach(function (el) {
      if (el.__tzFeito || !guardavel(el)) { return; }
      var k = chave(el);
      var t = (el.type || '').toLowerCase();
      var alvo = dados[k];
      if (t === 'radio') {
        // um radio por valor: a chave e do grupo, o valor e o escolhido
        if (alvo === undefined) { return; }
        el.__tzFeito = true;
        if ((el.value || '') === alvo && !el.checked) { el.click(); }
        return;
      }
      if (alvo === undefined) { return; }
      el.__tzFeito = true;
      if (t === 'checkbox') {
        if (el.checked !== (alvo === '1')) { el.click(); }
      } else if (!el.value && alvo) {
        definir(el, alvo);
      }
    });
  }
  function atento(fazer) {
    fazer();
    var fim = Date.now() + 15000;
    var obs = new MutationObserver(function () {
      if (Date.now() > fim) { obs.disconnect(); return; }
      fazer();
    });
    obs.observe(document.documentElement, {childList: true, subtree: true});
    setTimeout(function () { obs.disconnect(); }, 15000);
  }
  window.__tzRestaurar = function (dados) { atento(function () { restaurar(dados); }); };

  // senha: depois de enviar o formulario (submit, clique em botao ou Enter)
  function campoDeSenha() {
    var s = campos().filter(function (el) {
      return (el.type || '').toLowerCase() === 'password' && visivel(el);
    });
    return s;
  }
  function campoDeUsuario(senha) {
    var todos = campos(), i = todos.indexOf(senha), achado = null;
    for (var j = 0; j < i; j++) {
      var t = (todos[j].type || 'text').toLowerCase();
      if (/^(text|email|tel|search|url)$/.test(t) && todos[j].value && visivel(todos[j])) {
        achado = todos[j];
      }
    }
    return achado;
  }
  var ultimo = '';
  function tentarSenha() {
    var s = campoDeSenha().filter(function (el) { return el.value; });
    if (s.length !== 1) { return; }   // 0: nada a guardar; 2+: troca/cadastro
    var u = campoDeUsuario(s[0]);
    var par = (u ? u.value : '') + '\u0000' + s[0].value;
    if (par === ultimo) { return; }
    ultimo = par;
    M.postMessage(JSON.stringify({t: 'senha', u: u ? u.value : '', s: s[0].value}));
  }
  document.addEventListener('submit', function (e) { if (confiavel(e)) { tentarSenha(); } }, true);
  document.addEventListener('click', function (e) {
    if (!confiavel(e)) { return; }
    var b = e.target && e.target.closest ?
      e.target.closest('button,input[type=submit],[role=button],a') : null;
    if (b) { tentarSenha(); }
  }, true);
  document.addEventListener('keydown', function (e) {
    if (confiavel(e) && e.key === 'Enter' && e.target && (e.target.type || '') === 'password') {
      tentarSenha();
    }
  }, true);

  window.__tzPreencherSenha = function (usuario, senha) {
    atento(function () {
      var s = campoDeSenha().filter(function (el) { return !el.value && !el.__tzFeito; });
      s.forEach(function (campo) {
        campo.__tzFeito = true;
        var u = null, todos = campos(), i = todos.indexOf(campo);
        for (var j = i - 1; j >= 0; j--) {
          var t = (todos[j].type || 'text').toLowerCase();
          if (/^(text|email|tel)$/.test(t) && visivel(todos[j])) { u = todos[j]; break; }
        }
        if (u && !u.value && usuario) { definir(u, usuario); }
        definir(campo, senha);
      });
    });
  };
})();
""" % {"m": MANIPULADOR}

# nome da tecla no navegador, para as que nao se escrevem como estao
TECLAS_DA_PAGINA = {"Up": "ArrowUp", "Down": "ArrowDown", "Left": "ArrowLeft",
                    "Right": "ArrowRight", "PgUp": "PageUp", "PgDn": "PageDown",
                    "Space": " ", "Esc": "Escape"}
# acao da janela -> chave do atalho (janela principal, Atalhos)
ATALHOS_DO_NAVEGADOR = (("copiar_link", "navegador_copiar_link"),
                        ("endereco", "navegador_endereco"),
                        ("leitura", "navegador_leitura"))


def normalizar_endereco(texto):
    """O que a pessoa digitou como endereco: sem esquema ganha https://;
    sem ponto nem esquema (ou com espacos) vira uma busca. "" se vazio."""
    from urllib.parse import quote_plus
    t = (texto or "").strip()
    if not t:
        return ""
    if re.match(r"^[a-z][a-z0-9+.-]*://", t, re.I) or             t.lower().startswith(("about:", "file:", "data:")):
        return t
    if " " not in t and t.lower().startswith("localhost"):
        return "http://" + t
    if " " not in t and "." in t:
        return "https://" + t
    return "https://www.google.com/search?q=" + quote_plus(t)


def atalhos_do_navegador():
    """{acao: combinacao} dos atalhos que a pessoa escolheu (so os com tecla)."""
    from aurora_social.nucleo import atalhos as nucleo_atalhos
    try:
        reg = nucleo_atalhos.Registro(config.Config().get("atalhos") or {})
    except Exception:
        return {}
    r = {}
    for acao, chave in ATALHOS_DO_NAVEGADOR:
        canon = reg.efetivo(chave)
        if canon:
            r[acao] = canon
    return r


def script_das_teclas(atalhos):
    from aurora_social.nucleo import atalhos as nucleo_atalhos
    lista = []
    for acao, canon in atalhos.items():
        c, a, sh, tecla = nucleo_atalhos.partes(canon)
        tecla = TECLAS_DA_PAGINA.get(tecla, tecla)
        if len(tecla) == 1:
            tecla = tecla.upper()
        lista.append({"c": c, "a": a, "s": sh, "k": tecla, "x": acao})
    return SCRIPT_DAS_TECLAS % {"m": MANIPULADOR,
                                "atalhos": json.dumps(lista)}


LARGURA_CELULAR = 430
ALTURA_CELULAR = 880


def _backend():
    """Backend do wx.html2: Edge no Windows, WebKit no Linux."""
    import wx.html2 as webview
    if os.name == "nt":
        return webview.WebViewBackendEdge
    return getattr(webview, "WebViewBackendWebKit",
                   getattr(webview, "WebViewBackendDefault", 0))


def disponivel():
    """True se o backend de navegador da plataforma estiver disponível."""
    try:
        import wx.html2 as webview
        return webview.WebView.IsBackendAvailable(_backend())
    except Exception:
        log.exception("não consegui consultar o backend do navegador")
        return False


class JanelaNavegador(wx.Frame):
    def __init__(self, pai, url, pedir_endereco=False):
        import wx.html2 as webview
        super().__init__(pai, title=NOME, size=(1000, 720))
        self._url = url
        self._atalhos = atalhos_do_navegador()
        self._sites = sites.SitesDoNavegador(
            os.path.join(config.pasta_dados(), "navegador_sites.json"))
        self._modo = sites.COMPUTADOR
        self._em_leitura = False
        self._tamanho_antes = None
        self._perguntando = False
        self._frase_recusada = False
        os.environ["WEBVIEW2_USER_DATA_FOLDER"] = config.pasta("webview")
        sites.definir_pasta_de_downloads(
            os.environ["WEBVIEW2_USER_DATA_FOLDER"],
            str(config.Config().get("navegador_pasta_downloads") or "").strip())
        painel = wx.Panel(self)
        self.web = webview.WebView.New(painel, backend=_backend())
        self.web.AddScriptMessageHandler(MANIPULADOR)
        self.web.AddUserScript(script_das_teclas(self._atalhos))
        self.web.AddUserScript(SCRIPT_DOS_SITES)
        self.web.Bind(webview.EVT_WEBVIEW_SCRIPT_MESSAGE_RECEIVED,
                      self._ao_mensagem_da_pagina)
        self.web.Bind(webview.EVT_WEBVIEW_TITLE_CHANGED, self._ao_titulo)
        self.web.Bind(webview.EVT_WEBVIEW_NAVIGATED, self._ao_navegado)
        self.web.Bind(webview.EVT_WEBVIEW_NAVIGATING, self._ao_navegar)
        self.web.Bind(webview.EVT_WEBVIEW_LOADED, self._ao_carregar)
        self.web.Bind(webview.EVT_WEBVIEW_ERROR, self._ao_erro)
        self.web.Bind(webview.EVT_WEBVIEW_NEWWINDOW, self._ao_nova_janela)

        # Os comandos ficam no menu que o Alt abre (botoes na tela atrasavam
        # o NVDA). Dois menus iguais: o da barra (foco na janela) e o que o
        # Alt, dentro da pagina, abre solto; um mesmo menu nao serve aos dois.
        self._montar_barra()
        # o foco fica dentro da pagina (um controle do Edge): o Esc tambem
        # e tratado aqui, antes de chegar a ela
        self.Bind(wx.EVT_CHAR_HOOK, self._ao_tecla)
        caixa = wx.BoxSizer(wx.VERTICAL)
        caixa.Add(self.web, 1, wx.EXPAND)
        painel.SetSizer(caixa)
        self._atualizar_botoes()
        # o site ja tem uma exibicao escolhida antes: vale desde o inicio
        if self._lembra() and self._sites.exibicao(url) == sites.CELULAR:
            self._aplicar_modo(sites.CELULAR)
        self.web.LoadURL(url)
        self.Show()
        if pedir_endereco:
            wx.CallAfter(self._pedir_endereco)

    def _montar_barra(self):
        menu, self._voltar, self._avancar = self._montar_menu()
        barra = wx.MenuBar()
        barra.Append(menu, "&Navegador")
        self.SetMenuBar(barra)

    def _montar_menu(self):
        menu = wx.Menu()
        voltar = menu.Append(wx.ID_ANY, "&Voltar	Alt+Left")
        avancar = menu.Append(wx.ID_ANY, "Ava&nçar	Alt+Right")
        recarregar = menu.Append(wx.ID_ANY, "&Recarregar	F5")
        endereco = menu.Append(wx.ID_ANY, self._rotulo(
            "&Ir para o endereço...", "endereco"))
        copiar = menu.Append(wx.ID_ANY, self._rotulo(
            "Copiar o &link da página atual", "copiar_link"))
        leitura = menu.Append(wx.ID_ANY, self._rotulo(
            "Exibir &página completa" if self._em_leitura
            else "Modo de &leitura (só o artigo)", "leitura"))
        externo = menu.Append(wx.ID_ANY, "Abrir no &navegador externo")
        celular = menu.AppendCheckItem(wx.ID_ANY, "&Exibição de celular")
        celular.Check(self._modo == sites.CELULAR)
        esquecer = menu.Append(wx.ID_ANY,
                               "Esquecer os dados salvos &deste site")
        menu.AppendSeparator()
        fechar = menu.Append(wx.ID_ANY, "&Fechar	Esc")
        voltar.Enable(self.web.CanGoBack())
        avancar.Enable(self.web.CanGoForward())
        self.Bind(wx.EVT_MENU, lambda e: self.web.GoBack(), voltar)
        self.Bind(wx.EVT_MENU, lambda e: self.web.GoForward(), avancar)
        self.Bind(wx.EVT_MENU, lambda e: self.web.Reload(), recarregar)
        self.Bind(wx.EVT_MENU, lambda e: self._pedir_endereco(), endereco)
        self.Bind(wx.EVT_MENU, lambda e: self._copiar_link(), copiar)
        self.Bind(wx.EVT_MENU, lambda e: self._alternar_leitura(), leitura)
        self.Bind(wx.EVT_MENU, self._abrir_externo, externo)
        self.Bind(wx.EVT_MENU, self._mudar_exibicao, celular)
        self.Bind(wx.EVT_MENU, self._esquecer_site, esquecer)
        self.Bind(wx.EVT_MENU, lambda e: self.Close(), fechar)
        return menu, voltar, avancar

    def _rotulo(self, texto, acao):
        """O rotulo do item com o atalho escolhido, se houver."""
        from aurora_social.nucleo import atalhos as nucleo_atalhos
        canon = self._atalhos.get(acao)
        if not canon:
            return texto
        nome = nucleo_atalhos.exibir(canon)
        if nucleo_atalhos.no_fim_do_texto(canon):
            return "%s (%s)" % (texto, nome)
        return "%s	%s" % (texto, nome)

    def _copiar_link(self):
        """O endereco da pagina que esta na tela, na area de transferencia."""
        url = self.web.GetCurrentURL() or self._url
        if not url or url == "about:blank":
            wx.MessageBox("Não há nenhuma página aberta.", NOME,
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(url))
                wx.TheClipboard.Flush()
            finally:
                wx.TheClipboard.Close()
            try:
                from aurora_social.acessibilidade.fala import Fala
                Fala().falar("Link copiado.", interromper=True)
            except Exception:
                log.exception("não consegui falar que o link foi copiado")
        else:
            wx.MessageBox("Não consegui copiar o link. O endereço é:\n%s"
                          % url, NOME, wx.OK | wx.ICON_WARNING, self)

    def _pedir_endereco(self):
        """Caixa para digitar o endereco e abrir nesta janela."""
        atual = self.web.GetCurrentURL() or ""
        if atual == "about:blank":
            atual = ""
        dlg = wx.TextEntryDialog(self, "Endereço da página (ou o que buscar):",
                                 "Ir para o endereço", atual)
        r = dlg.ShowModal()
        texto = dlg.GetValue()
        dlg.Destroy()
        if r != wx.ID_OK:
            self.web.SetFocus()
            return
        destino = normalizar_endereco(texto)
        if destino:
            self.web.LoadURL(destino)
        else:
            self.web.SetFocus()

    def _alternar_leitura(self):
        """Liga ou desliga o modo de leitura: mostra só o artigo da página
        (ou volta a página inteira). O script avisa o resultado."""
        from aurora_social.interface import modo_leitura
        self.web.RunScriptAsync(modo_leitura.script_da_leitura(MANIPULADOR))

    def _avisar_leitura(self, resultado):
        frases = {"ligada": "Modo de leitura. Só o artigo.",
                  "desligada": "Página inteira.",
                  "nada": "Não encontrei um artigo nesta página."}
        frase = frases.get(resultado)
        if not frase:
            return
        try:
            from aurora_social.acessibilidade.fala import Fala
            Fala().falar(frase, interromper=True)
        except Exception:
            log.exception("não consegui falar o modo de leitura")
        if resultado == "nada":
            return
        self._em_leitura = resultado == "ligada"
        self._montar_barra()
        self.web.SetFocus()

    def _atualizar_botoes(self):
        self._voltar.Enable(self.web.CanGoBack())
        self._avancar.Enable(self.web.CanGoForward())

    def _ao_mensagem_da_pagina(self, evt):
        acao = evt.GetString()
        if acao == "fechar":
            wx.CallAfter(self.Close)
        elif acao == "menu":
            wx.CallAfter(self._abrir_menu)
        elif acao == "copiar_link":
            wx.CallAfter(self._copiar_link)
        elif acao == "endereco":
            wx.CallAfter(self._pedir_endereco)
        elif acao == "leitura":
            wx.CallAfter(self._alternar_leitura)
        elif acao.startswith("leitura:"):
            wx.CallAfter(self._avisar_leitura, acao.split(":", 1)[1])
        elif acao.startswith("{"):
            try:
                dado = json.loads(acao)
            except ValueError:
                return
            if isinstance(dado, dict):
                wx.CallAfter(self._ao_dado_do_site, dado)

    # -- exibicao de celular ou de computador, lembrada por site
    def _versao_do_chrome(self):
        try:
            achou = re.search(r"Chrome/(\d+)", self.web.GetUserAgent() or "")
        except Exception:
            achou = None
        return achou.group(1) if achou else "131"

    def _aplicar_modo(self, modo):
        """Troca o agente de usuario e o tamanho da janela (a pagina olha os
        dois para decidir se e celular). Nao recarrega."""
        v = self._versao_do_chrome()
        if modo == sites.CELULAR:
            self.web.SetUserAgent(
                "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/%s.0.0.0 Mobile Safari/537.36" % v)
            if self._tamanho_antes is None:
                if self.IsMaximized():
                    self.Maximize(False)
                self._tamanho_antes = self.GetSize()
            self.SetSize((LARGURA_CELULAR, ALTURA_CELULAR))
        else:
            self.web.SetUserAgent(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/%s.0.0.0 Safari/537.36 Edg/%s.0.0.0"
                % (v, v))
            if self._tamanho_antes is not None:
                self.SetSize(self._tamanho_antes)
                self._tamanho_antes = None
        self._modo = modo

    def _mudar_exibicao(self, evt):
        novo = sites.COMPUTADOR if self._modo == sites.CELULAR \
            else sites.CELULAR
        self._aplicar_modo(novo)
        if self._lembra():
            self._sites.definir_exibicao(
                self.web.GetCurrentURL() or self._url, novo)
        self.web.Reload()

    def _lembra(self):
        """A caixa "lembrar o que foi feito em cada site" das configuracoes."""
        try:
            return bool(config.Config().get("navegador_lembrar_sites"))
        except Exception:
            return True

    # -- o que a pagina manda guardar (campos marcados e senha)
    def _ao_dado_do_site(self, dado):
        if not self._lembra():
            return
        url = self.web.GetCurrentURL() or self._url
        if dado.get("t") == "campos" and isinstance(dado.get("c"), dict):
            self._sites.guardar_campos(url, dado["c"])
        elif dado.get("t") == "senha":
            self._perguntar_senha(url, str(dado.get("u") or ""),
                                  str(dado.get("s") or ""))

    def _perguntar_senha(self, url, usuario, senha):
        if not senha or self._perguntando or self._sites.nunca_guarda(url) \
                or self._sites.mesma_senha(url, usuario, senha):
            return
        self._perguntando = True
        try:
            host = sites.host_do_site(url)
            quem = " de %s" % usuario if usuario else ""
            dlg = wx.MessageDialog(
                self, "Guardar a senha%s para %s? Ela fica cifrada neste "
                "computador e é preenchida na próxima vez." % (quem, host),
                NOME, wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
            dlg.SetYesNoCancelLabels("&Guardar", "&Agora não",
                                     "&Nunca neste site")
            r = dlg.ShowModal()
            dlg.Destroy()
        finally:
            self._perguntando = False
        if r == wx.ID_YES:
            self._sites.guardar_senha(url, usuario, senha)
        elif r == wx.ID_CANCEL:
            self._sites.nunca_guardar(url)

    def _abrir_frase(self):
        """True se os dados guardados podem ser lidos. Com a frase ligada e
        sem a chave deste computador, pede a frase (uma vez por execucao)."""
        if not self._sites.bloqueado():
            return True
        if self._frase_recusada or self._perguntando:
            return False
        self._perguntando = True
        try:
            while True:
                dlg = wx.PasswordEntryDialog(
                    self, "Digite a frase das senhas e dos campos guardados "
                    "do navegador para preenchê-los neste computador. "
                    "Cancelar abre os sites sem preencher.", NOME)
                r = dlg.ShowModal()
                frase = dlg.GetValue()
                dlg.Destroy()
                if r != wx.ID_OK:
                    self._frase_recusada = True
                    return False
                if self._sites.desbloquear(frase):
                    return True
                wx.MessageBox("A frase não confere.", NOME,
                              wx.OK | wx.ICON_WARNING, self)
        finally:
            self._perguntando = False

    def _devolver_dados_salvos(self):
        """Depois que a pagina carrega: o que a pessoa marcou e a senha."""
        if not self._lembra() or not self._abrir_frase():
            return
        url = self.web.GetCurrentURL() or self._url
        try:
            campos = self._sites.campos(url)
            if campos:
                self.web.RunScriptAsync("window.__tzRestaurar && "
                                   "window.__tzRestaurar(%s);"
                                   % json.dumps(campos))
            conta = self._sites.senha_guardada(url)
            if conta:
                self.web.RunScriptAsync(
                    "window.__tzPreencherSenha && "
                    "window.__tzPreencherSenha(%s, %s);"
                    % (json.dumps(conta[0]), json.dumps(conta[1])))
        except Exception:
            log.exception("não consegui devolver os dados salvos do site")

    def _esquecer_site(self, evt):
        url = self.web.GetCurrentURL() or self._url
        if wx.MessageBox(
                "Esquecer o que foi guardado de %s (campos, senha e exibição)?"
                % sites.host_do_site(url), NOME,
                wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
            return
        self._sites.esquecer_site(url)
        if self._modo == sites.CELULAR:
            self._aplicar_modo(sites.COMPUTADOR)
            self.web.Reload()

    def _abrir_menu(self):
        """O Alt dentro da pagina: o menu abre no canto da janela, no lugar
        em que o Alt o abriria."""
        menu, _, _ = self._montar_menu()
        self.PopupMenu(menu, (0, 0))
        menu.Destroy()

    def _ao_tecla(self, evt):
        if evt.GetKeyCode() == wx.WXK_ESCAPE and not evt.HasModifiers():
            self.Close()
            return
        evt.Skip()

    def _abrir_externo(self, evt):
        """A pagina que esta na tela, no navegador padrao do Windows."""
        url = self.web.GetCurrentURL() or self._url
        if url.lower().startswith(("http://", "https://")):
            wx.LaunchDefaultBrowser(url)

    def _ao_titulo(self, evt):
        titulo = evt.GetString()
        self.SetTitle("%s - %s" % (titulo, NOME) if titulo else NOME)

    def _ao_navegado(self, evt):
        if self._em_leitura:    # pagina nova: o modo de leitura acabou
            self._em_leitura = False
            self._montar_barra()
        self._atualizar_botoes()

    def _ao_navegar(self, evt):
        """Link do WhatsApp ou do Telegram (wa.me, tg:, whatsapp:...): usa a
        mesma abertura por dentro do Aurora Social, em vez de carregar a pagina."""
        from aurora_social.nucleo import links_externos as links
        url = evt.GetURL()
        esquema = url.lower().split(":", 1)[0]
        if esquema in ("tg", "whatsapp") or links.interpretar(url):
            evt.Veto()
            from aurora_social.interface import dialogos
            dialogos.abrir_link(url)

    def _ao_carregar(self, evt):
        self._atualizar_botoes()
        self._devolver_dados_salvos()
        self.web.SetFocus()

    def _ao_erro(self, evt):
        log.warning("navegador interno: erro ao carregar (%s)",
                   evt.GetString())

    def _ao_nova_janela(self, evt):
        # link que abriria aba/janela nova: continua na mesma janela
        self.web.LoadURL(evt.GetURL())
