"""Máquina de modos.

Inativo --palma 1 s--> Mídia (5 s, renovados a cada gesto)
Mídia   --indicador 0,5 s--> Mouse (até sair: punho 1 s ou 10 s sem mão)
"""
from __future__ import annotations

from dataclasses import dataclass

from . import som
from .classificacao import dois_dedos, gesto_app, hang_loose, palma_pelos_dedos
from .detector import Mao
from .midia import ACOES, ACOES_VOLUME, ControleMidia
from .mouse import ControleMouse

NOMES_MODOS = {"inativo": "Inativo", "midia": "Mídia", "mouse": "Mouse", "desligado": "Desligado"}

# Gesto do MediaPipe -> nome usado nas configurações de ações
GESTOS_MIDIA = {
    "Closed_Fist": "punho",
    "Thumb_Up": "joinha_cima",
    "Thumb_Down": "joinha_baixo",
    "Victory": "v",
    "ILoveYou": "eu_te_amo",
}
NOMES_GESTOS_MIDIA = {
    "punho": "Punho", "joinha_cima": "Joinha para cima", "joinha_baixo": "Joinha para baixo",
    "v": "V", "eu_te_amo": "Eu te amo",
    "hang_loose": "Hang loose (polegar + mínimo)", "deslizar": "Palma deslizando para o lado",
}


@dataclass
class Status:
    modo: str
    gesto: str
    acao: str

    @property
    def nome_modo(self) -> str:
        return NOMES_MODOS.get(self.modo, self.modo)


def _chave(mao: Mao, cfg: dict) -> str | None:
    """Gesto "segurável" usado para trocar de modo."""
    if mao.gesto == "Closed_Fist" and mao.confianca >= 0.7:
        return "punho"  # o punho também aproxima polegar e indicador; o MediaPipe decide
    if min(mao.pinca_indicador, mao.pinca_medio) < cfg["pinca_abre"]:
        return None  # mão em pinça não conta como palma ou indicador
    if dois_dedos(mao, cfg["pinca_abre"]):
        return "dois_dedos"
    forte = mao.confianca >= 0.6
    if (mao.gesto == "Open_Palm" and forte) or palma_pelos_dedos(mao):
        return "palma"
    if (mao.gesto == "Pointing_Up" and forte) or gesto_app(mao) == "Indicador levantado":
        return "indicador"
    return None


