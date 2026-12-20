"""Serviço em segundo plano: lê a câmera, reconhece a mão e aciona o motor."""
from __future__ import annotations

import logging
import threading
import time

import cv2

from . import visual
from .calibracao import Calibracao
from .detector import Camera, Detector
from .motor import Motor, Status
from .mouse import ponto_cursor

log = logging.getLogger("gestos")


class Servico(threading.Thread):
    def __init__(self, cfg: dict, aviso, ao_mudar_modo=None):
        super().__init__(name="servico-camera", daemon=True)
        self.cfg = cfg
        self.aviso = aviso
        self.ao_mudar_modo = ao_mudar_modo or (lambda modo: None)
        self.motor = Motor(cfg)
        self.ligado = threading.Event()
        self.ligado.set()
        self.mostrar_teste = False
        self.calibracao: Calibracao | None = None
        self._parar = threading.Event()
        self._recarregar = False
        self._modo_anterior = None
        self._teste_aberto = False

    # --- comandos (chamados de outras threads) ----------------------------
    def desligar_emergencia(self):
        """Ctrl+Alt+G: solta o mouse já, e a câmera fecha no próximo ciclo."""
        self.motor.desligar()
        self.calibracao = None
        self.ligado.clear()
        self.aviso.mostrar("desligado", "Desligado", "", "Ctrl+Alt+G ou bandeja para ligar")
        self._avisar_modo("desligado")

    def ligar(self):
        self.ligado.set()
        self.aviso.mostrar("inativo", "Inativo", "", "Controle por gestos ligado")
        self._avisar_modo("inativo")

    def alternar(self):
        self.desligar_emergencia() if self.ligado.is_set() else self.ligar()

    def recarregar_config(self):
        self._recarregar = True

    def iniciar_calibracao(self) -> Calibracao:
        self.motor.desligar()
        self.calibracao = Calibracao(ponto_cursor(self.cfg))
        if not self.ligado.is_set():
            self.ligar()
        return self.calibracao

    def parar(self):
        self._parar.set()
        self.motor.desligar()

    # --- laço principal ---------------------------------------------------
    def _avisar_modo(self, modo):
        if modo != self._modo_anterior:
            self._modo_anterior = modo
            try:
                self.ao_mudar_modo(modo)
            except Exception:
                log.exception("erro ao atualizar a bandeja")

    def run(self):
        detector = None
        camera = None
        medidas = []
        while not self._parar.is_set():
            try:
                if detector is None:
                    detector = Detector(self.cfg["tamanho_minimo_mao"])
                if self._recarregar:
                    self._recarregar = False
                    detector.tamanho_minimo_mao = self.cfg["tamanho_minimo_mao"]
                    self.motor.aplicar_config()
                    if camera and camera.indice != self.cfg["camera"]:
                        camera.fechar()
                        camera = None

                if not self.ligado.is_set():
                    if camera:
                        camera.fechar()
                        camera = None
                    self._janela_teste(visual.tela_mensagem(
                        "Desligado", "Ligue pela bandeja ou com Ctrl+Alt+G."))
                    self._parar.wait(0.1)
                    continue

                if camera is None:
                    try:
                        camera = Camera(self.cfg["camera"])
                    except RuntimeError:
                        self.aviso.mostrar("desligado", "Sem câmera", "", "Tentando de novo...")
                        self._janela_teste(visual.tela_mensagem(
                            "Câmera indisponível", "Verifique se outro programa está usando a câmera."))
                        self._parar.wait(3)
                        continue

                calib = self.calibracao
                fps_alvo = 30 if calib else self.motor.fps_alvo
                quadro = camera.ler(fps_alvo)
                if quadro is None:
                    self.motor.desligar()
                    camera.fechar()
                    camera = None
                    continue
                t0 = time.perf_counter()
                res = detector.processar(quadro)
                agora = time.monotonic()
                if calib:
                    fase, restante = calib.passo(res.mao, agora)
                    st = Status("calibrando", "Calibração", f"{fase} ({restante:.0f} s)")
                    self.aviso.mostrar("midia", "Calibração", "", f"{fase} ({restante:.0f} s)")
                    if calib.terminou:
                        self.calibracao = None
                else:
                    st = self.motor.passo(res.mao, agora)
                    self.aviso.mostrar(st.modo, st.nome_modo, st.gesto, st.acao)
                self._avisar_modo(self.motor.modo)

                if self.mostrar_teste:
                    medidas.append(time.perf_counter())
                    medidas = medidas[-30:]
                    fps = (len(medidas) - 1) / (medidas[-1] - medidas[0]) if len(medidas) > 1 else 0
                    ms = (time.perf_counter() - t0) * 1000
                    self._janela_teste(visual.compor(quadro, res, st, self.cfg, fps, ms, fps_alvo))
                else:
                    self._janela_teste(None)
            except Exception:
                log.exception("erro no serviço da câmera")
                self.motor.desligar()  # nunca deixa botão apertado
                if camera:
                    camera.fechar()
                    camera = None
                self._parar.wait(2)

        self.motor.desligar()
        if camera:
            camera.fechar()
        if detector:
            detector.fechar()
        self._janela_teste(None)

    def _janela_teste(self, imagem):
        """Mostra/fecha a janela de teste (tudo nesta thread, como o OpenCV exige)."""
        if imagem is None or not self.mostrar_teste or self._parar.is_set():
            if self._teste_aberto:
                self._teste_aberto = False
                try:  # fechada no X a janela já não existe
                    cv2.destroyWindow(visual.JANELA)
                    cv2.waitKey(1)
                except cv2.error:
                    pass
            return
        if not self._teste_aberto:
            cv2.namedWindow(visual.JANELA, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(visual.JANELA, 800, 600)
            self._teste_aberto = True
        cv2.imshow(visual.JANELA, imagem)
        tecla = cv2.waitKey(1) & 0xFF
        if tecla in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(visual.JANELA, cv2.WND_PROP_VISIBLE) < 1:
            self.mostrar_teste = False
            self._janela_teste(None)
        elif tecla in (ord("m"), ord("M")):
            if self.motor.modo == "mouse":
                self.motor.sair()
            else:
                self.motor.entrar_mouse(time.monotonic())
