"""Clicar por voz: acha os botões, links e campos da janela pela Automação da
Interface do Windows (a mesma que os leitores de tela usam) e clica neles.

Nada é fotografado: só nome e posição dos itens, e só na memória.
"""
from __future__ import annotations

import ctypes
import difflib
import logging
import re
import time
import tkinter as tk
from ctypes import wintypes
from dataclasses import dataclass

from pynput.mouse import Button

from .comandos import por_extenso
from .ouvido import simplificar

log = logging.getLogger("gestos")
_user32 = ctypes.WinDLL("user32")
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.MonitorFromWindow.restype = wintypes.HANDLE
_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]

MAX_ITENS = 199
DURACAO_S = 30.0
# Tipos clicáveis da UI Automation
_BOTAO, _CAIXA, _LISTA_SUSP, _CAMPO, _LINK, _ITEM, _MENU, _OPCAO, _ABA, _ARVORE, _SPLIT = (
    50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50019, 50024, 50031)
_TIPOS = (_BOTAO, _CAIXA, _LISTA_SUSP, _CAMPO, _LINK, _ITEM, _MENU, _OPCAO, _ABA, _ARVORE, _SPLIT)

# O que se fala em português -> como pode estar escrito num programa em inglês
_TRADUCOES = {
    "salvar": "save", "salvar como": "save as", "abrir": "open", "fechar": "close", "cancelar": "cancel",
    "arquivo": "file", "editar": "edit", "exibir": "view", "configuracoes": "settings", "enviar": "send",
    "procurar": "search|find", "pesquisar": "search", "buscar": "search", "novo": "new", "nova aba": "new tab",
    "sim": "yes", "nao": "no", "baixar": "download", "entrar": "sign in|log in|login|join", "proximo": "next",
    "voltar": "back", "avancar": "forward|next", "ajuda": "help", "excluir": "delete", "apagar": "delete",
    "remover": "remove", "adicionar": "add", "compartilhar": "share", "curtir": "like", "tocar": "play",
    "inscrever": "subscribe", "amigos": "friends", "biblioteca": "library", "loja": "store", "inicio": "home",
    "atualizar": "refresh|reload|update", "minimizar": "minimize", "maximizar": "maximize|restore",
    "copiar": "copy", "colar": "paste", "imprimir": "print", "instalar": "install", "continuar": "continue",
    "aplicar": "apply", "mais": "more", "menu": "menu", "perfil": "profile", "tela cheia": "full screen",
}
_ARRISCADO = re.compile(
    r"\b(enviar|envia|send|submit|excluir|exclua|apagar|deletar|delete|remover|remove|esvaziar|empty|comprar|compre|"
    r"buy|purchase|pagar|pague|pay|checkout|finalizar|pedido|order|publicar|publish|postar|post|tweet|"
    r"transferir|transfer|desinstalar|uninstall|formatar|format|assinar|subscribe now|discard|descartar)\b")

_NUMEROS = {simplificar(por_extenso(n)): n for n in range(1, 101)}
_NUMEROS.update({"cento e " + k: 100 + n for k, n in list(_NUMEROS.items()) if n < 100})
_NUMEROS.update({"uma": 1, "duas": 2, "meia": 6, "catorze": 14})


@dataclass
class Item:
    nome: str
    tipo: int
    x: int
    y: int
    w: int
    h: int

    @property
    def centro(self):
        return self.x + self.w // 2, self.y + self.h // 2


def _numero(texto: str) -> int | None:
    return int(texto) if texto.isdigit() else _NUMEROS.get(texto)


class _Automacao:
    """UI Automation via comtypes. Criar e usar sempre na mesma thread."""

    def __init__(self):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        uia = comtypes.client.GetModule("UIAutomationCore.dll")
        self.a = comtypes.client.CreateObject(uia.CUIAutomation8, interface=uia.IUIAutomation2)
        self.a.ConnectionTimeout, self.a.TransactionTimeout = 2000, 4000  # programa travado não trava a voz
        cond = self.a.CreateOrConditionFromArray([self.a.CreatePropertyCondition(30003, t) for t in _TIPOS])
        for prop, valor in ((30010, True), (30022, False)):  # habilitado, dentro da tela
            cond = self.a.CreateAndCondition(cond, self.a.CreatePropertyCondition(prop, valor))
        self.cond = cond
        self.cache = self.a.CreateCacheRequest()
        for prop in (30005, 30001, 30003):  # nome, retângulo, tipo
            self.cache.AddProperty(prop)

    def itens(self, hwnd) -> list[Item]:
        achados = self.a.ElementFromHandle(hwnd).FindAllBuildCache(4, self.cond, self.cache)  # 4 = descendentes
        saida = []
        for i in range(achados.Length):
            e = achados.GetElement(i)
            r = e.CachedBoundingRectangle
            saida.append(Item((e.CachedName or "").strip(), e.CachedControlType, r.left, r.top,
                              r.right - r.left, r.bottom - r.top))
        return saida


