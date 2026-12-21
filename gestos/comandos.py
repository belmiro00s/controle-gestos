"""Comandos de voz: frases aceitas e o que cada uma faz.

Só frases desta lista são executadas; qualquer outra coisa é ignorada.
"""
from __future__ import annotations

import ctypes
import difflib
import json
import logging
import os
import re
import subprocess
import time
import unicodedata
from ctypes import wintypes

from pynput.keyboard import Controller as Teclado, Key
from pynput.mouse import Button, Controller as Mouse

from . import transferencia
from .midia import ControleMidia

log = logging.getLogger("gestos")
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
WM_CLOSE, SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 0x10, 3, 6, 9
_CLASSES_DO_WINDOWS = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}

# Como falar -> programa instalado (parte do nome). O modelo não conhece os
# nomes em inglês, então aqui entram palavras parecidas e nomes em português.
APELIDOS = {
    "chrome": ["cromo", "google", "google cromo", "navegador"],
    "spotify": ["esporte vai", "músicas"],
    "discord": ["discorde", "discórdia"],
    "steam": ["estime", "jogos"],
    "whatsapp": ["zape", "otis zape", "mensagens"],
    "stremio": ["filmes"],
    "edge": ["edge"],
    "excel": ["excel"],
    "file explorer|explorador de arquivos": ["explorador", "explorador de arquivos", "arquivos", "pastas"],
    "notepad|bloco de notas": ["bloco de notas"],
    "calculator|calculadora": ["calculadora"],
    "settings|configurações": ["configurações"],
    "task manager|gerenciador de tarefas": ["gerenciador de tarefas"],
    "photos|fotos": ["fotos"],
    "camera|câmera": ["câmera"],
    "mail|email": ["e-mail"],
    "calendar|calendário": ["calendário", "agenda"],
    "control panel|painel de controle": ["painel de controle"],
    "snipping tool|ferramenta de captura": ["captura de tela"],
    "microsoft store": ["loja"],
}
_IGNORAR = re.compile(r"uninstall|desinstalar|readme|documentation|reference|manual|release notes|faq|website|samples",
                      re.I)

_UNIDADES = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze",
             "doze", "treze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DEZENAS = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]


def por_extenso(n: int) -> str:
    if n < 20:
        return _UNIDADES[n]
    if n == 100:
        return "cem"
    return _DEZENAS[n // 10] + (f" e {_UNIDADES[n % 10]}" if n % 10 else "")


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def listar_programas() -> dict[str, str]:
    """Nome -> AppID de tudo que está no Menu Iniciar."""
    comando = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
               "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", comando], capture_output=True,
                           timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        itens = json.loads(r.stdout.decode("utf-8-sig"))
    except (OSError, ValueError, subprocess.SubprocessError):
        log.exception("não consegui listar os programas")
        return {}
    if isinstance(itens, dict):
        itens = [itens]
    return {i["Name"]: i["AppID"] for i in itens if not _IGNORAR.search(i["Name"])}


def _achar_programa(alvo: str, programas: dict[str, str]) -> str | None:
    """O nome exato ganha; senão, o mais curto que contém a palavra inteira."""
    opcoes = [_sem_acento(a) for a in alvo.split("|")]
    achados = [n for n in programas if any(re.search(rf"\b{re.escape(a)}\b", _sem_acento(n)) for a in opcoes)]
    return min(achados, key=lambda n: (_sem_acento(n) not in opcoes, len(n)), default=None)


