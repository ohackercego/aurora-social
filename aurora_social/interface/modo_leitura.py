# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fábio Scheffer Moraes
"""Modo de leitura do navegador interno: esconde a página e mostra só o
artigo (título e texto), sem menus, anúncios, comentários nem barras.

O script roda dentro da página. Ele acha o trecho principal (o <article> ou
<main> com mais texto; senão, o bloco com mais parágrafos), copia só o que é
conteúdo (títulos, parágrafos, listas, citações, tabelas, imagens com
descrição, links) e o põe numa <div> própria, escondendo o resto com uma
regra de estilo. Rodar de novo desfaz: a página volta como estava, sem
recarregar. Avisa o Aurora Social pelo manipulador: leitura:ligada,
leitura:desligada ou leitura:nada (não achou um artigo)."""

MINIMO_DE_TEXTO = 300

SCRIPT_DA_LEITURA = r"""
(function () {
  var M = window.%(m)s;
  function avisar(t) { if (M) { M.postMessage(t); } }
  var antigo = document.getElementById('tz-leitura');
  if (antigo) {
    antigo.remove();
    var e = document.getElementById('tz-leitura-estilo');
    if (e) { e.remove(); }
    avisar('leitura:desligada');
    return;
  }
  var JUNTO = 'script,style,noscript,template,iframe,object,embed,svg,canvas,' +
    'form,button,select,input,textarea,nav,aside,footer,dialog,audio,video,' +
    '[hidden],[aria-hidden="true"],[role="navigation"],[role="complementary"],' +
    '[role="banner"],[role="search"],[role="dialog"],[role="alert"],' +
    '[class*="comment"],[id*="comment"],[class*="share"],[class*="social"],' +
    '[class*="newsletter"],[class*="advert"],[class*="related"],' +
    '[class*="sidebar"],[class*="cookie"],[class*="promo"]';
  function texto(el) { return (el.textContent || '').replace(/\s+/g, ' ').trim(); }
  function escolher() {
    var melhor = null, mt = 0, lista = document.querySelectorAll(
      'article,[role="article"],main,[role="main"],[itemprop="articleBody"]');
    for (var i = 0; i < lista.length; i++) {
      var t = texto(lista[i]).length;
      if (t > mt) { mt = t; melhor = lista[i]; }
    }
    if (melhor && mt >= %(minimo)d) { return melhor; }
    var pontos = new Map(), ps = document.querySelectorAll('p');
    for (var j = 0; j < ps.length; j++) {
      var n = texto(ps[j]).length;
      if (n < 25) { continue; }
      var pai = ps[j].parentElement, avo = pai && pai.parentElement;
      if (pai) { pontos.set(pai, (pontos.get(pai) || 0) + n); }
      if (avo) { pontos.set(avo, (pontos.get(avo) || 0) + n / 2); }
    }
    var top = null, tp = 0;
    pontos.forEach(function (v, k) { if (v > tp) { tp = v; top = k; } });
    return tp >= %(minimo)d ? top : null;
  }
  var fonte = escolher();
  if (!fonte) { avisar('leitura:nada'); return; }
  var copia = fonte.cloneNode(true);
  var tirar = copia.querySelectorAll(JUNTO);
  for (var k = 0; k < tirar.length; k++) { tirar[k].remove(); }
  var todos = copia.querySelectorAll('*');
  for (var a = 0; a < todos.length; a++) {
    var el = todos[a], ok = {href: 1, src: 1, alt: 1, colspan: 1, rowspan: 1};
    var nomes = el.getAttributeNames();
    for (var b = 0; b < nomes.length; b++) {
      if (!ok[nomes[b]]) { el.removeAttribute(nomes[b]); }
    }
    if (el.tagName === 'A' && /^\s*javascript:/i.test(el.getAttribute('href') || '')) {
      el.removeAttribute('href');
    }
    if (el.tagName === 'IMG' && !el.getAttribute('alt')) { el.remove(); }
  }
  // blocos sem texto (restos de anúncio, divisórias) saem
  var vazios = copia.querySelectorAll('div,section,span,p,li,ul,ol,figure');
  for (var v = vazios.length - 1; v >= 0; v--) {
    if (!texto(vazios[v]) && !vazios[v].querySelector('img')) { vazios[v].remove(); }
  }
  var h1 = copia.querySelector('h1') || fonte.querySelector('h1') ||
           document.querySelector('h1');
  var titulo = (h1 && texto(h1)) || document.title || '';
  var jaTemTitulo = copia.querySelector('h1');
  var raiz = document.createElement('div');
  raiz.id = 'tz-leitura';
  raiz.setAttribute('role', 'article');
  raiz.setAttribute('aria-label', 'Modo de leitura: ' + titulo);
  raiz.tabIndex = -1;
  if (!jaTemTitulo && titulo) {
    var t1 = document.createElement('h1');
    t1.textContent = titulo;
    raiz.appendChild(t1);
  }
  raiz.appendChild(copia);
  var estilo = document.createElement('style');
  estilo.id = 'tz-leitura-estilo';
  estilo.textContent =
    'body > *:not(#tz-leitura){display:none !important}' +
    'html,body{background:#fff !important;margin:0 !important}' +
    '#tz-leitura{display:block !important;box-sizing:border-box;' +
    'max-width:42em;margin:0 auto;padding:1.5em;color:#111;background:#fff;' +
    'font:1.25em/1.6 Georgia,serif}' +
    '#tz-leitura img{max-width:100%%;height:auto}' +
    '#tz-leitura a{color:#0645ad}' +
    '#tz-leitura pre{white-space:pre-wrap}' +
    '#tz-leitura table{border-collapse:collapse}' +
    '#tz-leitura td,#tz-leitura th{border:1px solid #888;padding:.3em}';
  document.head.appendChild(estilo);
  document.body.appendChild(raiz);
  window.scrollTo(0, 0);
  raiz.focus();
  avisar('leitura:ligada');
})();
"""


def script_da_leitura(manipulador):
    return SCRIPT_DA_LEITURA % {"m": manipulador, "minimo": MINIMO_DE_TEXTO}