class _Etiquetas:
    """Janela transparente com os números. Não recebe clique nem foco. Só na thread do Tk."""
    FUNDO = "#010203"

    def __init__(self, root):
        self.win = w = tk.Toplevel(root)
        w.attributes("-alpha", 0.0)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-transparentcolor", self.FUNDO)
        self.tela = tk.Canvas(w, bg=self.FUNDO, highlightthickness=0)
        self.tela.pack(fill="both", expand=True)
        w.geometry("10x10+0+0")
        w.update_idletasks()
        self.hwnd = h = _user32.GetParent(w.winfo_id()) or w.winfo_id()
        _user32.SetWindowLongW(h, -20, _user32.GetWindowLongW(h, -20) | 0x80000 | 0x20 | 0x80 | 0x08000000)
        self.escala = _user32.GetDpiForSystem() / 96

    def mostrar(self, area, itens, linhas=()):
        x, y, w, h = area
        c = self.tela
        c.delete("all")
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        for a in linhas:
            c.create_rectangle(a[0] - x, a[1] - y, a[2] - x, a[3] - y, outline="#f4b400", width=2)
        fonte = ("Segoe UI Semibold", -int((26 if linhas else 14) * self.escala))
        for n, (cx, cy) in itens:
            t = c.create_text(cx - x, cy - y, text=str(n), font=fonte, fill="#202124", anchor="center")
            b = c.bbox(t)
            c.create_rectangle(b[0] - 4, b[1] - 1, b[2] + 4, b[3] + 1, fill="#f4b400", outline="#202124")
            c.tag_raise(t)
        self.win.attributes("-alpha", 0.95)
        _user32.SetWindowPos(self.hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)

    def esconder(self):
        self.win.attributes("-alpha", 0.0)
        self.tela.delete("all")