# Teclas que a IA pode apertar. Enter e Delete enviam ou apagam coisas: pedem "confirma".
_TECLAS = {"ctrl": Key.ctrl, "control": Key.ctrl, "alt": Key.alt, "shift": Key.shift, "win": Key.cmd,
           "windows": Key.cmd, "enter": Key.enter, "esc": Key.esc, "escape": Key.esc, "tab": Key.tab,
           "space": Key.space, "espaço": Key.space, "backspace": Key.backspace, "delete": Key.delete,
           "del": Key.delete, "up": Key.up, "down": Key.down, "left": Key.left, "right": Key.right,
           "cima": Key.up, "baixo": Key.down, "esquerda": Key.left, "direita": Key.right,
           "home": Key.home, "end": Key.end, "pageup": Key.page_up, "pagedown": Key.page_down,
           "printscreen": Key.print_screen, **{f"f{i}": getattr(Key, f"f{i}") for i in range(1, 13)}}
_ARRISCADAS = {Key.enter, Key.delete}


# Pedidos em que é normal alguma palavra sumir do texto
_MUDA_PALAVRAS = re.compile(r"resum|encurt|troc|mud|corrig|substitu|traduz|melhor|refa[zc]|reescrev|ultim|primeir|segund|"
                            r"terceir|repetid|duplicad|metade")
_TERMINAIS = {"windowsterminal", "cmd", "powershell", "pwsh", "conhost", "openconsole", "mintty", "wsl", "ubuntu",
              "alacritty", "wezterm-gui", "putty", "code", "cursor"}  # os dois últimos têm terminal dentro


