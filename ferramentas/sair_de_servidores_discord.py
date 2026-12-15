# -*- coding: utf-8 -*-
"""Sair de vários servidores do Discord de uma vez.

Abre uma janela com a lista dos seus servidores em caixinhas; marque os que
quer deixar e clique em "Sair dos marcados". A saída vai em lotes de 5, com
uma pausa entre eles para o Discord não bloquear por excesso de pedidos.
Servidores em que a conta é DONA não aparecem para marcar (o Discord não
deixa sair do próprio servidor).

Uso:
    venv\\Scripts\\python.exe ferramentas\\sair_de_servidores_discord.py

O token é lido da conta do Discord salva na configuração do Aurora Social
(%APPDATA%\\Aurora Social\\config.json). Nada é enviado para fora.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request

import wx

API = "https://discord.com/api/v9"
LOTE = 5
PAUSA_ENTRE_LOTES = 2.0


def _token_do_aurora():
    """O token da conta do Discord salva no Aurora Social."""
    caminho = os.path.join(os.environ.get("APPDATA", ""), "Aurora Social",
                           "config.json")
    with open(caminho, encoding="utf-8") as f:
        cfg = json.load(f)
    for conta in cfg.get("contas", []):
        if conta.get("servico") == "discord" and conta.get("token"):
            return conta["token"]
    return ""


def _api(token, metodo, rota, corpo=None):
    dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
    req = urllib.request.Request(API + rota, data=dados, method=metodo,
                                 headers={"Authorization": token,
                                          "User-Agent": "Mozilla/5.0",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            texto = r.read()
            return r.status, (json.loads(texto) if texto else None)
    except urllib.error.HTTPError as e:
        try:
            corpo_erro = json.loads(e.read() or b"{}")
        except Exception:
            corpo_erro = {}
        return e.code, corpo_erro


class Janela(wx.Frame):
    def __init__(self, token, servidores):
        super().__init__(None, title="Sair de servidores do Discord",
                         size=(560, 620))
        self.token = token
        self.servidores = servidores
        self.saindo = False
        painel = wx.Panel(self)
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(painel, label="Marque os servidores que quer "
                             "deixar e clique em Sair dos marcados."), 0,
                wx.ALL, 10)
        botoes = wx.BoxSizer(wx.HORIZONTAL)
        b_todos = wx.Button(painel, label="Marcar todos")
        b_nenhum = wx.Button(painel, label="Desmarcar todos")
        b_sair = wx.Button(painel, label="Sair dos marcados")
        b_fechar = wx.Button(painel, label="Fechar")
        for b in (b_todos, b_nenhum, b_sair, b_fechar):
            botoes.Add(b, 0, wx.RIGHT, 6)
        lay.Add(botoes, 0, wx.LEFT | wx.BOTTOM, 10)
        self.caixas = []
        for g in servidores:
            cb = wx.CheckBox(painel, label="%s (dono: %s)"
                             % (g["nome"], g["dono"]))
            if g.get("dono"):
                cb.Enable(False)
            self.caixas.append((cb, g))
            lay.Add(cb, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.status = wx.StaticText(painel, label="")
        lay.Add(self.status, 0, wx.ALL, 10)
        painel.SetSizer(lay)

        b_todos.Bind(wx.EVT_BUTTON, lambda e: self._marcar(True))
        b_nenhum.Bind(wx.EVT_BUTTON, lambda e: self._marcar(False))
        b_sair.Bind(wx.EVT_BUTTON, lambda e: self._sair())
        b_fechar.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        self.SetMinSize((560, 620))

    def _marcar(self, valor):
        for cb, g in self.caixas:
            if not g.get("dono") and cb.IsEnabled():
                cb.SetValue(valor)

    def _sair(self):
        if self.saindo:
            return
        marcados = [g for cb, g in self.caixas if cb.GetValue()]
        if not marcados:
            self.status.SetLabel("Marque pelo menos um servidor.")
            return
        if wx.MessageBox("Sair de %d servidor(es)?\n\n%s" % (
                len(marcados),
                "\n".join("• " + g["nome"] for g in marcados[:10]) +
                ("\n…" if len(marcados) > 10 else "")),
                "Confirmar", wx.YES_NO | wx.ICON_WARNING, self) != wx.YES:
            return
        self.saindo = True

        def trabalho():
            saiu = 0
            falhou = []
            for i, g in enumerate(marcados):
                codigo, corpo = _api(self.token, "DELETE",
                                     "/users/@me/guilds/%s" % g["id"])
                if codigo in (200, 204):
                    saiu += 1
                else:
                    falhou.append("%s (%s)" % (g["nome"], codigo))
                wx.CallAfter(self.status.SetLabel,
                             "Saindo... %d de %d" % (i + 1, len(marcados)))
                if (i + 1) % LOTE == 0 and i + 1 < len(marcados):
                    time.sleep(PAUSA_ENTRE_LOTES)
            texto = "Saiu de %d servidor(es)." % saiu
            if falhou:
                texto += " Falhou em: " + ", ".join(falhou[:5])
            wx.CallAfter(self.status.SetLabel, texto)
            wx.CallAfter(self._marcar_desativar, marcados)
            wx.CallAfter(setattr, self, "saindo", False)

        threading.Thread(target=trabalho, daemon=True,
                         name="sair-servidores").start()

    def _marcar_desativar(self, marcados):
        ids = {g["id"] for g in marcados}
        for cb, g in self.caixas:
            if g["id"] in ids:
                cb.SetValue(False)
                cb.Enable(False)


def main():
    token = _token_do_aurora()
    if not token:
        app = wx.App()
        wx.MessageBox("Não achei nenhuma conta do Discord salva no Aurora "
                      "Social (%APPDATA%\\Aurora Social\\config.json). "
                      "Adicione a conta no Aurora Social antes.", "Discord",
                      wx.OK | wx.ICON_WARNING)
        return
    codigo, eu = _api(token, "GET", "/users/@me")
    if codigo != 200 or not isinstance(eu, dict):
        app = wx.App()
        wx.MessageBox("O Discord não aceitou o token salvo (código %s)."
                      % codigo, "Discord", wx.OK | wx.ICON_WARNING)
        return
    codigo, guilds = _api(token, "GET", "/users/@me/guilds")
    if codigo != 200 or not isinstance(guilds, list):
        app = wx.App()
        wx.MessageBox("Não consegui ler os servidores (código %s)." % codigo,
                      "Discord", wx.OK | wx.ICON_WARNING)
        return
    servidores = [
        {"id": g["id"], "nome": g.get("name") or g["id"],
         "dono": bool(g.get("owner"))}
        for g in guilds if g.get("id")
    ]
    servidores.sort(key=lambda x: x["nome"].lower())
    app = wx.App()
    janela = Janela(token, servidores)
    janela.Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
