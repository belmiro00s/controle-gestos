"""Janelas de Configurações e de Calibração (Tk, na thread do aviso)."""
from __future__ import annotations

import copy
import os
import sys
import tkinter as tk
import winreg
from tkinter import filedialog, messagebox, ttk

from . import config
from .calibracao import DURACAO
from .midia import ACOES
from .motor import NOMES_GESTOS_MIDIA

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NOME_RUN = "ControleGestos"


# --- iniciar com o Windows ---------------------------------------------------
def _comando_inicio() -> str:
    pythonw = os.path.join(RAIZ, ".venv", "Scripts", "pythonw.exe")
    if not os.path.isfile(pythonw):
        pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pythonw}" "{os.path.join(RAIZ, "app.py")}"'


def inicia_com_windows() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHAVE_RUN) as k:
            winreg.QueryValueEx(k, _NOME_RUN)
            return True
    except OSError:
        return False


def definir_inicio_windows(ativo: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHAVE_RUN, 0, winreg.KEY_SET_VALUE) as k:
        if ativo:
            winreg.SetValueEx(k, _NOME_RUN, 0, winreg.REG_SZ, _comando_inicio())
        else:
            try:
                winreg.DeleteValue(k, _NOME_RUN)
            except OSError:
                pass


# --- Configurações -----------------------------------------------------------
MIC_PADRAO = "Padrão do Windows"


