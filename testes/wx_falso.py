# SPDX-License-Identifier: GPL-3.0-or-later
"""Um wx minimo, so para testar a logica da janela fora do Windows.

Nao desenha nada: guarda itens, selecao e foco, e executa CallAfter na hora.
Os testes de verdade da interface (NVDA, teclado) sao feitos no Windows.
"""
import types

_foco = [None]
ID_ANY, ID_OK, ID_CANCEL = -1, 5100, 5101
ID_YES, ID_NO = 5103, 5104
YES, NO, OK, CANCEL = 2, 8, 4, 16
YES_NO = YES | NO
NO_DEFAULT = CANCEL_DEFAULT = 0
ICON_WARNING = ICON_QUESTION = ICON_INFORMATION = 0
DEFAULT_DIALOG_STYLE = RESIZE_BORDER = 0
LB_SINGLE = LB_HSCROLL = TE_MULTILINE = TE_PASSWORD = TE_READONLY = 0
TR_HAS_BUTTONS = TR_HIDE_ROOT = 0
VERTICAL = HORIZONTAL = EXPAND = ALL = BOTTOM = TOP = LEFT = RIGHT = 0
ALIGN_RIGHT = ALIGN_CENTER = RA_SPECIFY_COLS = 0
TE_PROCESS_ENTER = 1024
LB_EXTENDED = FD_SAVE = FD_OPEN = FD_OVERWRITE_PROMPT = 0
FD_FILE_MUST_EXIST = 0
EVT_RADIOBOX = EVT_SIZE = object()
EVT_TEXT_ENTER, EVT_TEXT_PASTE = object(), object()
EVT_TEXT_MAXLEN = object()
TE_CENTER = 0
WHITE = (255, 255, 255)
escolha_lista = [0]       # o que o SingleChoiceDialog "escolhe"
resposta_lista = [ID_OK]
WXK_ESCAPE, WXK_RETURN, WXK_NUMPAD_ENTER = 27, 13, 370
WXK_DELETE, WXK_SPACE, WXK_INSERT = 127, 32, 324
WXK_LEFT, WXK_RIGHT = 314, 316
WXK_UP, WXK_DOWN, WXK_HOME, WXK_END, WXK_PAGEUP, WXK_PAGEDOWN = range(
    315, 321)
LC_REPORT = LC_SINGLE_SEL = LC_NO_HEADER = LC_VIRTUAL = 0
EVT_LIST_ITEM_ACTIVATED = object()
EVT_TREE_ITEM_ACTIVATED = object()
EVT_TREE_SEL_CHANGED = object()
EVT_TREE_ITEM_CONTEXT_MENU = object()
EVT_TREE_ITEM_MENU = object()
EVT_CLOSE = EVT_CHAR_HOOK = EVT_MENU = EVT_LISTBOX_DCLICK = object()
EVT_CONTEXT_MENU = EVT_KEY_DOWN = EVT_BUTTON = EVT_LISTBOX = EVT_KILL_FOCUS = object()
EVT_CHILD_FOCUS = EVT_LEFT_DOWN = object()
EVT_CHAR = object()
EVT_SET_FOCUS = object()
TE_PASSWORD = 2048
EVT_CHOICE = EVT_TEXT = EVT_CHECKBOX = EVT_SPINCTRL = object()
EVT_CHECKLISTBOX = EVT_TIMER = object()
DefaultPosition = (-1, -1)
mensagens = []          # o que passou por MessageBox
resposta_messagebox = [NO]


def CallAfter(f, *a, **k):
    f(*a, **k)


def GetActiveWindow():
    return None


def GetTopLevelWindows():
    return []


def CallLater(ms, f, *a, **k):
    return None


def MessageBox(texto, titulo="", estilo=0, pai=None):
    mensagens.append(texto)
    return resposta_messagebox[0]


def Point(x, y):
    return (x, y)


criados = []         # controles na ordem de criacao (a ordem que o leitor
#                      de tela usa para achar o rotulo de cada caixa)


