# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela da chamada de voz, com controles nativos lidos pelo NVDA.

Uma janela so, que muda de estado: tocando (Atender e Recusar), chamando e
conectando (Desligar), em chamada (Silenciar, Tempo e Desligar) e
encerrada (Fechar). O que mostrar e falar vem de `nucleo.chamadas`; esta
janela so desenha. O foco sempre vai para o botao que a pessoa mais
provavelmente quer: Atender ao tocar, Desligar nos outros estados.

Esc recusa ou cancela enquanto ainda nao ha conversa; depois de conectada,
Esc nao desliga (e facil apertar sem querer): so lembra do botao.
"""
import wx

from aurora_social.midia.dispositivos import parecem_o_mesmo
from aurora_social.nucleo import chamadas as ch


LARGURA_VIDEO, ALTURA_VIDEO = 640, 360


class VistaVideo(wx.Panel):
    """Mostra o ultimo quadro do video do outro lado."""

    def __init__(self, pai, nome):
        super().__init__(pai, size=(LARGURA_VIDEO, ALTURA_VIDEO), name=nome)
        self.SetMinSize((LARGURA_VIDEO, ALTURA_VIDEO))
        self._imagem = None
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self._pintar)

    def mostrar(self, largura, altura, rgb):
        self._imagem = wx.Bitmap.FromBuffer(largura, altura, rgb)
        self.Refresh(False)

    def _pintar(self, _evt):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.BLACK_BRUSH)
        dc.Clear()
        if self._imagem is not None:
            larg, alt = self.GetClientSize()
            dc.DrawBitmap(self._imagem,
                          max(0, (larg - self._imagem.GetWidth()) // 2),
                          max(0, (alt - self._imagem.GetHeight()) // 2))


class DialogoChamada(wx.Dialog):
    def __init__(self, pai, chamada, acoes, falar, microfones=(), saidas=(),
                 microfone="", saida="", ao_fechar=None, cameras=(),
                 camera="", ao_ocultar=None, telas=(), tela="",
                 saidas_pc=(), saida_pc="", tela_com_som=True, cfg=None):
        """acoes: dict com atender(), recusar(), desligar(), silenciar(bool),
        tempo(), trocar(microfone, saida), camera() e trocar_camera(nome);
        tela(), trocar_tela(nome), tela_com_som(bool), som_pc() e
        trocar_som_pc(nome) quando ha telas e saidas de som para mostrar.
        `falar(texto)` fala sem interromper o que ja esta sendo dito."""
        super().__init__(pai, title="Chamada", style=wx.DEFAULT_DIALOG_STYLE)
        self.chamada = chamada
        self.acoes = acoes
        self.falar = falar
        self._ao_fechar_cb = ao_fechar
        self._ao_ocultar = ao_ocultar
        self.cfg = cfg
        self.situacao = wx.StaticText(self, label="", name="Situação")
        self.b_atender = wx.Button(self, wx.ID_ANY, "&Atender")
        self.b_atender_gravar = wx.Button(self, wx.ID_ANY,
                                          "Atender e &gravar")
        self.b_gravar = wx.Button(self, wx.ID_ANY, "&Gravar a chamada")
        self.b_silenciar = wx.Button(self, wx.ID_ANY, "&Silenciar o microfone")
        self.b_vol_menos = wx.Button(self, wx.ID_ANY, "Volume &menos")
        self.b_vol_mais = wx.Button(self, wx.ID_ANY, "Volume &mais")
        self.b_tempo = wx.Button(self, wx.ID_ANY, "&Tempo de chamada")
        self.b_recusar = wx.Button(self, wx.ID_ANY, "&Recusar")
        self.b_desligar = wx.Button(self, wx.ID_ANY, "&Desligar")
        self.b_fechar = wx.Button(self, wx.ID_ANY, "&Fechar")
        self.b_permanecer = wx.Button(self, wx.ID_ANY,
                                      "&Permanecer na chamada")
        self.b_camera = wx.Button(self, wx.ID_ANY, "Ligar a &câmera")
        self.b_tela = wx.Button(self, wx.ID_ANY, "Compartilhar a &tela")
        self.b_som_pc = wx.Button(self, wx.ID_ANY,
                                  "Compartilhar o so&m do computador")
        # esconde a janela sem encerrar a chamada (Ctrl+Shift+O traz de volta)
        self.b_ocultar = wx.Button(self, wx.ID_ANY, "&Ocultar a janela")
        self.b_adicionar = wx.Button(self, wx.ID_ANY,
                                     "Adicionar &participantes")
        self.auto_fechar = wx.CheckBox(
            self, wx.ID_ANY,
            "Fechar automaticamente quando a chamada terminar")
        self.auto_fechar.SetValue(
            bool(self.cfg and self.cfg.get("fechar_chamada_ao_encerrar")))
        self.rot_lista = wx.StaticText(self, label="Pessoas na chamada:")
        self.lista = wx.ListBox(self, name="Pessoas na chamada")
        self.lista.Bind(wx.EVT_CONTEXT_MENU, self._menu_lista_membro)
        self.lista.Bind(wx.EVT_KEY_DOWN, self._tecla_lista_chamada)
        self.botoes = {
            ch.ATENDER: self.b_atender,
            ch.ATENDER_GRAVAR: self.b_atender_gravar,
            ch.SILENCIAR: self.b_silenciar, ch.GRAVAR: self.b_gravar,
            ch.ADICIONAR: self.b_adicionar,
            ch.CAMERA: self.b_camera, ch.TELA: self.b_tela,
            ch.SOM_PC: self.b_som_pc,
            ch.TEMPO: self.b_tempo, ch.RECUSAR: self.b_recusar,
            ch.DESLIGAR: self.b_desligar, ch.FECHAR: self.b_fechar,
            ch.PERMANECER: self.b_permanecer}
        self.vista = None               # VistaVideo, criada com o 1o quadro
        self.cameras = list(cameras)
        self.rot_camera = wx.StaticText(self, label="Câ&mera:")
        self.escolha_camera = wx.Choice(self, choices=self.cameras,
                                        name="Câmera")
        if self.cameras:
            self.escolha_camera.SetSelection(next(
                (n for n, d in enumerate(self.cameras) if d == camera), 0))

        self.telas = list(telas)
        self.rot_tela = wx.StaticText(self, label="Tela a compartilhar:")
        self.escolha_tela = wx.Choice(self, choices=self.telas,
                                      name="Tela a compartilhar")
        if self.telas:
            self.escolha_tela.SetSelection(next(
                (n for n, d in enumerate(self.telas) if d == tela), 0))
        self.cx_tela_som = wx.CheckBox(
            self, label="Ao compartilhar a tela, compartilhar também o som "
                        "do computador")
        self.cx_tela_som.SetValue(bool(tela_com_som))
        self.saidas_pc = list(saidas_pc)
        self.rot_saida_pc = wx.StaticText(
            self, label="Saída de som do computador a compartilhar:")
        self.escolha_saida_pc = wx.Choice(
            self, choices=self.saidas_pc,
            name="Saída de som do computador a compartilhar")
        if self.saidas_pc:
            self.escolha_saida_pc.SetSelection(next(
                (n for n, d in enumerate(self.saidas_pc)
                 if parecem_o_mesmo(saida_pc, d)), 0))

        self.microfones, self.saidas = list(microfones), list(saidas)
        self.rot_mic = wx.StaticText(self, label="Mi&crofone:")
        self.escolha_mic = wx.Choice(self, choices=self.microfones,
                                     name="Microfone")
        self.rot_saida = wx.StaticText(self, label="Saída de &som:")
        self.escolha_saida = wx.Choice(self, choices=self.saidas,
                                       name="Saída de som")
        for escolha, lista, nome in ((self.escolha_mic, self.microfones,
                                      microfone),
                                     (self.escolha_saida, self.saidas,
                                      saida)):
            if lista:
                escolha.SetSelection(next(
                    (n for n, d in enumerate(lista)
                     if parecem_o_mesmo(nome, d)), 0))

        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(self.situacao, 0, wx.ALL, 12)
        self.lay = lay
        lay.Add(self.rot_lista, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        lay.Add(self.lista, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND,
                12)
        linha = wx.BoxSizer(wx.HORIZONTAL)
        for b in list(self.botoes.values()) + [self.b_ocultar]:
            linha.Add(b, 0, wx.RIGHT, 6)
        lay.Add(linha, 0, wx.ALL, 12)
        linha_vol = wx.BoxSizer(wx.HORIZONTAL)
        linha_vol.Add(self.b_vol_menos, 0, wx.RIGHT, 6)
        linha_vol.Add(self.b_vol_mais, 0, wx.RIGHT, 6)
        lay.Add(linha_vol, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        lay.Add(self.auto_fechar, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        for rotulo, escolha in ((self.rot_mic, self.escolha_mic),
                                (self.rot_saida, self.escolha_saida)):
            lay.Add(rotulo, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
            lay.Add(escolha, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        lay.Add(self.rot_camera, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        lay.Add(self.escolha_camera, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        lay.Add(self.rot_tela, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        lay.Add(self.escolha_tela, 0, wx.LEFT | wx.RIGHT, 12)
        lay.Add(self.cx_tela_som, 0, wx.ALL, 12)
        lay.Add(self.rot_saida_pc, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        lay.Add(self.escolha_saida_pc, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        self.SetSizer(lay)

        self.b_camera.Bind(wx.EVT_BUTTON, lambda e: acoes["camera"]())
        self.b_tela.Bind(wx.EVT_BUTTON,
                         lambda e: acoes["tela"]() if "tela" in acoes
                         else None)
        self.b_som_pc.Bind(wx.EVT_BUTTON,
                           lambda e: acoes["som_pc"]() if "som_pc" in acoes
                           else None)
        self.escolha_tela.Bind(wx.EVT_CHOICE, self._tela_escolhida)
        self.cx_tela_som.Bind(wx.EVT_CHECKBOX, self._tela_som_marcada)
        self.escolha_saida_pc.Bind(wx.EVT_CHOICE, self._saida_pc_escolhida)
        self.escolha_camera.Bind(wx.EVT_CHOICE, self._camera_escolhida)
        self.b_atender.Bind(wx.EVT_BUTTON, lambda e: acoes["atender"]())
        self.b_atender_gravar.Bind(
            wx.EVT_BUTTON,
            lambda e: acoes["atender_gravar"]() if "atender_gravar" in acoes
            else None)
        self.b_gravar.Bind(
            wx.EVT_BUTTON,
            lambda e: acoes["gravar"]() if "gravar" in acoes else None)
        self.b_recusar.Bind(wx.EVT_BUTTON, lambda e: acoes["recusar"]())
        self.b_desligar.Bind(wx.EVT_BUTTON, lambda e: acoes["desligar"]())
        self.b_silenciar.Bind(wx.EVT_BUTTON, self._silenciar)
        self.b_vol_mais.Bind(wx.EVT_BUTTON,
                               lambda e: self._volume(10))
        self.b_vol_menos.Bind(wx.EVT_BUTTON,
                                lambda e: self._volume(-10))
        self.b_adicionar.Bind(
            wx.EVT_BUTTON,
            lambda e: acoes["adicionar"]() if "adicionar" in acoes else None)
        self.b_tempo.Bind(wx.EVT_BUTTON, lambda e: acoes["tempo"]())
        self.b_permanecer.Bind(
            wx.EVT_BUTTON,
            lambda e: acoes["permanecer"]() if "permanecer" in acoes
            else None)
        self.b_fechar.Bind(wx.EVT_BUTTON, lambda e: self.fechar())
        self.b_ocultar.Bind(wx.EVT_BUTTON, lambda e: self.ocultar())
        self.auto_fechar.Bind(wx.EVT_CHECKBOX, self._auto_fechar_mudou)
        self.escolha_mic.Bind(wx.EVT_CHOICE, self._dispositivo)
        self.escolha_saida.Bind(wx.EVT_CHOICE, self._dispositivo)
        # atalhos PRÓPRIOS da janela (Alt+S/T/E/G): no Windows a tabela de
        # aceleradores da janela principal intercepta as teclas num diálogo
        # filho antes do CHAR_HOOK — a tabela mais próxima (esta) vence
        if hasattr(wx, "AcceleratorTable") and hasattr(wx, "AcceleratorEntry"):
            try:
                IDS = {"S": 7801, "T": 7802, "E": 7803, "G": 7804}
                entradas = [wx.AcceleratorEntry(wx.ACCEL_ALT, ord(k), i)
                            for k, i in IDS.items()]
                self.SetAcceleratorTable(wx.AcceleratorTable(entradas))
                for k, i in IDS.items():
                    self.Bind(wx.EVT_MENU,
                              lambda e, tecla=k: self._atalho_alt(tecla),
                              id=i)
            except Exception:
                pass
        self.Bind(wx.EVT_CHAR_HOOK, self._tecla)
        self.Bind(wx.EVT_CHILD_FOCUS, lambda e: (self._interagiu(),
                                                 e.Skip()))
        self.Bind(wx.EVT_LEFT_DOWN, lambda e: (self._interagiu(), e.Skip()))
        self.Bind(wx.EVT_CLOSE, self._ao_fechar)
        self._estado_mostrado = None
        self.mostrar()

    # ------------------------------------------------------- desenho
    def _controles_com_foco(self):
        """Tudo o que pode ter o foco dentro desta janela."""
        return (list(self.botoes.values())
                + [self.b_ocultar, self.auto_fechar, self.lista, self.escolha_mic,
                   self.escolha_saida,
                   self.escolha_camera, self.escolha_tela, self.cx_tela_som,
                   self.escolha_saida_pc])

    def mostrar(self):
        """Redesenha para o estado atual de `self.chamada`. O foco so vai
        para o botao principal quando o ESTADO da chamada muda (tocando,
        conversando, encerrada); ao redesenhar por outro motivo (silenciar,
        ligar a camera, compartilhar a tela...), o foco fica onde a pessoa
        estava, para o leitor de tela nao voltar ao inicio da janela."""
        c = self.chamada
        foco_antes = self.FindFocus()
        a = ch.apresentar(c)
        self.SetTitle(a.titulo)
        self.situacao.SetLabel(a.situacao)
        visiveis = set(a.botoes)
        for nome, b in self.botoes.items():
            b.Show(nome in visiveis)
        self.b_ocultar.Show(bool(c.ativa))
        self.b_silenciar.SetLabel(ch.rotulo_silenciar(c.mudo))
        self.b_camera.SetLabel(ch.rotulo_camera(c))
        self.b_tela.SetLabel(ch.rotulo_tela(c))
        self.b_som_pc.SetLabel(ch.rotulo_som_pc(c))
        self.b_gravar.SetLabel(ch.rotulo_gravar(c))
        com_lista = bool(c.grupo and c.participantes)
        self.rot_lista.Show(com_lista)
        self.lista.Show(com_lista)
        if com_lista:
            textos = [ch.rotulo_participante(n, e)
                      for _jid, n, e in c.participantes]
            if textos != self.lista.GetStrings():
                escolhido = self.lista.GetSelection()
                self.lista.Set(textos)
                self.lista.SetSelection(
                    escolhido if 0 <= escolhido < len(textos) else 0)
        em_chamada = c.estado in (ch.CONECTANDO, ch.EM_CHAMADA)
        com_tela = c.suporta_tela and c.suporta_video and bool(self.telas) \
            and em_chamada
        self.rot_tela.Show(com_tela)
        self.escolha_tela.Show(com_tela)
        self.cx_tela_som.Show(com_tela and c.suporta_som_pc)
        com_som = c.suporta_som_pc and bool(self.saidas_pc) and em_chamada
        self.rot_saida_pc.Show(com_som)
        self.escolha_saida_pc.Show(com_som)
        mostrar_camera = c.suporta_video and bool(self.cameras) and \
            c.estado in (ch.CONECTANDO, ch.EM_CHAMADA)
        self.rot_camera.Show(mostrar_camera)
        self.escolha_camera.Show(mostrar_camera)
        mostrar_disp = c.estado in (ch.CONECTANDO, ch.EM_CHAMADA) and \
            bool(self.microfones or self.saidas)
        for w in (self.rot_mic, self.escolha_mic, self.rot_saida,
                  self.escolha_saida):
            w.Show(mostrar_disp)
        self.Layout()
        self.Fit()
        # o aviso de silencio tambem leva o foco ao botao Permanecer
        mudou_o_estado = (c.estado, c.silencio) != self._estado_mostrado
        self._estado_mostrado = (c.estado, c.silencio)
        nosso = any(foco_antes is x for x in self._controles_com_foco())
        if not mudou_o_estado and nosso and foco_antes.IsShown()                 and foco_antes.IsEnabled():
            foco_antes.SetFocus()
            return a
        foco = self.botoes.get(a.foco)
        if foco is not None:
            foco.SetFocus()
            foco.SetDefault()
        return a

    # ------------------------------------------------------- acoes
    def _silenciar(self, _e=None):
        self.acoes["silenciar"](not self.chamada.mudo)

    def camera_escolhida(self):
        return self.escolha_camera.GetStringSelection() \
            if self.cameras else ""

    def _camera_escolhida(self, _e=None):
        self.acoes["trocar_camera"](self.camera_escolhida())

    def tela_escolhida(self):
        return self.escolha_tela.GetStringSelection() if self.telas else ""

    def _tela_escolhida(self, _e=None):
        if "trocar_tela" in self.acoes:
            self.acoes["trocar_tela"](self.tela_escolhida())

    def _tela_som_marcada(self, _e=None):
        if "tela_com_som" in self.acoes:
            self.acoes["tela_com_som"](self.cx_tela_som.GetValue())

    def saida_pc_escolhida(self):
        return self.escolha_saida_pc.GetStringSelection() \
            if self.saidas_pc else ""

    def _saida_pc_escolhida(self, _e=None):
        if "trocar_som_pc" in self.acoes:
            self.acoes["trocar_som_pc"](self.saida_pc_escolhida())

    def mostrar_quadro(self, largura, altura, rgb):
        """Um quadro do video do outro lado."""
        if self.vista is None:
            self.vista = VistaVideo(self, "Vídeo de %s" % (
                self.chamada.nome or "contato"))
            self.lay.Insert(1, self.vista, 0, wx.ALL | wx.ALIGN_CENTER, 12)
            self.Layout()
            self.Fit()
        self.vista.mostrar(largura, altura, rgb)

    def dispositivos_escolhidos(self):
        mic = self.escolha_mic.GetStringSelection() if self.microfones else ""
        saida = self.escolha_saida.GetStringSelection() \
            if self.saidas else ""
        return mic, saida

    def _dispositivo(self, _e=None):
        self.acoes["trocar"](*self.dispositivos_escolhidos())

    def _auto_fechar_mudou(self, _e=None):
        if self.cfg is not None:
            self.cfg.set("fechar_chamada_ao_encerrar",
                         bool(self.auto_fechar.GetValue()))
        if self.auto_fechar.GetValue() and not self.chamada.ativa:
            wx.CallAfter(self.fechar)

    def _interagiu(self):
        """Alguem mexeu na janela (tecla, Tab, clique): a janela principal
        reinicia a contagem dos 90 s do toque sem interacao."""
        cb = getattr(self, "ao_interagir", None)
        if cb is not None:
            cb()

    def _membro_na_lista(self):
        """O participante selecionado na lista de quem está na chamada:
        (jid, nome, estado) ou None."""
        try:
            k = self.lista.GetSelection()
        except Exception:
            k = -1
        participantes = list(getattr(self.chamada, "participantes", []) or [])
        if 0 <= k < len(participantes):
            return participantes[k]
        return None

    def _menu_lista_membro(self, evt=None):
        m = self._membro_na_lista()
        if m is None or "menu_membro" not in self.acoes:
            return
        jid, nome = m[0], m[1]
        self.acoes["menu_membro"](jid, nome)

    def _tecla_lista_chamada(self, evt):
        code = evt.GetKeyCode()
        if code in (wx.WXK_LEFT, wx.WXK_RIGHT) and \
                "volume_membro" in self.acoes:
            m = self._membro_na_lista()
            if m is not None:
                jid, nome = m[0], m[1]
                delta = -10 if code == wx.WXK_LEFT else 10
                self.acoes["volume_membro"](jid, nome, delta)
                return
        evt.Skip()

    def _atalho_alt(self, tecla):
        """Os Alt+letra da janela de chamada (tabela própria)."""
        self._interagiu()
        if tecla == "S":
            self._silenciar()
        elif tecla == "T":
            acoes = self.acoes
            if "tempo" in acoes:
                acoes["tempo"]()
        elif tecla == "E" and "ensurdecer" in self.acoes:
            self.acoes["ensurdecer"]()
        elif tecla == "G" and "gravar" in self.acoes:
            self.acoes["gravar"]()

    def _volume(self, delta):
        acoes = self.acoes
        chave = "volume_mais" if delta > 0 else "volume_menos"
        if chave in acoes:
            acoes[chave]()

    def _tecla(self, evt):
        self._interagiu()
        code = evt.GetKeyCode()
        if evt.ControlDown() and not evt.AltDown():
            if code in (wx.WXK_ADD, wx.WXK_NUMPAD_ADD, ord("+")) or \
                    evt.GetUnicodeKey() == ord("+"):
                self._volume(10)
                return
            if code in (wx.WXK_SUBTRACT, wx.WXK_NUMPAD_SUBTRACT,
                        ord("-")) or evt.GetUnicodeKey() == ord("-"):
                self._volume(-10)
                return
        if evt.AltDown() and not evt.ControlDown() and \
                not evt.ShiftDown():
            if code in (ord("S"), ord("s")):
                self._silenciar()
                return
            if code in (ord("T"), ord("t")):
                acoes = self.acoes
                if "tempo" in acoes:
                    acoes["tempo"]()
                return
            if code in (ord("E"), ord("e")) and "ensurdecer" in self.acoes:
                self.acoes["ensurdecer"]()
                return
            if code in (ord("G"), ord("g")) and "gravar" in self.acoes:
                self.acoes["gravar"]()
                return
        if evt.GetKeyCode() == wx.WXK_ESCAPE and not (
                evt.AltDown() or evt.ControlDown() or evt.ShiftDown()):
            self._escape()
            return
        evt.Skip()

    def _escape(self):
        e = self.chamada.estado
        if e == ch.TOCANDO:
            self.acoes["recusar"]()
        elif e in (ch.CHAMANDO, ch.CONECTANDO):
            self.acoes["desligar"]()
        elif e == ch.EM_CHAMADA:
            self.ocultar()          # Esc esconde; encerrar e so pelo Desligar
        else:
            self.fechar()

    def ocultar(self):
        """Esconde a janela com a chamada em andamento."""
        if self._ao_ocultar is not None:
            self._ao_ocultar(self)
        else:
            self.Hide()

    def _ao_fechar(self, _evt):
        if self.chamada.ativa:
            # nao fecha com a chamada aberta: trata como Esc
            self._escape()
            return
        self.fechar()

    def fechar(self):
        if getattr(self, "_fechado", False):
            return
        self._fechado = True
        cb, self._ao_fechar_cb = self._ao_fechar_cb, None
        if cb is not None:
            cb()
        self.Destroy()