class JanelaConfig:
    aberta: "JanelaConfig | None" = None

    @classmethod
    def abrir(cls, root, cfg, servico):
        if cls.aberta and cls.aberta.win.winfo_exists():
            cls.aberta.win.deiconify()
            cls.aberta.win.lift()
            cls.aberta.win.focus_force()
            return
        cls.aberta = cls(root, cfg, servico)

    def __init__(self, root, cfg, servico):
        self.cfg, self.servico = cfg, servico
        self.win = w = tk.Toplevel(root)
        w.title("Controle por Gestos - Configurações")
        w.resizable(False, False)
        w.attributes("-topmost", True)
        self.vars: dict[str, tk.Variable] = {}
        nb = ttk.Notebook(w)
        nb.pack(fill="both", expand=True, padx=10, pady=10)

        geral = self._aba(nb, "Geral")
        self._spin(geral, "Câmera (número)", "camera", 0, 5)
        self._check(geral, "Tocar sons ao trocar de modo", "som")
        self._escala(geral, "Tamanho do aviso no canto da tela", "tamanho_aviso", 1.0, 3.0, 1)
        self._check(geral, "Mouse só no monitor principal", "so_monitor_principal")
        self.var_inicio = tk.BooleanVar(value=inicia_com_windows())
        ttk.Checkbutton(geral, text="Iniciar com o Windows", variable=self.var_inicio).pack(anchor="w", pady=3)
        self._escala(geral, "Ignorar mãos mais longe (tamanho mínimo da mão)", "tamanho_minimo_mao", 0.02, 0.25, 3)

        mouse = self._aba(nb, "Mouse")
        self._escala(mouse, "Sensibilidade (maior = menos movimento do braço)", "sensibilidade", 0.5, 2.5, 2)
        self._escala(mouse, "Suavização (menor = mais suave, maior = mais rápido)", "suavizacao", 0.2, 3.0, 2)
        self._escala(mouse, "Trava ao parar (maior = menos tremor, menor = mais fino)", "zona_morta", 0.0, 0.10, 3)
        self.var_ponta = tk.BooleanVar(value=cfg.get("ponto_cursor") == "ponta")
        ttk.Checkbutton(mouse, text="Seguir a ponta do dedo (mais preciso, porém treme mais no clique)",
                        variable=self.var_ponta).pack(anchor="w", pady=3)
        self._escala(mouse, "Tempo da pinça para arrastar (s)", "tempo_arrastar_s", 0.2, 1.0, 2)
        self._escala(mouse, "Velocidade da rolagem", "velocidade_rolagem", 2, 20, 1)
        self._check(mouse, "Inverter o sentido da rolagem", "rolagem_invertida")
        self._escala(mouse, "Pinça fecha abaixo de", "pinca_fecha", 0.10, 0.50, 2)
        self._escala(mouse, "Pinça abre acima de", "pinca_abre", 0.20, 0.70, 2)

        gestos = self._aba(nb, "Gestos de mídia")
        nomes_acoes = list(ACOES.values())
        self._acao_por_nome = {v: k for k, v in ACOES.items()}
        self.vars_acoes: dict[str, tk.StringVar] = {}
        grade = ttk.Frame(gestos)
        grade.pack(anchor="w", pady=(0, 8))
        for i, (chave, nome) in enumerate(NOMES_GESTOS_MIDIA.items()):
            ttk.Label(grade, text=nome).grid(row=i, column=0, sticky="w", padx=(0, 12), pady=3)
            var = tk.StringVar(value=ACOES.get(cfg["acoes_midia"].get(chave, "nenhuma"), "Nenhuma"))
            ttk.Combobox(grade, textvariable=var, values=nomes_acoes, state="readonly", width=18) \
                .grid(row=i, column=1, sticky="w", pady=3)
            self.vars_acoes[chave] = var
        prog = ttk.Frame(gestos)
        prog.pack(anchor="w", fill="x", pady=(0, 8))
        ttk.Label(prog, text="Programa a abrir").pack(side="left")
        v_prog = self.vars["programa"] = tk.StringVar(value=cfg.get("programa", ""))
        ttk.Entry(prog, textvariable=v_prog, width=34).pack(side="left", padx=8)

        def procurar():
            caminho = filedialog.askopenfilename(parent=self.win, title="Escolha o programa",
                                                 filetypes=[("Programas e atalhos", "*.exe *.lnk"), ("Todos", "*.*")])
            if caminho:
                v_prog.set(os.path.normpath(caminho))
        ttk.Button(prog, text="Procurar...", command=procurar).pack(side="left")
        ttk.Label(gestos, text="Pinça: ajuste fino do volume (fixo).  Palma: ativa/renova o modo Mídia.",
                  foreground="#666").pack(anchor="w", pady=(0, 6))
        self._escala(gestos, "Duração do modo Mídia (s)", "duracao_midia_s", 3, 15, 1)
        self._escala(gestos, "Passo do volume no joinha", "passo_volume", 0.01, 0.10, 2)
        self._escala(gestos, "Confiança mínima", "confianca_midia", 0.5, 0.95, 2)

        voz = self._aba(nb, "Voz")
        self._check(voz, "Controle por voz", "voz")
        linha = ttk.Frame(voz)
        linha.pack(anchor="w", pady=3)
        self._check(voz, "Assistente com IA local (entende frases livres; precisa do instalar_ia.bat)", "assistente")
        self._check(voz, "Responder em voz alta", "falar_respostas")
        self._escala(voz, "Volume da voz do assistente", "volume_fala", 0.1, 1.0, 1)
        ttk.Label(linha, text="Microfone").pack(side="left")
        try:
            from .voz import microfones
            nomes = list(microfones())
        except Exception:  # voz não instalada ou sem áudio
            nomes = []
        atual = cfg["microfone"]
        self.var_mic = tk.StringVar(value=atual or MIC_PADRAO)
        ttk.Combobox(linha, textvariable=self.var_mic, state="readonly", width=44,
                     values=[MIC_PADRAO] + nomes + ([atual] if atual and atual not in nomes else [])) \
            .pack(side="left", padx=8)
        ttk.Label(voz, foreground="#666", justify="left", text=(
            'Diga "computador" e o comando, tudo junto ou esperando o sinal:\n\n'
            "•  abre o navegador, vai para a calculadora\n"
            "•  fecha a janela, minimiza tudo, troca de janela\n"
            "•  pausa, próxima música, volume trinta, mudo\n"
            "•  copia, cola, desfaz, nova aba, enter\n"
            "•  clica, clique duplo, desce a página\n"
            "•  para de ouvir\n\n"
            "A lista completa está no README. O áudio não é gravado nem enviado.")).pack(anchor="w", pady=6)

        botoes = ttk.Frame(w)
        botoes.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(botoes, text="Restaurar padrões", command=self._padroes).pack(side="left")
        ttk.Button(botoes, text="Cancelar", command=w.destroy).pack(side="right")
        ttk.Button(botoes, text="Salvar", command=self._salvar).pack(side="right", padx=6)
        w.after(50, lambda: (w.lift(), w.focus_force()))

    def _aba(self, nb, titulo):
        f = ttk.Frame(nb, padding=12)
        nb.add(f, text=titulo)
        return f

    def _check(self, pai, texto, chave):
        v = self.vars[chave] = tk.BooleanVar(value=bool(self.cfg.get(chave, False)))
        ttk.Checkbutton(pai, text=texto, variable=v).pack(anchor="w", pady=3)

    def _spin(self, pai, texto, chave, de, ate):
        f = ttk.Frame(pai)
        f.pack(anchor="w", pady=3)
        ttk.Label(f, text=texto).pack(side="left")
        v = self.vars[chave] = tk.IntVar(value=int(self.cfg[chave]))
        ttk.Spinbox(f, from_=de, to=ate, textvariable=v, width=4).pack(side="left", padx=8)

    def _escala(self, pai, texto, chave, de, ate, casas):
        ttk.Label(pai, text=texto).pack(anchor="w", pady=(6, 0))
        f = ttk.Frame(pai)
        f.pack(anchor="w")
        v = self.vars[chave] = tk.DoubleVar(value=float(self.cfg[chave]))
        rot = ttk.Label(f, width=6)

        def mudou(*_):
            v.set(round(v.get(), casas))
            rot.configure(text=f"{v.get():.{casas}f}".replace(".", ","))
        ttk.Scale(f, from_=de, to=ate, variable=v, length=280, command=mudou).pack(side="left")
        rot.pack(side="left", padx=8)
        mudou()

    def _padroes(self):
        for chave, var in self.vars.items():
            var.set(config.PADRAO[chave])
        for chave, var in self.vars_acoes.items():
            var.set(ACOES[config.PADRAO["acoes_midia"].get(chave, "nenhuma")])
        self.var_ponta.set(config.PADRAO["ponto_cursor"] == "ponta")
        self.var_mic.set(MIC_PADRAO)

    def _salvar(self):
        for chave, var in self.vars.items():
            valor = var.get()
            self.cfg[chave] = int(valor) if isinstance(config.PADRAO[chave], int) and not isinstance(
                config.PADRAO[chave], bool) else valor
        if self.cfg["pinca_abre"] <= self.cfg["pinca_fecha"] + 0.05:
            self.cfg["pinca_abre"] = round(self.cfg["pinca_fecha"] + 0.1, 2)
        self.cfg["pinca_congela"] = round(self.cfg["pinca_abre"] + 0.03, 2)
        self.cfg["acoes_midia"] = {k: self._acao_por_nome[v.get()] for k, v in self.vars_acoes.items()}
        self.cfg["microfone"] = "" if self.var_mic.get() == MIC_PADRAO else self.var_mic.get()
        self.cfg["ponto_cursor"] = "ponta" if self.var_ponta.get() else "base"
        config.salvar(self.cfg)
        try:
            definir_inicio_windows(self.var_inicio.get())
        except OSError as e:
            messagebox.showwarning("Configurações", f"Não deu para mudar o início com o Windows:\n{e}", parent=self.win)
        self.servico.recarregar_config()
        self.servico.aviso.definir_tamanho(self.cfg["tamanho_aviso"])
        self.servico.aviso.mostrar("inativo", "Inativo", "", "Configurações salvas")
        self.win.destroy()