class Janela:
    def __init__(self, *a, **k):
        self.vivo = True
        criados.append(self)

    def GetBestSize(self):
        class Tamanho(tuple):
            width, height = property(lambda s: s[0]), property(lambda s: s[1])
        return Tamanho((80, 23))

    def Bind(self, *a, **k):
        # guarda o tratador de cada evento, para os testes o chamarem
        if len(a) >= 2:
            if not hasattr(self, "ligacoes"):
                self.ligacoes = {}
            self.ligacoes[a[0]] = a[1]
            id_ = k.get("id")
            if id_ is None and len(a) > 2:
                origem = a[2]
                id_ = origem.GetId() if hasattr(origem, "GetId") else origem
            if id_ is not None:
                if not hasattr(self, "ligacoes_por_id"):
                    self.ligacoes_por_id = {}
                self.ligacoes_por_id[(a[0], id_)] = a[1]

    def Show(self, v=True):
        self.visivel = bool(v)

    def Hide(self):
        self.visivel = False

    def IsShown(self):
        return bool(getattr(self, "visivel", True))

    def Layout(self):
        pass

    def SetName(self, nome):
        self.nome_acessivel = nome

    def GetId(self):
        return getattr(self, "id", ID_ANY)

    def Close(self, *a):
        self.vivo = False

    def RequestUserAttention(self, *a):
        pass

    def SetFocus(self):
        _foco[0] = self

    def PopupMenu(self, menu, pos=None):
        self.menu_popup = menu
        return True

    def IsShown(self):
        return getattr(self, "visivel", True) is not False

    def Destroy(self):
        self.vivo = False
        if _foco[0] is self:
            _foco[0] = None
        return True

    def IsEnabled(self):
        return getattr(self, "ativo", True)

    def Enable(self, v=True):
        self.ativo = bool(v)
        return True

    def HasFocus(self):
        return _foco[0] is self

    def __bool__(self):
        return getattr(self, "vivo", True)


class Frame(Janela):
    def IsIconized(self):
        return False

    def IsActive(self):
        return False

    def IsShown(self):
        return True

    def SetTitle(self, t):
        self.titulo = t

    def GetTitle(self):
        return getattr(self, "titulo", "")

    def CreateStatusBar(self):
        self.status = ""

    def SetStatusText(self, t):
        self.status = t

    def GetMenuBar(self):
        return getattr(self, "barra_de_menus", None)

    def SetAcceleratorTable(self, tabela):
        self.tabela_de_aceleracao = tabela

    def SetMenuBar(self, b):
        self.barra_de_menus = b
        pass

    def Centre(self):
        pass

    def Show(self):
        pass

    def Hide(self):
        pass

    def Raise(self):
        pass

    def Destroy(self):
        self.vivo = False

    def IsActive(self):
        return True

    def SetBackgroundColour(self, c):
        pass

    def ShowFullScreen(self, v):
        self.cheia = v

    def GetClientSize(self):
        return (1920, 1080)

    def FindFocus(self):
        return _foco[0]


class Fonte:
    def GetPointSize(self):
        return 9

    def SetPointSize(self, n):
        pass


class SingleChoiceDialog:
    def __init__(self, pai, texto, titulo, opcoes):
        self.opcoes = opcoes

    def ShowModal(self):
        return resposta_lista[0]

    def GetSelection(self):
        return escolha_lista[0]

    def SetSelection(self, i):
        pass

    def Destroy(self):
        pass


texto_digitado = [None]    # o que o TextEntryDialog "devolve" (None: o inicial)


class TextEntryDialog(SingleChoiceDialog):
    def __init__(self, pai, texto, titulo, valor=""):
        self.valor = valor

    def GetValue(self):
        return self.valor if texto_digitado[0] is None else texto_digitado[0]


class MultiChoiceDialog(SingleChoiceDialog):
    def SetSelections(self, itens):
        self.marcadas = list(itens)

    def GetSelections(self):
        return getattr(self, "novas", self.marcadas)


class Dialog(Frame):
    def SetSizer(self, s):
        pass

    def EndModal(self, codigo):
        self.encerrado = codigo

    def SetEscapeId(self, i):
        pass

    def Fit(self):
        pass

    def Layout(self):
        pass

    def CentreOnParent(self):
        pass

    def GetTitle(self):
        return getattr(self, "titulo", "")

    def __init__(self, pai=None, title="", **k):
        super().__init__()
        self.titulo = title
        self.mostrado = False

    def Show(self, v=True):
        self.mostrado = v
        self.visivel = v

    def Hide(self):
        self.mostrado = False
        self.visivel = False

    def CreateStdDialogButtonSizer(self, flags):
        return None

    def SetSizerAndFit(self, s):
        pass


