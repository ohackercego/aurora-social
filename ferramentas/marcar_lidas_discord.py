# -*- coding: utf-8 -*-
"""Marcar todas as mensagens como lidas em vários servidores do Discord.

Abre uma janela com a lista dos seus servidores em caixinhas (todos marcados
por padrão); clique em "Marcar como lidas" e a ferramenta percorre os canais
de texto de cada servidor marcado, pega a última mensagem de cada um e manda
o Discord marcar tudo como lido (a rota em lote /read-states/ack-bulk).

Uso:
    venv\\Scripts\\python.exe ferramentas\\marcar_lidas_discord.py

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
PAUSA_ENTRE_CANAIS = 0.25
TIPOS_DE_TEXTO = (0, 5)          # texto e anúncios


def _token_do_aurora():
    caminho = os.path.join(os.environ.get("APPDATA", ""), "Aurora Social",
                           "config.json")
    with open(caminho, encoding="utf-8") as f:
        cfg = json.load(f)
    for conta in cfg.get("contas", []):
        if conta.get("servico") == "discord" and conta.get("token"):
            return conta["token"]
    return ""


def _api(token, metodo, rota, corpo=None):
    """Chamada REST com uma nova tentativa quando o Discord pede espera."""
    for tentativa in range(3):
        dados = (json.dumps(corpo).encode("utf-8")
                 if corpo is not None else None)
        req = urllib.request.Request(
            API + rota, data=dados, method=metodo,
            headers={"Authorization": token, "User-Agent": "Mozilla/5.0",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                texto = r.read()
                return r.status, (json.loads(texto) if texto else None)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    espera = float(json.loads(e.read() or b"{}").get(
                        "retry_after", 2))
                except Exception:
                    espera = 2.0
                time.sleep(min(max(espera, 0.5), 30))
                continue
            try:
                corpo_erro = json.loads(e.read() or b"{}")
            except Exception:
                corpo_erro = {}
            return e.code, corpo_erro
    return 429, None


class Janela(wx.Frame):
    def __init__(self, token, servidores):
        super().__init__(None, title="Marcar conversas como lidas — Discord",
                         size=(560, 640))
        self.token = token
        self.servidores = servidores
        self.rodando = False
        painel = wx.Panel(self)
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(painel, label="Marque os servidores em que quer "
                             "marcar tudo como lido e clique em Marcar como "
                             "lidas."), 0, wx.ALL, 10)
        botoes = wx.BoxSizer(wx.HORIZONTAL)
        b_todos = wx.Button(painel, label="Marcar todos")
        b_nenhum = wx.Button(painel, label="Desmarcar todos")
        b_marcar = wx.Button(painel, label="Marcar como lidas")
        b_fechar = wx.Button(painel, label="Fechar")
        for b in (b_todos, b_nenhum, b_marcar, b_fechar):
            botoes.Add(b, 0, wx.RIGHT, 6)
        lay.Add(botoes, 0, wx.LEFT | wx.BOTTOM, 10)
        self.caixas = []
        for g in servidores:
            cb = wx.CheckBox(painel, label=g["nome"])
            cb.SetValue(True)
            self.caixas.append((cb, g))
            lay.Add(cb, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.status = wx.StaticText(painel, label="")
        lay.Add(self.status, 0, wx.ALL, 10)
        painel.SetSizer(lay)

        b_todos.Bind(wx.EVT_BUTTON, lambda e: self._marcar(True))
        b_nenhum.Bind(wx.EVT_BUTTON, lambda e: self._marcar(False))
        b_marcar.Bind(wx.EVT_BUTTON, lambda e: self._marcar_lidas())
        b_fechar.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        self.SetMinSize((560, 640))

    def _marcar(self, valor):
        for cb, g in self.caixas:
            cb.SetValue(valor)

    def _marcar_lidas(self):
        if self.rodando:
            return
        marcados = [g for cb, g in self.caixas if cb.GetValue()]
        if not marcados:
            self.status.SetLabel("Marque pelo menos um servidor.")
            return
        self.rodando = True

        def trabalho():
            canais_lidos = 0
            servidores_ok = 0
            for i, g in enumerate(marcados):
                wx.CallAfter(self.status.SetLabel,
                             "Lendo %s (%d de %d)..." % (
                                 g["nome"], i + 1, len(marcados)))
                codigo, canais = _api(self.token, "GET",
                                      "/guilds/%s/channels" % g["id"])
                if codigo != 200 or not isinstance(canais, list):
                    continue
                lote = []
                for c in canais:
                    if c.get("type") not in TIPOS_DE_TEXTO:
                        continue
                    codigo_m, mensagens = _api(
                        self.token, "GET",
                        "/channels/%s/messages?limit=1" % c["id"])
                    time.sleep(PAUSA_ENTRE_CANAIS)
                    if codigo_m != 200 or not mensagens:
                        continue
                    lote.append({"channel_id": c["id"],
                                 "message_id": mensagens[0]["id"],
                                 "read_state_type": 0})
                if not lote:
                    continue
                codigo_a, _ = _api(self.token, "POST",
                                   "/read-states/ack-bulk",
                                   {"read_states": lote})
                if codigo_a in (200, 204):
                    canais_lidos += len(lote)
                    servidores_ok += 1
            texto = ("Pronto: %d canais em %d servidores marcados como "
                     "lidos." % (canais_lidos, servidores_ok))
            wx.CallAfter(self.status.SetLabel, texto)
            wx.CallAfter(setattr, self, "rodando", False)

        threading.Thread(target=trabalho, daemon=True,
                         name="marcar-lidas").start()


def main():
    token = _token_do_aurora()
    app = wx.App()
    if not token:
        wx.MessageBox("Não achei nenhuma conta do Discord salva no Aurora "
                      "Social (%APPDATA%\\Aurora Social\\config.json). "
                      "Adicione a conta no Aurora Social antes.", "Discord",
                      wx.OK | wx.ICON_WARNING)
        return
    codigo, guilds = _api(token, "GET", "/users/@me/guilds")
    if codigo != 200 or not isinstance(guilds, list):
        wx.MessageBox("Não consegui ler os servidores (código %s)." % codigo,
                      "Discord", wx.OK | wx.ICON_WARNING)
        return
    servidores = sorted(
        ({"id": g["id"], "nome": g.get("name") or g["id"]} for g in guilds
         if g.get("id")), key=lambda x: x["nome"].lower())
    janela = Janela(token, servidores)
    janela.Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
