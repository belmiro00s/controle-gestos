"""Modo Mouse: o cursor segue o indicador (imagem espelhada).

Precisão: segue a base do indicador (estável durante a pinça), filtro One
Euro, trava de parada com zona morta, área central da câmera mapeada para
todos os monitores, cursor congelado quando a pinça começa a fechar e
devolvido ao ponto onde estava um instante antes.

Ações:
- Pinça polegar + indicador: aperta o botão esquerdo ao fechar e solta ao
  abrir (clique). Duas seguidas: clique duplo. Mantida por mais de 0,4 s, o
  cursor volta a andar com o botão apertado (arrastar); abrir solta.
- Pinça polegar + médio: botão direito.
- Indicador e médio levantados, subindo ou descendo: rolagem.

Segurança: mexer no mouse físico pausa o controle e solta os botões; um
vigia interno solta os botões se o processamento parar.
"""
from __future__ import annotations

import atexit
import ctypes
from collections import deque
import math
import threading
import time

from pynput import mouse

from . import sistema
from .detector import INDICADOR_BASE, INDICADOR_PONTA, MEDIO_PONTA, Mao
from .filtro import OneEuro


def ponto_cursor(cfg: dict) -> int:
    """Ponto da mão que o cursor segue. A base do indicador quase não se mexe
    quando os dedos fazem a pinça, então o clique não escapa do alvo."""
    return INDICADOR_PONTA if cfg.get("ponto_cursor") == "ponta" else INDICADOR_BASE

_user32 = ctypes.windll.user32
ESQ, DIR = mouse.Button.left, mouse.Button.right