class RadioBox(Janela):
    def __init__(self, *a, **k):
        super().__init__()
        self.sel = 0

    def GetSelection(self):
        return self.sel

    def SetSelection(self, i):
        self.sel = i


class StaticBitmap(Janela):
    def SetBitmap(self, b):
        self.bitmap = b

    def SetPosition(self, p):
        self.posicao = p


class Image:
    def __init__(self, w, h, dados):
        assert len(dados) == w * h * 3
        self.w, self.h = w, h


class Bitmap:
    def __init__(self, img):
        self.img = img


class Panel(Janela):
    def SetSizer(self, s):
        pass

    def SetSize(self, t):
        self.tamanho = t

    def SetBackgroundColour(self, c):
        pass

    def Show(self, v=True):
        self.visivel = v

    def Layout(self):
        pass


class Choice(Janela):
    def __init__(self, *a, choices=(), **k):
        super().__init__()
        self.itens, self.sel = list(choices), -1

    def Set(self, itens):
        self.itens, self.sel = list(itens), -1

    def GetSelection(self):
        return self.sel

    def SetSelection(self, i):
        assert -1 <= i < len(self.itens), (i, len(self.itens))
        self.sel = i

    def GetCount(self):
        return len(self.itens)

    def GetString(self, i):
        return self.itens[i]


class SpinCtrl(Janela):
    def __init__(self, *a, initial=0, **k):
        super().__init__()
        self.valor = initial

    def GetValue(self):
        return self.valor

    def SetValue(self, v):
        self.valor = v


class CheckBox(Janela):
    def __init__(self, *a, **k):
        super().__init__()
        self.marcado = False

    def GetValue(self):
        return self.marcado

    def SetValue(self, v):
        self.marcado = bool(v)


class StaticText(Janela):
    def __init__(self, pai=None, label="", **k):
        super().__init__()
        self.label = label

    def SetLabel(self, t):
        self.label = t

    def GetLabel(self):
        return self.label

    def Wrap(self, n):
        pass


class ListBox(Janela):
    def __init__(self, *a, choices=(), **k):
        super().__init__()
        self.itens, self.sel = list(choices), -1

    def Freeze(self):
        pass

    def Thaw(self):
        pass

    def Set(self, itens):
        self.itens, self.sel = list(itens), -1

    def SetString(self, i, texto):
        self.itens[i] = texto

    def Append(self, texto):
        self.itens.append(texto)

    def Delete(self, i):
        del self.itens[i]

    def GetCount(self):
        return len(self.itens)

    def GetSelection(self):
        return self.sel

    def SetSelection(self, i):
        assert 0 <= i < len(self.itens), (i, len(self.itens))
        self.sel = i

    def GetString(self, i):
        return self.itens[i]

    def GetStrings(self):
        return list(self.itens)

    def selecionado(self):
        return self.itens[self.sel] if self.sel >= 0 else None


class CheckListBox(ListBox):
    def __init__(self, *a, choices=(), **k):
        super().__init__()
        self.itens, self.marcas = list(choices), {}

    def Set(self, itens):
        super().Set(itens)
        self.marcas = {}

    def Check(self, i, marcar=True):
        self.marcas[i] = bool(marcar)

    def IsChecked(self, i):
        return self.marcas.get(i, False)


class ListCtrl(Janela):
    """Lista de uma coluna (so o que a janela usa), com os itens em
    `itens` como no ListBox falso."""

    def __init__(self, *a, **k):
        super().__init__()
        self.itens, self.sel = [], -1

    def InsertColumn(self, *a, **k):
        pass

    def SetColumnWidth(self, *a, **k):
        pass

    def GetClientSize(self):
        return types.SimpleNamespace(width=300, height=300)

    def InsertItem(self, i, texto):
        self.itens.insert(i, texto)

    def DeleteAllItems(self):
        self.itens, self.sel = [], -1

    def DeleteItem(self, i):
        del self.itens[i]

    def GetItemCount(self):
        return len(self.itens)

    def GetItemText(self, i):
        return self.itens[i]

    def SetItemText(self, i, texto):
        self.itens[i] = texto

    def GetFirstSelected(self):
        return self.sel

    def Select(self, i, ligar=True):
        assert 0 <= i < len(self.itens), (i, len(self.itens))
        if ligar:
            self.sel = i
        elif self.sel == i:
            self.sel = -1

    def Focus(self, i):
        pass

    def EnsureVisible(self, i):
        pass

    def SetItemCount(self, n):         # lista virtual: o texto fica em `itens`
        pass

    def RefreshItem(self, i):
        pass

    def Refresh(self, *a, **k):
        pass

    def selecionado(self):
        return self.itens[self.sel] if self.sel >= 0 else None