class Motor:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.modo = "inativo"
        self.mouse = ControleMouse(cfg)
        self.midia = ControleMidia(cfg["passo_volume"], cfg["programa"])
        self._chave: str | None = None
        self._desde = 0.0
        self._ultima_mao = 0.0
        self._zerar_midia()

    def _zerar_midia(self):
        self._midia_ate = 0.0
        self._m_nome: str | None = None
        self._m_desde = 0.0
        self._m_visto = 0.0
        self._m_disparado = False
        self._ultimo_cmd = -10.0
        self._prox_volume = 0.0
        self._fino: tuple[float, float] | None = None  # (y inicial, volume inicial)
        self._fino_desde: float | None = None
        self._ultima_acao_midia = ""
        self._trilha: list[tuple[float, float]] = []  # (t, x) da palma, para o deslizar

    @property
    def fps_alvo(self) -> int:
        return {"mouse": self.cfg["fps_mouse"], "midia": self.cfg["fps_midia"]}.get(self.modo, self.cfg["fps_inativo"])

    def aplicar_config(self):
        self.mouse.aplicar_config()
        self.midia.passo_volume = self.cfg["passo_volume"]
        self.midia.programa = self.cfg["programa"]

    # --- trocas de modo ---------------------------------------------------
    def _som(self, nome):
        if self.cfg["som"]:
            som.tocar(nome)

    def entrar_midia(self, t: float):
        self.modo = "midia"
        self._zerar_midia()
        self._midia_ate = t + self.cfg["duracao_midia_s"]
        self._som("midia")

    def entrar_mouse(self, t: float):
        self.modo = "mouse"
        self._ultima_mao = t
        self.mouse.ligar()
        self._som("mouse")

    def sair(self):
        if self.modo == "mouse":
            self.mouse.desligar()
        if self.modo != "inativo":
            self._som("sair")
        self.modo = "inativo"

    def sair_mouse(self):
        self.sair()

    def desligar(self):
        """Ctrl+Alt+G ou fechar: solta tudo na hora, sem som."""
        self.mouse.desligar()
        self.modo = "inativo"

    def _segurado(self, chave: str | None, t: float) -> float:
        if chave != self._chave:
            self._chave, self._desde = chave, t
        return t - self._desde

    # --- passo principal --------------------------------------------------
    def passo(self, mao: Mao | None, t: float) -> Status:
        if mao is None:
            self._segurado(None, t)
            self._fino = self._fino_desde = None
            if self.modo == "mouse":
                self.mouse.soltar_botoes()
                self.mouse.batida()
                restante = self.cfg["tempo_sem_mao_s"] - (t - self._ultima_mao)
                if restante <= 0:
                    self.sair()
                    return Status(self.modo, "Sem mão", "Saiu do modo Mouse (sem mão)")
                return Status(self.modo, "Sem mão", f"Sem mão: sai em {restante:.0f} s")
            if self.modo == "midia":
                return self._tempo_midia(t, "Sem mão", self._ultima_acao_midia)
            return Status(self.modo, "Sem mão", "")

        self._ultima_mao = t
        rotulo = gesto_app(mao)
        chave = _chave(mao, self.cfg)
        segurado = self._segurado(chave, t)
        if self.modo == "mouse":
            return self._passo_mouse(mao, t, rotulo, chave, segurado)
        if self.modo == "midia":
            return self._passo_midia(mao, t, rotulo, chave, segurado)

        espera = self.cfg["tempo_ativar_midia_s"]
        if chave == "palma":
            if segurado >= espera:
                self.entrar_midia(t)
                return Status(self.modo, rotulo, "Modo Mídia ativado")
            return Status(self.modo, rotulo, f"Palma: ativa Mídia em {espera - segurado:.1f} s")
        return Status(self.modo, rotulo, "")

    # --- Mídia --------------------------------------------------------------
    def _tempo_midia(self, t: float, rotulo: str, acao: str) -> Status:
        restante = self._midia_ate - t
        if restante <= 0:
            self.sair()
            return Status(self.modo, rotulo, "Modo Mídia encerrado")
        return Status(self.modo, rotulo, acao or f"Faça um gesto ({restante:.0f} s)")

    def _renovar(self, t: float):
        self._midia_ate = t + self.cfg["duracao_midia_s"]

    def _passo_midia(self, mao: Mao, t: float, rotulo: str, chave: str | None, segurado: float) -> Status:
        c = self.cfg
        # Indicador levantado 0,5 s: modo Mouse
        if chave == "indicador":
            espera = c["tempo_entrar_mouse_s"]
            self._renovar(t)
            if segurado >= espera:
                self.entrar_mouse(t)
                return Status(self.modo, rotulo, "Modo Mouse ativado")
            return Status(self.modo, rotulo, f"Indicador: entra no Mouse em {espera - segurado:.1f} s")

        # Pinça: ajuste fino do volume subindo/descendo a mão
        punho = mao.gesto == "Closed_Fist" and mao.confianca >= c["confianca_midia"]
        y = mao.pontos[4][1]
        if self._fino is None:
            if mao.pinca_indicador < c["pinca_fecha"] and not punho:
                self._fino_desde = self._fino_desde or t
                if t - self._fino_desde >= c["estavel_midia_s"]:
                    self._fino = (y, self.midia.volume())
                    self._renovar(t)
                    return Status(self.modo, "Pinça", f"Volume {self._fino[1]:.0%}: suba ou desça a mão")
                return Status(self.modo, "Pinça", "Pinça...")
            self._fino_desde = None
        else:
            if mao.pinca_indicador > c["pinca_abre"]:
                self._fino = self._fino_desde = None
            else:
                y0, v0 = self._fino
                v = self.midia.definir_volume(v0 + (y0 - y) / mao.tamanho * c["volume_por_mao"])
                self._renovar(t)
                self._ultima_acao_midia = f"Volume {v:.0%}"
                return Status(self.modo, "Pinça", self._ultima_acao_midia)

        if chave == "palma":
            self._renovar(t)
            deslizou = self._deslizar(mao, t)
            if deslizou:
                return self._tempo_midia(t, "Palma deslizando", deslizou)
        else:
            self._trilha = []

        # Gestos de comando: confiança mínima, estáveis por 0,4 s, 1 s entre comandos
        nome = GESTOS_MIDIA.get(mao.gesto) if mao.confianca >= c["confianca_midia"] else None
        if nome in (None, "eu_te_amo") and hang_loose(mao):
            nome = "hang_loose"
        if nome is None and self._m_nome and t - self._m_visto < 0.12:
            nome = self._m_nome  # tolera um quadro ruim
        if nome != self._m_nome:
            self._m_nome, self._m_desde, self._m_disparado = nome, t, False
        if nome:
            self._m_visto = t
            acao = c["acoes_midia"].get(nome, "nenhuma")
            gesto_txt = NOMES_GESTOS_MIDIA[nome]
            if acao != "nenhuma" and t - self._m_desde >= c["estavel_midia_s"]:
                if acao in ACOES_VOLUME:
                    if t >= self._prox_volume:  # volume repete enquanto segurar
                        self._ultima_acao_midia = self.midia.executar(acao)
                        self._prox_volume = t + c["repeticao_volume_s"]
                        self._renovar(t)
                elif not self._m_disparado and t - self._ultimo_cmd >= c["intervalo_midia_s"]:
                    self._ultima_acao_midia = self.midia.executar(acao)
                    self._m_disparado, self._ultimo_cmd = True, t
                    self._renovar(t)
                return self._tempo_midia(t, gesto_txt, self._ultima_acao_midia)
            if acao != "nenhuma":
                return self._tempo_midia(t, gesto_txt, f"{ACOES[acao]}...")
        return self._tempo_midia(t, rotulo, self._ultima_acao_midia)

    def _deslizar(self, mao: Mao, t: float) -> str | None:
        """Palma aberta andando de lado rápido: dispara a ação "deslizar"."""
        c = self.cfg
        x = mao.pontos[9][0]
        self._trilha = [(ti, xi) for ti, xi in self._trilha if t - ti <= c["deslizar_tempo_s"]] + [(t, x)]
        if abs(x - self._trilha[0][1]) < c["deslizar_distancia"]:
            return None
        self._trilha = []
        acao = c["acoes_midia"].get("deslizar", "nenhuma")
        if acao == "nenhuma" or t - self._ultimo_cmd < c["intervalo_midia_s"]:
            return None
        self._ultimo_cmd = t
        self._ultima_acao_midia = self.midia.executar(acao)
        return self._ultima_acao_midia

    # --- Mouse --------------------------------------------------------------
    def _passo_mouse(self, mao: Mao, t: float, rotulo: str, chave: str | None, segurado: float) -> Status:
        if chave == "punho" and not self.mouse.pinca_ativa:
            espera = self.cfg["tempo_sair_punho_s"]
            if segurado >= espera:
                self.sair()
                return Status(self.modo, rotulo, "Saiu do modo Mouse")
            acao = self.mouse.atualizar(mao, t, congelar=f"Punho: sai em {espera - segurado:.1f} s", pincas=False)
            return Status(self.modo, rotulo, acao)
        if chave == "dois_dedos" and segurado >= 0.1:
            return Status(self.modo, rotulo, self.mouse.rolar(mao, t))
        if chave == "dois_dedos":
            return Status(self.modo, rotulo, self.mouse.atualizar(mao, t, congelar="Rolagem..."))
        congelar = "Descansando (palma aberta)" if chave == "palma" else None
        return Status(self.modo, rotulo, self.mouse.atualizar(mao, t, congelar))