class _Ponto(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def posicao_cursor() -> tuple[int, int]:
    p = _Ponto()
    _user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


class ControleMouse:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.botoes = mouse.Controller()
        self._ouvinte: mouse.Listener | None = None
        self._trava = threading.Lock()
        self._apertados: set = set()
        self._batimento = time.monotonic()
        self._vigia_ativo = False
        self._ultimo_enviado: tuple[int, int] | None = None
        self._pausa_ate = 0.0
        self.aplicar_config()
        self._zerar_estado()
        atexit.register(self.soltar_botoes)

    # --- ciclo de vida ----------------------------------------------------
    def aplicar_config(self):
        c = self.cfg
        self.fx = OneEuro(c["suavizacao"], c["resposta"])
        self.fy = OneEuro(c["suavizacao"], c["resposta"])
        self.frol = OneEuro(1.5, 0.5)

    def _zerar_estado(self):
        self.fx.reiniciar()
        self.fy.reiniciar()
        self.frol.reiniciar()
        self._reancorar = True
        self._pinca_ant: tuple[float, float] | None = None
        self._congelado_desde: float | None = None
        self._segurar_ate = 0.0
        self._esq_desde: float | None = None   # pinça do indicador fechada desde
        self._arrastando = False
        self._dir_fechada = False
        self._dir_quadros = 0
        self._ultimo_clique: tuple[float, int, int] | None = None
        self._rolar_y: float | None = None
        self._rolar_acum = 0.0
        self._travado_em: tuple[int, int] | None = None
        self._ancora_cam = (0.0, 0.0)
        self._offset = (0.0, 0.0)
        self._limites = (0, 0, 0, 0)  # bordas da área do cursor; atualizado em _para_tela
        self._janela_cam: deque = deque()
        self._historico: deque = deque(maxlen=40)

    def ligar(self):
        self._zerar_estado()
        self._batimento = time.monotonic()
        if self._ouvinte is None:
            self._ouvinte = mouse.Listener(on_move=self._fisico_mover,
                                           on_click=self._fisico_outro,
                                           on_scroll=self._fisico_outro)
            self._ouvinte.daemon = True
            self._ouvinte.start()
        if not self._vigia_ativo:
            self._vigia_ativo = True
            threading.Thread(target=self._vigiar, daemon=True).start()

    def desligar(self):
        self.soltar_botoes()
        self._vigia_ativo = False
        if self._ouvinte is not None:
            self._ouvinte.stop()
            self._ouvinte = None

    # --- botões -----------------------------------------------------------
    def _apertar(self, botao):
        with self._trava:
            if botao not in self._apertados:
                self.botoes.press(botao)
                self._apertados.add(botao)

    def _soltar(self, botao):
        with self._trava:
            if botao in self._apertados:
                self._apertados.discard(botao)
                self.botoes.release(botao)

    def soltar_botoes(self):
        """Solta tudo o que o app estiver segurando. Pode ser chamada de qualquer thread."""
        with self._trava:
            for b in list(self._apertados):
                try:
                    self.botoes.release(b)
                except Exception:
                    pass
            self._apertados.clear()
        self._esq_desde = None
        self._arrastando = False

    @property
    def arrastando(self) -> bool:
        return self._arrastando

    def _vigiar(self):
        """Se nenhum quadro for processado por 1 s (app travado), solta os botões."""
        while self._vigia_ativo:
            time.sleep(0.2)
            if self._apertados and time.monotonic() - self._batimento > 1.0:
                self.soltar_botoes()

    # --- mouse físico tem prioridade -------------------------------------
    def _fisico_mover(self, x, y, injetado=False):
        if injetado:
            return
        u = self._ultimo_enviado
        if u and abs(x - u[0]) <= 3 and abs(y - u[1]) <= 3:
            return  # é o próprio movimento do app
        self._pausar()

    def _fisico_outro(self, *args):
        if not (args and args[-1] is True):  # último argumento = injetado
            self._pausar()

    def _pausar(self):
        self._pausa_ate = time.monotonic() + self.cfg["pausa_mouse_fisico_s"]
        self.soltar_botoes()

    @property
    def pausado(self) -> bool:
        return time.monotonic() < self._pausa_ate

    # --- mapeamento -------------------------------------------------------
    def _para_tela(self, x: float, y: float) -> tuple[float, float]:
        r, s = self.cfg["regiao"], max(0.3, float(self.cfg["sensibilidade"]))
        cx, cy = (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2
        mx, my = (r["x1"] - r["x0"]) / 2 / s, (r["y1"] - r["y0"]) / 2 / s
        # Sem limitar a 0..1 aqui: quem limita é a borda da tela (ver atualizar).
        u = min(max((x - (cx - mx)) / (2 * mx), -0.5), 1.5)
        v = min(max((y - (cy - my)) / (2 * my), -0.5), 1.5)
        if self.cfg.get("so_monitor_principal"):
            esq, topo, larg, alt = 0, 0, _user32.GetSystemMetrics(0), _user32.GetSystemMetrics(1)
        else:
            esq, topo, larg, alt = sistema.tela_virtual()
        self._limites = (esq, topo, esq + larg - 1, topo + alt - 1)
        return esq + u * (larg - 1), topo + v * (alt - 1)

    def _pinca_fechando(self, r: float, t: float) -> bool:
        taxa = 0.0
        if self._pinca_ant:
            r0, t0 = self._pinca_ant
            taxa = (r - r0) / max(t - t0, 1e-3)
        self._pinca_ant = (r, t)
        limite = self.cfg["pinca_congela"]
        if self._congelado_desde is None:
            if r < limite or (r < limite + 0.2 and taxa < -1.5):
                self._congelado_desde = t
        elif r > limite + 0.08 and taxa > -0.5 and t - self._congelado_desde > 0.15:
            self._congelado_desde = None
        return self._congelado_desde is not None

    # --- pinças -----------------------------------------------------------
    def _pincas(self, mao: Mao, t: float) -> str | None:
        """Cliques e arraste. Devolve a ação, se houve uma."""
        fecha, abre = self.cfg["pinca_fecha"], self.cfg["pinca_abre"]
        pi, pm = mao.pinca_indicador, mao.pinca_medio

        # Polegar + indicador
        if self._esq_desde is None:
            if pi < fecha and pi <= pm and not self._dir_fechada:
                self._esq_desde = t
                janela = _user32.GetDoubleClickTime() / 1000.0
                uc = self._ultimo_clique
                duplo = uc and t - uc[0] < janela
                if duplo:  # mesmo ponto do 1º clique, para o Windows ver o duplo
                    _user32.SetCursorPos(uc[1], uc[2])
                self._apertar(ESQ)
                return "Clique duplo" if duplo else "Clique"
        elif pi > abre:
            self._soltar(ESQ)
            fim_arraste = self._arrastando
            self._esq_desde, self._arrastando = None, False
            self._segurar_ate = t + 0.25  # o dedo abrindo não arrasta o cursor
            if fim_arraste:
                self._ultimo_clique = None
                return "Soltou (fim do arraste)"
            self._ultimo_clique = (t, *posicao_cursor()) if self._ultimo_clique is None \
                or t - self._ultimo_clique[0] > _user32.GetDoubleClickTime() / 1000.0 else None
            return None
        elif not self._arrastando and t - self._esq_desde >= self.cfg["tempo_arrastar_s"]:
            self._arrastando = True
            self._reancorar = True
            return "Arrastando"

        # Polegar + médio (só com o indicador bem aberto)
        if not self._dir_fechada:
            if pm < fecha and pi > pm + 0.10 and self._esq_desde is None:
                self._dir_quadros += 1
                if self._dir_quadros >= 2:
                    self._dir_fechada, self._dir_quadros = True, 0
                    self.botoes.click(DIR)
                    return "Botão direito"
            else:
                self._dir_quadros = 0
        elif pm > abre:
            self._dir_fechada = False
            self._segurar_ate = t + 0.25
        return None

    # --- passo principal --------------------------------------------------
    def batida(self):
        self._batimento = time.monotonic()

    @property
    def pinca_ativa(self) -> bool:
        return self._esq_desde is not None or self._dir_fechada

    def atualizar(self, mao: Mao, t: float, congelar: str | None = None, pincas: bool = True) -> str:
        """Move o cursor e trata as pinças; devolve a descrição da ação atual."""
        self.batida()
        self._rolar_y = None
        x, y = mao.ponto_espelhado(ponto_cursor(self.cfg))
        alvo_x, alvo_y = self._para_tela(x, y)
        fx, fy = self.fx(alvo_x, t), self.fy(alvo_y, t)  # o filtro segue mesmo congelado
        self._registrar_cam(x, y, t)

        if self.pausado:
            self._reancorar = True
            self._pinca_ant = None
            self._dir_fechada = False
            self._travado_em = None
            return "Pausado: mouse físico em uso"

        # Primeiro vê se a pinça começou a fechar: se sim, o cursor volta para onde
        # estava um instante antes (o dedo indo para a pinça arrasta a mão junto),
        # e só depois o botão é apertado.
        estava_congelado = self._congelado_desde is not None
        fechando = self._pinca_fechando(min(mao.pinca_indicador, mao.pinca_medio), t)
        if fechando and not estava_congelado and not self._arrastando and pincas and not congelar:
            self._voltar_no_tempo(t)
        evento = self._pincas(mao, t) if pincas else None
        segurando = (self._esq_desde is not None and not self._arrastando) or self._dir_fechada \
            or t < self._segurar_ate
        if congelar or ((fechando or segurando) and not self._arrastando):
            self._reancorar = True
            self._travado_em = None
            return evento or congelar or ("Pinça" if segurando else "Cursor congelado (pinça fechando)")

        if self._reancorar:
            # Continua de onde o cursor está, em vez de pular para a posição da mão.
            cx, cy = posicao_cursor()
            self._offset = (cx - fx, cy - fy)
            self._reancorar = False
        dx, dy = self._aplicar_offset(fx, fy)

        acao = evento or ("Arrastando" if self._arrastando else "Movendo")
        parado = evento or ("Arrastando" if self._arrastando else "Parado")
        u = self._ultimo_enviado

        # Trava de parada, medida na imagem da câmera e em proporção ao tamanho da
        # mão: se o dedo ficou quase parado por 0,2 s, o cursor trava e só solta
        # quando a mão anda mais que a zona morta. Acaba com o tremor ao parar.
        raio = self.cfg["zona_morta"] * mao.tamanho
        recentes = list(self._janela_cam)[-3:]
        mx = sum(p[1] for p in recentes) / len(recentes)
        my = sum(p[2] for p in recentes) / len(recentes)
        if self._travado_em:
            ax, ay = self._ancora_cam
            if math.hypot(mx - ax, my - ay) <= raio:
                self._guardar(t)
                return parado
            # Destravou: continua do ponto travado, sem pular nem "correr atrás".
            tx, ty = self._travado_em
            self._travado_em = None
            self._offset = (tx - fx, ty - fy)
            dx, dy = sistema.limitar_aos_monitores(tx, ty)
        elif u and t - self._janela_cam[0][0] >= 0.2:
            cx = sum(p[1] for p in self._janela_cam) / len(self._janela_cam)
            cy = sum(p[2] for p in self._janela_cam) / len(self._janela_cam)
            if max(math.hypot(p[1] - cx, p[2] - cy) for p in self._janela_cam) < raio * 0.6:
                self._travado_em, self._ancora_cam = u, (cx, cy)
                self._guardar(t)
                return parado

        if u and math.hypot(dx - u[0], dy - u[1]) < 1:
            self._guardar(t)
            return parado
        self._mover(dx, dy, t)
        return acao

    # --- auxiliares de movimento ------------------------------------------------
    def _aplicar_offset(self, fx, fy) -> tuple[int, int]:
        """O cursor anda sempre exatamente o quanto a mão andou (nunca "corre
        atrás" depois de uma pausa). Ao empurrar o cursor contra a borda da tela,
        a diferença é ajustada, como levantar o mouse físico da mesa."""
        x, y = fx + self._offset[0], fy + self._offset[1]
        l, t, r, b = self._limites
        cx, cy = min(max(x, l), r), min(max(y, t), b)
        if (cx, cy) != (x, y):
            self._offset = (cx - fx, cy - fy)
        return sistema.limitar_aos_monitores(round(cx), round(cy))

    def _registrar_cam(self, x, y, t):
        """Guarda os últimos 0,25 s do ponto do dedo na imagem da câmera."""
        j = self._janela_cam
        j.append((t, x, y))
        while len(j) > 2 and t - j[1][0] >= 0.25:
            j.popleft()

    def _mover(self, x, y, t):
        self._ultimo_enviado = (x, y)
        _user32.SetCursorPos(x, y)
        self._guardar(t)

    def _guardar(self, t):
        if self._ultimo_enviado:
            self._historico.append((t, *self._ultimo_enviado))

    def _voltar_no_tempo(self, t):
        """Põe o cursor onde estava ~0,12 s atrás, se não for longe demais."""
        alvo = None
        for ts, x, y in reversed(self._historico):
            alvo = (x, y)
            if ts <= t - 0.12:
                break
        u = self._ultimo_enviado
        if alvo and u and alvo != u and math.hypot(alvo[0] - u[0], alvo[1] - u[1]) < 200:
            self._mover(alvo[0], alvo[1], t)

    def rolar(self, mao: Mao, t: float) -> str:
        """Indicador e médio levantados: a subida/descida da mão rola a página."""
        self.batida()
        self._soltar(ESQ)
        self._esq_desde, self._arrastando = None, False
        self._reancorar = True
        self._pinca_ant = None
        if self.pausado:
            return "Pausado: mouse físico em uso"
        y = (mao.pontos[INDICADOR_PONTA][1] + mao.pontos[MEDIO_PONTA][1]) / 2
        if self._rolar_y is None:
            self.frol.reiniciar()
        yf = self.frol(y, t)
        if self._rolar_y is None:
            self._rolar_y, self._rolar_acum = yf, 0.0
            return "Rolagem: mova a mão para cima ou para baixo"
        delta = (self._rolar_y - yf) / mao.tamanho  # >0 quando a mão sobe
        self._rolar_y = yf
        if abs(delta) < 0.01:
            return "Rolagem"
        sinal = -1 if self.cfg["rolagem_invertida"] else 1
        self._rolar_acum += delta * self.cfg["velocidade_rolagem"] * sinal
        passos = int(self._rolar_acum * 4) / 4  # em quartos de "dente" da roda
        if passos:
            self._rolar_acum -= passos
            self.botoes.scroll(0, passos)
        return "Rolando para cima" if delta * sinal > 0 else "Rolando para baixo"