class _ItemArvore:
    def __init__(self, pai, texto):
        self.pai, self.texto, self.dados = pai, texto, None


class TreeCtrl(Janela):
    def __init__(self, *a, **k):
        super().__init__()
        self.itens = []
        self.raiz = None

    def AddRoot(self, texto):
        self.raiz = _ItemArvore(None, texto)
        return self.raiz

    def AppendItem(self, pai, texto):
        item = _ItemArvore(pai, texto)
        self.itens.append(item)
        return item

    def SetItemData(self, item, dados):
        item.dados = dados

    def GetItemData(self, item):
        return item.dados

    def GetItemText(self, item):
        return item.texto

    def DeleteAllItems(self):
        self.itens = []
        self.raiz = None

    def ExpandAll(self):
        pass

    def Show(self, v=True):
        self.visivel = bool(v)

    def Hide(self):
        self.visivel = False

    def IsShown(self):
        return bool(getattr(self, "visivel", True))

    def Layout(self):
        pass


class TextCtrl(Janela):
    def __init__(self, *a, value="", **k):
        super().__init__()
        self.valor = value
        self.estilo = k.get("style", 0)

    def GetValue(self):
        return self.valor

    def SetValue(self, v):
        self.valor = v

    def Clear(self):
        self.valor = ""

    def SetMaxLength(self, n):
        self.maximo = n

    def SelectAll(self):
        self.tudo_selecionado = True

    def WriteText(self, texto):
        if getattr(self, "tudo_selecionado", False):
            self.valor, self.tudo_selecionado = "", False
        self.valor += texto
        self.ponto = len(self.valor)

    def SetInsertionPoint(self, i):
        self.ponto = i

    def GetInsertionPoint(self):
        return getattr(self, "ponto", 0)

    def ShowPosition(self, i):
        pass

    def SetInsertionPointEnd(self):
        pass

    def GetFont(self):
        return Fonte()

    def SetFont(self, f):
        pass


class Button(Janela):
    def __init__(self, pai=None, *a, label="", **k):
        super().__init__()
        self.label = label or (a[1] if len(a) > 1 else "")
        self.visivel = True

    def SetDefault(self):
        pass

    def SetLabel(self, t):
        self.label = t

    def GetLabel(self):
        return self.label

    def Enable(self, v=True):
        self.ativo = v

    def Disable(self):
        self.ativo = False


class Timer:
    """Guarda intervalo e estado; o teste chama o handler de `dlg`."""
    def __init__(self, pai=None, *a, **k):
        self.pai = pai
        self.intervalo = 0
        self.ativo = False

    def Start(self, ms=0):
        self.intervalo = ms
        self.ativo = True
        return True

    def Stop(self):
        self.ativo = False
        return True


class BoxSizer:
    def __init__(self, *a):
        pass

    def Add(self, *a, **k):
        pass

    def Clear(self, *a, **k):
        pass

    def SetMinSize(self, *a, **k):
        pass


class WrapSizer(BoxSizer):
    pass


class MenuItem:
    def __init__(self):
        self.marcado = False
        self.rotulo = ""
        self.id = id(self)
        self.submenu = None

    def GetId(self):
        return self.id

    def GetLabel(self):
        return self.rotulo

    def GetItemLabel(self):
        return self.rotulo

    def GetSubMenu(self):
        return self.submenu

    def SetItemLabel(self, rotulo):
        self.rotulo = rotulo

    def Check(self, v=True):
        self.marcado = v

    def IsEnabled(self):
        return True

    def IsSeparator(self):
        return False

    def IsCheckable(self):
        return False

    def IsChecked(self):
        return self.marcado