class Tela:
    def __init__(self, aviso, comandos):
        self.aviso, self.comandos = aviso, comandos
        self.modo: str | None = None  # "numeros" ou "grade"
        self.itens: dict[int, Item] = {}
        self.area = (0, 0, 0, 0)
        self._ate = 0.0
        self._acao = "simples"
        self._auto: _Automacao | None = None
        self._etiquetas: _Etiquetas | None = None
        aviso.chamar(self._criar_etiquetas)
        aviso.ao_fechar.append(self._soltar_etiquetas)

    # --- desenho ------------------------------------------------------------
    def _criar_etiquetas(self):
        self._etiquetas = _Etiquetas(self.aviso.root)

    def _soltar_etiquetas(self):
        self._etiquetas = None

    def _desenhar(self, *args):
        self.aviso.chamar(lambda: self._etiquetas and self._etiquetas.mostrar(*args))

    def esconder(self):
        self.modo, self.itens = None, {}
        self.aviso.chamar(lambda: self._etiquetas and self._etiquetas.esconder())

    def conferir_prazo(self):
        if self.modo and time.monotonic() > self._ate:
            self.esconder()

    # --- leitura --------------------------------------------------------------
    def _janelas(self) -> list:
        """A janela da frente e os menus abertos do mesmo programa."""
        frente = _user32.GetForegroundWindow()
        if not frente:
            return []
        pid, outro = wintypes.DWORD(), wintypes.DWORD()
        _user32.GetWindowThreadProcessId(frente, ctypes.byref(pid))
        menus = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            if h != frente and _user32.IsWindowVisible(h):
                _user32.GetWindowThreadProcessId(h, ctypes.byref(outro))
                b = ctypes.create_unicode_buffer(80)
                _user32.GetClassNameW(h, b, 80)
                if outro.value == pid.value and (b.value == "#32768" or "Popup" in b.value or "Menu" in b.value):
                    menus.append(h)
            return True
        _user32.EnumWindows(cb, 0)
        return menus + [frente]

    def ler(self) -> list[Item]:
        if self._auto is None:
            self._auto = _Automacao()
        janelas = self._janelas()
        itens: list[Item] = []
        for tentativa in range(2):
            itens = []
            for h in janelas:
                r = wintypes.RECT()
                _user32.GetWindowRect(h, ctypes.byref(r))
                try:
                    itens += [i for i in self._auto.itens(h) if i.w > 3 and i.h > 3
                              and r.left <= i.centro[0] < r.right and r.top <= i.centro[1] < r.bottom]
                except Exception as e:  # programa que não responde ou não informa os itens
                    log.warning("não consegui ler uma janela: %s", type(e).__name__)
            if len(itens) > 8 or tentativa:
                break
            time.sleep(0.6)  # navegadores só montam a lista depois do primeiro pedido
        vistos, unicos = set(), []
        for i in itens:
            chave = (i.centro[0] // 6, i.centro[1] // 6)
            if chave not in vistos:
                vistos.add(chave)
                unicos.append(i)
        return unicos

    @staticmethod
    def procurar(alvo: str, itens: list[Item]) -> list[Item]:
        """Itens que combinam com o nome falado, só os do melhor nível de semelhança."""
        alvo = simplificar(alvo)
        for artigo in ("botao ", "link ", "campo ", "aba ", "menu ", "item ", "opcao "):
            if alvo.startswith(artigo) and len(alvo) > len(artigo):
                alvo = alvo[len(artigo):]
                break
        alvo = re.sub(r"^(de|do|da|o|a) ", "", alvo)
        if not alvo:
            return []
        alvos = [alvo] + _TRADUCOES.get(alvo, "").split("|") if alvo in _TRADUCOES else [alvo]
        nomes = [(simplificar(i.nome), i) for i in itens if i.nome]
        niveis = (
            lambda n: n in alvos,
            lambda n: any(n.startswith(a + " ") for a in alvos),
            lambda n: any(re.search(rf"\b{re.escape(a)}\b", n) for a in alvos),
            lambda n: any(difflib.SequenceMatcher(None, n, a).ratio() >= 0.8 for a in alvos),
        )
        for nivel in niveis:
            achados = [i for n, i in nomes if nivel(n)]
            if achados:
                return achados
        return []

    # --- ações ------------------------------------------------------------------
    def _clicar(self, x, y, acao):
        self.comandos.mouse.position = (x, y)
        time.sleep(0.05)
        botao = Button.right if acao == "direito" else Button.left
        self.comandos.mouse.click(botao, 2 if acao == "duplo" else 1)

    def _clicar_item(self, item: Item, acao: str) -> str:
        nome = " ".join(item.nome.split())[:50] or "item sem nome"
        self.esconder()
        if acao != "direito" and _ARRISCADO.search(simplificar(item.nome)):
            frente = _user32.GetForegroundWindow()

            def clicar():
                if _user32.GetForegroundWindow() != frente:
                    return "Não cliquei: a janela mudou"
                self._clicar(*item.centro, acao)
            self.comandos.pendente = (f"Cliquei em {nome}", clicar)
            return f'Vou clicar em {nome}. Diga "confirma" ou "cancela"'
        self._clicar(*item.centro, acao)
        return f"Cliquei em {nome}"

    def clicar_em(self, alvo: str, acao: str = "simples") -> str:
        achados = self.procurar(alvo, self.ler())
        if not achados:
            return f'Não achei {alvo} na tela. Diga "mostra os números" para escolher'
        if len(achados) == 1:
            return self._clicar_item(achados[0], acao)
        self._numerar(achados, acao)
        return f"Achei {len(achados)} parecidos. Qual número?"

    def _numerar(self, itens, acao="simples"):
        itens = sorted(itens, key=lambda i: (i.y // 12, i.x))[:MAX_ITENS]
        self.itens = dict(enumerate(itens, 1))
        self.modo, self._acao, self._ate = "numeros", acao, time.monotonic() + DURACAO_S
        x, y = min(i.x for i in itens) - 30, min(i.y for i in itens) - 30
        w, h = max(i.x + i.w for i in itens) + 30 - x, max(i.y + i.h for i in itens) + 30 - y
        # Itens largos (linhas de lista) levam o número no começo; os pequenos, no canto
        self._desenhar((x, y, w, h), [(n, (i.x + 10, i.y + min(i.h // 2, 14))) for n, i in self.itens.items()])

    def mostrar_numeros(self) -> str:
        itens = self.ler()
        if not itens:
            return 'Não achei itens nesta janela. Diga "mostra a grade"'
        self._numerar(itens)
        return f"{len(self.itens)} itens. Diga o número"

    def mostrar_grade(self) -> str:
        class Info(ctypes.Structure):
            _fields_ = [("n", wintypes.DWORD), ("tela", wintypes.RECT), ("util", wintypes.RECT), ("f", wintypes.DWORD)]
        i = Info(n=ctypes.sizeof(Info))
        _user32.GetMonitorInfoW(_user32.MonitorFromWindow(_user32.GetForegroundWindow(), 1), ctypes.byref(i))
        r = i.tela
        self._grade((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return 'Diga um número para aproximar, ou "clica" no meio'

    def _celulas(self):
        x, y, w, h = self.area
        return {l * 3 + c + 1: (x + w * c // 3, y + h * l // 3, x + w * (c + 1) // 3, y + h * (l + 1) // 3)
                for l in range(3) for c in range(3)}

    def _grade(self, area):
        self.modo, self.area, self._ate = "grade", area, time.monotonic() + DURACAO_S
        cel = self._celulas()
        self._desenhar(area, [(n, ((a[0] + a[2]) // 2, (a[1] + a[3]) // 2)) for n, a in cel.items()], cel.values())

    # --- fala -------------------------------------------------------------------
    def atender(self, pedido: str) -> str | None:
        """Trata a fala se ela for de clicar na tela; None se não for."""
        t = simplificar(pedido)
        self.conferir_prazo()
        if re.fullmatch(r"(mostra|mostre|mostrar|exibe|poe|coloca)( me)?( os| as)? (numeros|opcoes|botoes)( na tela)?|"
                        r"numeros( na tela)?", t):
            return self.mostrar_numeros()
        if re.fullmatch(r"(mostra|mostre|mostrar|exibe|poe|coloca)( a)? grade( na tela)?|grade", t):
            return self.mostrar_grade()
        if self.modo and re.fullmatch(r"(esconde|esconder|tira|cancela|cancelar|sai|fecha|limpa)"
                                      r"( os numeros| a grade| tudo)?|deixa( pra la)?", t):
            self.esconder()
            return "Pronto"
        if re.fullmatch(r"clica com o( botao)? direito", t) and not self.modo:
            return None  # frase pronta: clica onde o mouse está
        acao, resto = self._separar_acao(t)
        if self.modo:
            n = _numero(re.sub(r"^((o|a|no|na|em|numero|item|opcao) )+", "", resto))
            if n is not None:
                return self._numero_falado(n, acao)
            if self.modo == "grade" and acao and not resto:
                x, y, w, h = self.area
                self.esconder()
                time.sleep(0.1)
                self._clicar(x + w // 2, y + h // 2, acao)
                return "Cliquei"
        if acao and resto:
            m = re.match(r"^\s*\S+(?:\s+(?:com o (?:bot[aã]o )?)?(?:duplo|direito|esquerdo|duas vezes))?\s+(?:em cima\s+)?"
                         r"(?:em|no|na|nos|nas|do|da|o|a)?\s*(.+)$", pedido.strip(" .!?"), re.I | re.S)
            alvo = m.group(1).strip() if m else resto
            return self.clicar_em(alvo, acao)
        return None

    def e_escolha(self, texto: str) -> bool:
        """A fala é uma escolha nos números ou na grade que estão na tela?"""
        acao, resto = self._separar_acao(simplificar(texto))
        numero = _numero(re.sub(r"^((o|a|no|na|em|numero|item|opcao) )+", "", resto))
        return numero is not None or bool(acao and not resto and self.modo == "grade") \
            or simplificar(texto) in ("cancela", "esconde", "sai", "deixa")

    @staticmethod
    def _separar_acao(t: str) -> tuple[str | None, str]:
        m = re.match(r"(?:clica|clique|clicar|click|aperta o botao|seleciona o item)\b"
                     r"(?: (?:com o (?:botao )?)?(duplo|direito|esquerdo|duas vezes)\b)?(?: (?:em cima )?(?:em|no|na|nos|nas|do|da)\b)?\s*(.*)$", t)
        if not m:
            return None, t
        return {"duplo": "duplo", "duas vezes": "duplo", "direito": "direito"}.get(m.group(1), "simples"), m.group(2)

    def _numero_falado(self, n: int, acao: str | None) -> str:
        if self.modo == "grade":
            cel = self._celulas().get(n)
            if not cel:
                return "Não tem esse número: diga de 1 a 9"
            area = (cel[0], cel[1], cel[2] - cel[0], cel[3] - cel[1])
            if acao or area[2] < 60:
                self.esconder()
                time.sleep(0.1)
                self._clicar(area[0] + area[2] // 2, area[1] + area[3] // 2, acao or "simples")
                return "Cliquei"
            self._grade(area)
            return "Aproximei"
        item = self.itens.get(n)
        if not item:
            return f"Não tem o número {n}"
        return self._clicar_item(item, acao or self._acao)
