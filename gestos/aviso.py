"""Aviso discreto no canto da tela: modo, gesto e ação atual.

Janela sem borda, sempre por cima, semitransparente, que não recebe clique
nem foco. Roda o Tk numa thread própria; os outros só chamam mostrar().
"""
from __future__ import annotations

import ctypes
import queue
import threading
import time
import tkinter as tk

_user32 = ctypes.windll.user32
CORES = {"inativo": "#9aa0a6", "midia": "#f4b400", "mouse": "#34a853", "desligado": "#ea4335", "voz": "#4285f4"}


class _Rect(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]


class Aviso:
    def __init__(self, sumir_inativo_s: float = 2.5, tamanho: float = 1.6):
        self.tamanho = tamanho
        self._fila: queue.Queue = queue.Queue()
        self._ultimo = None
        self._voz_ate = 0.0
        self.ao_fechar: list = []  # limpezas que precisam rodar na thread do Tk
        self._sumir_ms = int(sumir_inativo_s * 1000)
        self._pronto = threading.Event()
        self.root: tk.Tk | None = None
        self._thread = threading.Thread(target=self._rodar, daemon=True)

    # --- API usada pelas outras threads ----------------------------------
    def iniciar(self):
        self._thread.start()
        self._pronto.wait(3)

    def mostrar(self, modo: str, nome_modo: str, gesto: str, acao: str):
        if time.monotonic() < self._voz_ate and modo != "desligado":
            return  # deixa o aviso da voz aparecer por alguns segundos
        dado = (modo, nome_modo, gesto, acao)
        if dado != self._ultimo:
            self._ultimo = dado
            self._fila.put(dado)

    def mostrar_voz(self, frase: str, acao: str, segundos: float = 3.0):
        self._voz_ate = time.monotonic() + segundos
        self._ultimo = dado = ("voz", "Voz", frase, acao)
        self._fila.put(dado)

    def chamar(self, funcao):
        """Roda funcao() na thread do Tk (para abrir outras janelas, na Etapa 5)."""
        self._fila.put(funcao)

    def fechar(self):
        self._fila.put(None)

    # --- thread do Tk -----------------------------------------------------
    def _rodar(self):
        self.root = root = tk.Tk()
        # Fica sempre "aberta" e some com transparência total: mostrar/esconder
        # assim nunca rouba o foco da janela em que você está.
        root.attributes("-alpha", 0.0)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg="#202124")
        self._dpi = _user32.GetDpiForSystem() / 96 if hasattr(_user32, "GetDpiForSystem") else 1.0
        self._quadro = quadro = tk.Frame(root, bg="#202124")
        quadro.pack()
        linha = tk.Frame(quadro, bg="#202124")
        linha.pack(anchor="w")
        self._ponto = tk.Label(linha, text="●", bg="#202124", fg=CORES["inativo"])
        self._ponto.pack(side="left")
        self._modo = tk.Label(linha, text="", bg="#202124", fg="#e8eaed")
        self._modo.pack(side="left")
        self._detalhe = tk.Label(quadro, text="", bg="#202124", fg="#bdc1c6", justify="left")
        self._detalhe.pack(anchor="w")
        self._aplicar_tamanho()
        root.update_idletasks()
        self._estilo_sem_clique()
        root.attributes("-alpha", 0.0)
        self._id_sumir = None
        self._pronto.set()
        root.after(50, self._ler_fila)
        root.mainloop()
        # Os objetos do Tk precisam morrer nesta thread (senão o Tcl reclama ao sair)
        self.root = self._ponto = self._modo = self._detalhe = self._quadro = None
        for limpar in self.ao_fechar:
            limpar()
        del root, quadro, linha
        import gc
        gc.collect()

    def definir_tamanho(self, tamanho: float):
        """Muda o tamanho do aviso (1,0 = pequeno; padrão 1,6)."""
        self.tamanho = tamanho
        self.chamar(self._aplicar_tamanho)

    def _aplicar_tamanho(self):
        e = self._escala = self._dpi * self.tamanho
        self._quadro.configure(padx=int(14 * e), pady=int(9 * e))
        self._ponto.configure(font=("Segoe UI", -int(14 * e)))
        self._modo.configure(font=("Segoe UI Semibold", -int(15 * e)))
        self._modo.pack_configure(padx=(int(5 * e), 0))
        self._detalhe.configure(font=("Segoe UI", -int(13 * e)))
        if self._ultimo and self.root.attributes("-alpha") > 0:
            self._posicionar()

    def _estilo_sem_clique(self):
        self._hwnd = hwnd = _user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        GWL_EXSTYLE = -20
        estilo = _user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        estilo |= 0x80000 | 0x20 | 0x80 | 0x08000000  # layered, transparente ao clique, toolwindow, sem foco
        _user32.SetWindowLongW(hwnd, GWL_EXSTYLE, estilo)

    def _posicionar(self):
        r = _Rect()
        _user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)  # área de trabalho (sem a barra)
        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        m = int(16 * self._escala)
        self.root.geometry(f"+{r.r - w - m}+{r.b - h - m}")

    def _ler_fila(self):
        try:
            while True:
                item = self._fila.get_nowait()
                if item is None:
                    self.root.destroy()
                    return
                if callable(item):
                    item()
                    continue
                self._aplicar(*item)
        except queue.Empty:
            pass
        self.root.after(50, self._ler_fila)

    def _aplicar(self, modo, nome_modo, gesto, acao):
        self._ponto.configure(fg=CORES.get(modo, "#9aa0a6"))
        self._modo.configure(text=f"Modo {nome_modo}")
        detalhe = " · ".join(p for p in (gesto if gesto not in ("Sem mão", "Nenhum") else "", acao) if p)
        self._detalhe.configure(text=detalhe or " ")
        if self._id_sumir:
            self.root.after_cancel(self._id_sumir)
            self._id_sumir = None
        if modo == "voz":  # some sozinho mesmo se a câmera estiver desligada
            espera = max(0.0, self._voz_ate - time.monotonic()) + 0.5
            self._id_sumir = self.root.after(int(espera * 1000), lambda: self.root.attributes("-alpha", 0.0))
        if modo == "inativo" and not acao:
            self._id_sumir = self.root.after(self._sumir_ms, lambda: self.root.attributes("-alpha", 0.0))
            return
        self._posicionar()
        self.root.attributes("-alpha", 0.88)
        # traz para cima sem ativar (HWND_TOPMOST, SWP_NOMOVE|NOSIZE|NOACTIVATE)
        _user32.SetWindowPos(self._hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)