# --- Calibração ----------------------------------------------------------------
class JanelaCalibracao:
    aberta: "JanelaCalibracao | None" = None
    L, A = 400, 300

    @classmethod
    def abrir(cls, root, cfg, servico):
        if cls.aberta and cls.aberta.win.winfo_exists():
            cls.aberta.win.lift()
            return
        cls.aberta = cls(root, cfg, servico)

    def __init__(self, root, cfg, servico):
        self.cfg, self.servico, self.calib = cfg, servico, None
        self.win = w = tk.Toplevel(root)
        w.title("Controle por Gestos - Calibração")
        w.resizable(False, False)
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", self._fechar)
        f = ttk.Frame(w, padding=14)
        f.pack()
        self.titulo = ttk.Label(f, text="Calibração (30 s)", font=("Segoe UI Semibold", 13))
        self.titulo.pack(anchor="w")
        self.texto = ttk.Label(f, wraplength=self.L, justify="left", text=(
            "Sente-se como vai usar o app, com a mão a uma distância confortável da câmera.\n\n"
            "1. Por 18 s, mova o indicador por toda a área que você alcança sem esticar o braço.\n"
            "2. Por 6 s, deixe a mão aberta.\n"
            "3. Por 6 s, faça a pinça (polegar encostado no indicador).\n\n"
            "O mouse e a mídia ficam pausados durante a calibração."))
        self.texto.pack(anchor="w", pady=8)
        self.canvas = tk.Canvas(f, width=self.L, height=self.A, bg="#202124", highlightthickness=0)
        self.canvas.pack(pady=4)
        self.barra = ttk.Progressbar(f, length=self.L, maximum=DURACAO)
        self.barra.pack(pady=6)
        self.botoes = ttk.Frame(f)
        self.botoes.pack(fill="x")
        self.b1 = ttk.Button(self.botoes, text="Começar", command=self._comecar)
        self.b1.pack(side="right")
        self.b2 = ttk.Button(self.botoes, text="Cancelar", command=self._fechar)
        self.b2.pack(side="right", padx=6)
        self._desenhar_regiao(cfg["regiao"], "#5f6368")
        w.after(50, lambda: (w.lift(), w.focus_force()))

    def _desenhar_regiao(self, r, cor):
        self.canvas.create_rectangle(r["x0"] * self.L, r["y0"] * self.A, r["x1"] * self.L, r["y1"] * self.A,
                                     outline=cor, width=2, tags="regiao")

    def _comecar(self):
        self.b1.configure(state="disabled")
        self.calib = self.servico.iniciar_calibracao()
        self._atualizar()

    def _atualizar(self):
        if not self.win.winfo_exists() or self.calib is None:
            return
        c = self.calib
        self.texto.configure(text=c.fase, font=("Segoe UI", 12))
        self.barra["value"] = DURACAO - c.restante
        self.titulo.configure(text=f"Calibração: {c.restante:.0f} s")
        pontos, atual = c.copia_pontos()
        self.canvas.delete("ponto")
        for x, y in pontos[-400:]:
            self.canvas.create_oval(x * self.L - 1, y * self.A - 1, x * self.L + 1, y * self.A + 1,
                                    fill="#8ab4f8", outline="", tags="ponto")
        if atual:
            x, y = atual
            self.canvas.create_oval(x * self.L - 5, y * self.A - 5, x * self.L + 5, y * self.A + 5,
                                    fill="#f4b400", outline="", tags="ponto")
        if c.terminou:
            self._mostrar_resultado()
        else:
            self.win.after(100, self._atualizar)

    def _mostrar_resultado(self):
        self.novos, resumo = self.calib.resultado()
        self.titulo.configure(text="Calibração concluída")
        self.texto.configure(text="\n".join(resumo), font=("Segoe UI", 10))
        if "regiao" in self.novos:
            self._desenhar_regiao(self.novos["regiao"], "#34a853")
        self.b1.configure(text="Salvar", state="normal" if self.novos else "disabled", command=self._salvar)
        self.b2.configure(text="Descartar")

    def _salvar(self):
        self.cfg.update(copy.deepcopy(self.novos))
        config.salvar(self.cfg)
        self.servico.recarregar_config()
        self.win.destroy()

    def _fechar(self):
        if self.calib and not self.calib.terminou:
            self.calib.cancelar()
        self.win.destroy()