class Comandos:
    """Monta a tabela frase -> (texto do aviso, função) e executa."""

    def __init__(self, cfg: dict, programas: dict[str, str], ao_parar_de_ouvir=lambda: None, ao_desligar=lambda: None):
        self.teclado, self.mouse = Teclado(), Mouse()
        self.midia = ControleMidia(cfg["passo_volume"])
        self.programas = programas
        self.pendente: tuple[str, object] | None = None  # ação esperando "confirma"
        self._tirados: set[str] = set()  # itens que a pessoa mandou tirar da nota
        self._texto = ""  # o que ele escreveu na última nota
        self._escrito = (0, 0, 0.0)  # janela, quantas colagens e quando: para poder reescrever
        self.conversa = None  # contatos e mensagens (gestos/conversa.py)
        self.tela = None  # clique por voz (gestos/tela.py)
        self.tabela: dict[str, tuple[str, object]] = {}
        self._programas()
        self._janelas()
        self._teclas()
        self._midia()
        self._mouse()
        self._add("Voz desligada", ao_parar_de_ouvir, "para de ouvir", "desliga a voz", "desligar a voz")
        self._add("Tudo desligado", ao_desligar, "desliga tudo", "desligar tudo")

    def _add(self, texto, funcao, *frases):
        for f in frases:
            self.tabela.setdefault(f, (texto, funcao))

    def executar(self, frase: str) -> str | None:
        """Executa a frase e devolve o texto do aviso; None se não for comando."""
        item = self.tabela.get(frase)
        if item is None:
            return None
        texto, funcao = item
        try:
            return funcao() or texto
        except Exception:
            log.exception("erro no comando de voz")
            return f"Não consegui: {texto}"

    # --- programas ----------------------------------------------------------
    def _programas(self):
        falas: dict[str, str] = {}
        for alvo, apelidos in APELIDOS.items():
            nome = _achar_programa(alvo, self.programas)
            if nome:
                falas.update(dict.fromkeys(apelidos, nome))
        for nome in self.programas:  # o próprio nome (só entra se o modelo conhecer as palavras)
            fala = " ".join(re.findall(r"[^\W\d_]+", nome.lower()))
            if fala:
                falas.setdefault(fala, nome)
        for fala, nome in falas.items():
            self._add(f"Abrindo {nome}", lambda n=nome: self._abrir(n),
                      *(f"{v}{a} {fala}" for v in ("abre", "abrir", "abra") for a in ("", " o", " a", " os", " as")))
            self._add(f"Indo para {nome}", lambda n=nome: self._ir_para(n),
                      *(f"{v} {fala}" for v in ("vai para", "vai para o", "vai para a", "mostra o", "mostra a")))

    def _abrir(self, nome):
        app = self.programas[nome]
        os.startfile(app if "://" in app else f"shell:AppsFolder\\{app}")

    def _ir_para(self, nome):
        chave = _sem_acento(nome).removeprefix("google ").removeprefix("microsoft ")
        for h in self._janelas_abertas():
            if chave in _sem_acento(self._titulo(h)) or chave == _sem_acento(self._exe(h)):
                if _user32.IsIconic(h):
                    _user32.ShowWindow(h, SW_RESTORE)
                for _ in range(3):
                    if _user32.GetForegroundWindow() != h:
                        self.teclado.tap(Key.alt)  # o Windows só deixa trocar o foco depois de uma tecla
                        _user32.SetForegroundWindow(h)
                        time.sleep(0.2)
                    if _user32.GetForegroundWindow() == h:
                        return f"{nome} está na frente"
                return f"Não consegui trazer {nome} para a frente"
        self._abrir(nome)
        return f"Abrindo {nome}"

    # --- janelas ------------------------------------------------------------
    @staticmethod
    def _titulo(h) -> str:
        b = ctypes.create_unicode_buffer(300)
        _user32.GetWindowTextW(h, b, 300)
        return b.value

    @staticmethod
    def _exe(h) -> str:
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        p = _kernel32.OpenProcess(0x1000, False, pid.value)
        if not p:
            return ""
        try:
            b, n = ctypes.create_unicode_buffer(600), wintypes.DWORD(600)
            ok = _kernel32.QueryFullProcessImageNameW(p, 0, b, ctypes.byref(n))
            return os.path.splitext(os.path.basename(b.value))[0] if ok else ""
        finally:
            _kernel32.CloseHandle(p)

    def _janelas_abertas(self) -> list:
        achadas = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            if _user32.IsWindowVisible(h) and self._titulo(h):
                achadas.append(h)
            return True
        _user32.EnumWindows(cb, 0)
        return achadas

    def _janela_atual(self):
        h = _user32.GetForegroundWindow()
        b = ctypes.create_unicode_buffer(100)
        if h:
            _user32.GetClassNameW(h, b, 100)
        return None if not h or b.value in _CLASSES_DO_WINDOWS else h

    def _na_janela(self, funcao):
        h = self._janela_atual()
        if not h:
            return "Nenhuma janela na frente"
        funcao(h)

    def _janelas(self):
        def mostrar(estado):
            return lambda: self._na_janela(lambda h: _user32.ShowWindow(h, estado))
        self._add("Fechando a janela", lambda: self._na_janela(lambda h: _user32.PostMessageW(h, WM_CLOSE, 0, 0)),
                  "fecha a janela", "fechar a janela", "fecha janela", "fechar janela")
        self._add("Janela minimizada", mostrar(SW_MINIMIZE), "minimiza", "minimizar", "minimiza a janela")
        self._add("Janela maximizada", mostrar(SW_MAXIMIZE), "maximiza", "maximizar", "maximiza a janela")
        self._add("Janela restaurada", mostrar(SW_RESTORE), "restaura", "restaurar", "restaura a janela")
        self._atalho("Minimizar todas as janelas", (Key.cmd, "d"), "minimiza tudo", "minimizar tudo", "área de trabalho")
        self._atalho("Trocou de janela", (Key.alt, Key.tab), "troca de janela", "trocar de janela")
        self._atalho("Janela à esquerda", (Key.cmd, Key.left), "janela para a esquerda", "janela na esquerda")
        self._atalho("Janela à direita", (Key.cmd, Key.right), "janela para a direita", "janela na direita")
        self._atalho("Outro monitor", (Key.cmd, Key.shift, Key.right), "outro monitor", "muda de monitor")
        self._atalho("Menu Iniciar", (Key.cmd,), "menu iniciar", "abre o menu iniciar", "abre o menu")
        self._add("PC bloqueado", lambda: _user32.LockWorkStation() and None, "bloqueia a tela", "bloquear a tela")

    # --- teclas -------------------------------------------------------------
    def _atalho(self, texto, teclas, *frases):
        def apertar():
            *segurar, ultima = teclas
            with self.teclado.pressed(*segurar):
                self.teclado.tap(ultima)
        self._add(texto, apertar, *frases)

    def _teclas(self):
        c = Key.ctrl
        for texto, teclas, *frases in [
            ("Enter", (Key.enter,), "enter", "confirma"),
            ("Esc", (Key.esc,), "escape", "cancela", "sai"),
            ("Tab", (Key.tab,), "próximo campo"),
            ("Tab para trás", (Key.shift, Key.tab), "campo anterior"),
            ("Espaço", (Key.space,), "espaço"),
            ("Apagar", (Key.backspace,), "apaga", "apagar"),
            ("Apagar palavra", (c, Key.backspace), "apaga a palavra", "apagar palavra"),
            ("Seta para cima", (Key.up,), "seta para cima"),
            ("Seta para baixo", (Key.down,), "seta para baixo"),
            ("Seta para a esquerda", (Key.left,), "seta para a esquerda", "seta esquerda"),
            ("Seta para a direita", (Key.right,), "seta para a direita", "seta direita"),
            ("Copiar", (c, "c"), "copia", "copiar"),
            ("Colar", (c, "v"), "cola", "colar"),
            ("Recortar", (c, "x"), "recorta", "recortar"),
            ("Desfazer", (c, "z"), "desfaz", "desfazer"),
            ("Refazer", (c, "y"), "refaz", "refazer"),
            ("Selecionar tudo", (c, "a"), "seleciona tudo", "selecionar tudo"),
            ("Salvar", (c, "s"), "salva", "salvar"),
            ("Procurar", (c, "f"), "procura", "procurar"),
            ("Nova aba", (c, "t"), "nova aba", "abre uma aba"),
            ("Fechar aba", (c, "w"), "fecha a aba", "fechar a aba"),
            ("Reabrir aba", (c, Key.shift, "t"), "reabre a aba", "reabrir a aba"),
            ("Próxima aba", (c, Key.tab), "próxima aba"),
            ("Aba anterior", (c, Key.shift, Key.tab), "aba anterior"),
            ("Atualizar", (Key.f5,), "atualiza", "atualizar", "atualiza a página"),
            ("Voltar", (Key.alt, Key.left), "volta", "voltar", "página anterior"),
            ("Avançar", (Key.alt, Key.right), "avança", "avançar"),
            ("Tela cheia", (Key.f11,), "tela cheia"),
            ("Aumentar zoom", (c, "+"), "aumenta o zoom"),
            ("Diminuir zoom", (c, "-"), "diminui o zoom"),
        ]:
            self._atalho(texto, teclas, *frases)

    # --- mídia --------------------------------------------------------------
    def _midia(self):
        for acao, *frases in [
            ("play_pause", "pausa", "pausar", "toca", "tocar", "continua", "pausa a música", "toca a música"),
            ("proxima", "próxima", "próxima música", "próxima faixa", "pula"),
            ("anterior", "anterior", "música anterior", "faixa anterior", "volta a música"),
            ("mudo", "mudo", "muda o som", "tira o som", "liga o som"),
        ]:
            self._add("Mídia", lambda a=acao: self.midia.executar(a), *frases)

        def variar(d):
            return lambda: f"Volume {self.midia.definir_volume(self.midia.volume() + d):.0%}"
        self._add("Volume", variar(0.10), "aumenta o volume", "aumenta o som", "aumenta", "mais alto")
        self._add("Volume", variar(-0.10), "abaixa o volume", "diminui o volume", "abaixa o som", "abaixa",
                  "diminui", "mais baixo")
        for n in range(101):
            self._add("Volume", lambda v=n: f"Volume {self.midia.definir_volume(v / 100):.0%}",
                      f"volume {por_extenso(n)}", f"volume em {por_extenso(n)}")
        self._add("Volume", lambda: f"Volume {self.midia.definir_volume(1.0):.0%}", "volume máximo")

    # --- mouse --------------------------------------------------------------
    def _mouse(self):
        self._add("Clique", lambda: self.mouse.click(Button.left), "clica", "clicar", "clique")
        self._add("Clique duplo", lambda: self.mouse.click(Button.left, 2), "clique duplo", "clica duas vezes")
        self._add("Clique direito", lambda: self.mouse.click(Button.right), "clique direito", "botão direito",
                  "clica com o direito", "clica com o botão direito")
        self._add("Rolando para cima", lambda: self.mouse.scroll(0, 5), "sobe", "subir", "sobe a página")
        self._add("Rolando para baixo", lambda: self.mouse.scroll(0, -5), "desce", "descer", "desce a página")
        self._atalho("Topo da página", (Key.ctrl, Key.home), "topo da página", "vai para o topo")
        self._atalho("Fim da página", (Key.ctrl, Key.end), "fim da página", "vai para o fim")

    def confirmar(self) -> str:
        texto, funcao = self.pendente
        self.pendente = None
        return funcao() or texto

    # --- usados pela IA -----------------------------------------------------
    def acoes_da_ia(self) -> list[str]:
        """Nomes das ações prontas (as que confirmam ou apagam ficam de fora)."""
        fora = {"Enter", "Tudo desligado", "Voz desligada", "Volume", "Mídia", "Apagar", "Apagar palavra"}
        nomes = [t for t, _ in self.tabela.values()
                 if t not in fora and not t.startswith(("Abrindo ", "Indo para "))]
        return list(dict.fromkeys(nomes)) + ["Tocar ou pausar", "Próxima música", "Música anterior", "Mudo"]

    def acao_da_ia(self, nome: str) -> str | None:
        midia = {"Tocar ou pausar": "play_pause", "Próxima música": "proxima", "Música anterior": "anterior",
                 "Mudo": "mudo"}
        if nome in midia:
            return self.midia.executar(midia[nome])
        if nome not in self.acoes_da_ia():
            return None
        for texto, funcao in self.tabela.values():
            if texto == nome:
                return funcao() or texto
        return None

    def programa(self, falado: str) -> str | None:
        """Acha o programa instalado pelo nome falado, com tolerância a erros."""
        alvo = _sem_acento(falado).strip(" .!?")
        for padrao, apelidos in APELIDOS.items():
            if alvo in [_sem_acento(x) for x in apelidos + padrao.split("|")]:
                nome = _achar_programa(padrao, self.programas)
                if nome:
                    return nome
        if not alvo:
            return None
        nome = _achar_programa(alvo, self.programas)
        if nome:
            return nome
        simples = {re.sub(r"[^a-z0-9 ]", "", _sem_acento(n)): n for n in self.programas}
        curto = re.sub(r"[^a-z0-9 ]", "", alvo)
        parecido = difflib.get_close_matches(curto, simples, 1, 0.85)
        return simples[parecido[0]] if parecido else None

    def _esperar_janela(self, antes, segundos=5.0):
        """Espera a janela nova vir para a frente, para o próximo passo cair nela."""
        fim = time.monotonic() + segundos
        while time.monotonic() < fim:
            if _user32.GetForegroundWindow() not in (antes, None, 0):
                time.sleep(0.4)
                return True
            time.sleep(0.1)
        return False

    def abrir_por_nome(self, falado: str) -> str:
        nome = self.programa(falado)
        if not nome:
            return f"Erro: não achei o programa {falado}"
        antes = _user32.GetForegroundWindow()
        self._abrir(nome)
        ja_na_frente = antes in self._janelas_de(nome)
        if self._esperar_janela(antes, 1.0 if ja_na_frente else 5.0) or ja_na_frente:
            return f"Abri {nome}"
        return f"Mandei abrir {nome}, mas a janela ainda não apareceu"

    def _janelas_de(self, nome: str) -> list:
        chave = _sem_acento(nome).removeprefix("google ").removeprefix("microsoft ")
        return [h for h in self._janelas_abertas()
                if chave == _sem_acento(self._exe(h)) or _sem_acento(self._titulo(h)).endswith(chave)]

    def ir_por_nome(self, falado: str) -> str:
        nome = self.programa(falado)
        return self._ir_para(nome) if nome else f"Erro: não achei o programa {falado}"

    def fechar_por_nome(self, falado: str) -> str:
        nome = self.programa(falado)
        janelas = self._janelas_de(nome) if nome else []
        if not janelas:
            return f"Erro: {nome or falado} não está aberto"
        for h in janelas:
            _user32.PostMessageW(h, WM_CLOSE, 0, 0)  # o programa ainda pergunta se há algo não salvo
        for _ in range(15):
            time.sleep(0.2)
            if not self._janelas_de(nome):
                return f"Fechei {nome}"
        return f"Erro: pedi para fechar {nome}, mas ele continua aberto. Pode estar perguntando algo na tela"

    def abrir_endereco(self, url: str):
        antes = _user32.GetForegroundWindow()
        os.startfile(url)
        self._esperar_janela(antes, 3.0)

    def abrir_site(self, endereco: str) -> str:
        endereco = endereco.strip()
        url = endereco if re.match(r"https?://", endereco, re.I) else "https://" + endereco
        if not re.fullmatch(r"https?://[\w-]+(\.[\w-]+)+(:\d+)?([/?#]\S*)?", url, re.I):
            return f"Erro: endereço inválido: {endereco}"
        self.abrir_endereco(url)
        return f"Abri {endereco}"

    def volume(self, v: float) -> str:
        return f"Volume {self.midia.definir_volume(v):.0%}"

    def acrescentar(self, texto: str) -> str:
        vezes = self._escrito[1] if self._escrito[0] == _user32.GetForegroundWindow() else 0
        antes, tirados = self._texto if vezes else "", self._tirados if vezes else set()
        if "\n" in antes:  # item de lista
            texto = texto[:1].upper() + texto[1:]
        r = self.digitar("\n" + texto)
        self._tirados = tirados - {_sem_acento(l.strip(" -•*.,")) for l in texto.splitlines()}
        self._escrito = (self._escrito[0], vezes + 1, self._escrito[2])
        self._texto = f"{antes}\n{texto}".strip()
        return r if r.startswith("Erro") else f"Acrescentei. O texto inteiro agora é:\n{self._texto}"

    def escrever(self, texto: str) -> str:
        """Texto novo: em editor de texto onde ele acabou de escrever, vai para a linha de baixo."""
        janela, vezes, quando = self._escrito
        if vezes and janela == _user32.GetForegroundWindow() and time.monotonic() - quando < 300 \
                and self._exe(janela).lower() in ("notepad", "notepad++", "winword", "wordpad"):
            return self.acrescentar(texto)
        return self.digitar(texto)

    def na_frente(self) -> str:
        janela = _user32.GetForegroundWindow()
        return self._exe(janela) if janela else ""

    def nota_atual(self) -> str:
        janela, vezes, quando = self._escrito
        recente = vezes and janela == _user32.GetForegroundWindow() and time.monotonic() - quando < 300
        return self._texto[:3000] if recente else ""

    def ordenar(self) -> bool:
        linhas = [l for l in self.nota_atual().splitlines() if l.strip()]
        if len(linhas) < 2 or len(self._texto) > 3000:
            return False
        linhas = [l[:1].upper() + l[1:] for l in linhas]
        return self.reescrever("\n".join(sorted(linhas, key=_sem_acento))).startswith("Reescrevi")

    def reescrever(self, texto: str, pedido: str = "") -> str:
        """Desfaz o que ele mesmo escreveu por último nesta janela e escreve o texto novo."""
        janela, vezes, quando = self._escrito
        if not vezes or janela != _user32.GetForegroundWindow() or time.monotonic() - quando > 300:
            return "Erro: não fui eu que escrevi por último nesta janela, então não mexi no texto"
        # A IA às vezes traz de volta um item já tirado: só volta se a pessoa falou dele agora
        def item(linha):
            return _sem_acento(linha.strip(" -•*.,"))
        falado = _sem_acento(pedido)
        linhas = [l for l in texto.splitlines() if item(l) not in self._tirados or item(l) in falado]
        texto = "\n".join(linhas)
        # Nada pode sumir sem a pessoa pedir (a IA às vezes corta a lista no meio)
        if not _MUDA_PALAVRAS.search(falado):
            def palavras(t):
                return set(re.findall(r"\w{3,}", _sem_acento(t)))
            sumiu = palavras(self._texto) - palavras(texto) - palavras(falado)
            if sumiu:
                return ("Erro: não mexi no texto, porque a versão nova perdeu: " + ", ".join(sorted(sumiu)) +
                        ". Chame reescrever_texto de novo com o texto completo, sem reticências:\n" + self._texto)
        novas, velhas = {item(l) for l in linhas}, {item(l) for l in self._texto.splitlines()}
        if len(velhas) > 1:
            self._tirados = (self._tirados | (velhas - novas)) - novas - {""}
        tirados = self._tirados
        for _ in range(vezes):
            self.apertar((Key.ctrl, "z"))
            time.sleep(0.15)
        r = self.digitar(texto)
        self._tirados = tirados
        return r if r.startswith("Erro") else f"Reescrevi. O texto inteiro agora é:\n{texto}"

    def digitar(self, texto: str) -> str:
        self._escrito = (_user32.GetForegroundWindow(), 1, time.monotonic())
        self._texto = texto.strip()
        self._tirados = set()
        texto = "\n".join(" ".join(linha.split()) for linha in texto.rstrip().splitlines())
        if self._exe(_user32.GetForegroundWindow() or 0).lower() in _TERMINAIS:
            texto = " ".join(texto.split())  # em terminal, uma quebra de linha executa o comando
        if len(texto) > 1:  # cola tudo de uma vez: digitando rápido, alguns programas perdem letras
            copiado = transferencia.guardar()
            if copiado is not None and transferencia.por_texto(texto.replace("\n", "\r\n")):
                try:
                    self.apertar((Key.ctrl, "v"))
                    time.sleep(0.8)  # o programa ainda vai ler
                finally:
                    transferencia.devolver(copiado)
                return f"Digitei: {texto}"
        texto = " ".join(texto.split())  # digitada, a quebra de linha apertaria Enter
        janela = _user32.GetForegroundWindow()
        for i, letra in enumerate(texto):
            if _user32.GetForegroundWindow() != janela:
                return f"Erro: a janela mudou e parei de escrever. Só saiu: {texto[:i]}"
            self.teclado.type(letra)
            time.sleep(0.03)  # rápido demais, o Bloco de Notas troca acentos por "!"
        return f"Digitei: {texto}"

    @staticmethod
    def ler_teclas(combinacao: str) -> tuple | None:
        partes = [p.strip().lower() for p in combinacao.split("+")]
        teclas = tuple(_TECLAS.get(p, p if len(p) == 1 else None) for p in partes)
        if None in teclas or not teclas:
            return None
        if Key.cmd in teclas and set(teclas) & {"r", "x"}:
            return None  # Executar e menu de administrador
        return teclas

    @staticmethod
    def arriscado(teclas: tuple) -> bool:
        return bool(_ARRISCADAS & {t for t in teclas if not isinstance(t, str)})

    def apertar(self, teclas: tuple):
        *segurar, ultima = teclas
        with self.teclado.pressed(*segurar):
            self.teclado.tap(ultima)