class Menu:
    def __init__(self, *a, **k):
        self.itens = []
        self.submenus = []
        self.ligacoes = {}
        self.destruido = False
        self._item_de_submenu = {}

    def Bind(self, evento, handler, item=None, **k):
        self.ligacoes[item.GetId() if item is not None else "todos"] = handler

    def Destroy(self):
        self.destruido = True

    def Append(self, id_=None, rotulo="", *a, **k):
        item = MenuItem()
        # o wx real guarda o id passado; o falso tambem (a copia do menu do
        # Alt so faz sentido com os mesmos ids). O ID_ANY (-1) nao pode
        # virar o id de todos os itens: menu.FindItemById depende de ids
        # unicos.
        if id_ is not None and id_ not in (-1, ID_ANY):
            item.id = id_
        item.rotulo = rotulo or (a[0] if a else "")
        self.itens.append(item)
        return item

    def AppendItem(self, item):
        """Acrescenta um item já criado (o wx real aceita; o _aplicar_menu
        recoloca os mesmos objetos). Um item de submenu volta para
        `submenus`, para o menu continuar enxergando a árvore."""
        if getattr(item, "submenu", None) is not None:
            rotulo = item.GetLabel()
            self.submenus.append((rotulo, item.submenu))
            self._item_de_submenu[id(item.submenu)] = item
        else:
            self.itens.append(item)
        return item

    AppendCheckItem = Append
    AppendRadioItem = Append

    def AppendSeparator(self):
        pass

    def GetMenuItems(self):
        # Como o wx real: itens diretos e os de submenu, na ordem em que
        # foram acrescentados. O clone do menu do Alt precisa enxergar os dois.
        return list(self.itens) + [it for it, _s in
                                   _itens_de_submenu(self)]

    def GetMenuItemCount(self):
        return len(self.itens)

    def FindItemById(self, id_):
        # como o wx real: procura nos itens diretos e nos de submenu
        achado = next((i for i in self.itens if i.GetId() == id_), None)
        if achado is not None:
            return achado
        for item, submenu in _itens_de_submenu(self):
            if item.GetId() == id_:
                return item
            achado = submenu.FindItemById(id_)
            if achado is not None:
                return achado
        return None

    def Remove(self, item):
        # aceita item de submenu tambem (ele mora em _item_de_submenu)
        if item in self.itens:
            self.itens.remove(item)
            return item
        for rotulo, submenu in list(self.submenus):
            mapa = getattr(self, "_item_de_submenu", {})
            if mapa.get(id(submenu)) is item:
                self.submenus.remove((rotulo, submenu))
                del mapa[id(submenu)]
                return item
        raise ValueError("item não está neste menu")

    def Insert(self, pos, item):
        self.itens.insert(pos, item)
        return item

    def AppendSubMenu(self, submenu, rotulo):
        # o item devolvido fica fora de `itens` (como era), mas é guardado
        # para GetMenuItems enxergar os submenus como o wx real
        self.submenus.append((rotulo, submenu))
        item = MenuItem()
        item.rotulo = rotulo
        item.submenu = submenu
        if not hasattr(self, "_item_de_submenu"):
            self._item_de_submenu = {}
        self._item_de_submenu[id(submenu)] = item
        return item


def _itens_de_submenu(menu):
    """[(item, submenu)] na ordem em que os submenus foram acrescentados."""
    out = []
    for _rotulo, submenu in menu.submenus:
        item = menu._item_de_submenu.get(id(submenu))
        if item is not None:
            out.append((item, submenu))
    return out


ACCEL_NORMAL, ACCEL_ALT, ACCEL_CTRL, ACCEL_SHIFT = 0, 1, 2, 4
MOD_ALT, MOD_CONTROL, MOD_SHIFT = 1, 2, 4
WXK_F1 = 340
WXK_ALT = 1001
WXK_MENU = 1002
WXK_F4 = 343


class AcceleratorEntry:
    def __init__(self, marcas=0, tecla=0, id_=0):
        self.marcas, self.tecla, self.id = marcas, tecla, id_


class AcceleratorTable:
    def __init__(self, entradas=()):
        self.entradas = list(entradas)


class MenuBar:
    def __init__(self):
        self.menus = []

    def Append(self, menu, rotulo=""):
        self.menus.append((rotulo, menu))


TheClipboard = types.SimpleNamespace(Open=lambda: False)
