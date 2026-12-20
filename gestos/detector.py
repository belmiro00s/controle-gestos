"""Câmera + MediaPipe Gesture Recognizer.

Nada é salvo nem enviado: cada quadro vive só na memória, durante o
processamento.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from .modelo import garantir_modelo

# Índices dos pontos da mão (MediaPipe)
PULSO, POLEGAR_PONTA, INDICADOR_BASE, INDICADOR_PONTA = 0, 4, 5, 8
MEDIO_BASE, MEDIO_PONTA, MINIMO_BASE = 9, 12, 17

CONEXOES = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),
]

NOMES_GESTOS = {
    "None": "Nenhum",
    "Closed_Fist": "Punho",
    "Open_Palm": "Palma aberta",
    "Pointing_Up": "Indicador levantado",
    "Thumb_Up": "Joinha para cima",
    "Thumb_Down": "Joinha para baixo",
    "Victory": "V",
    "ILoveYou": "Eu te amo",
}


@dataclass
class Mao:
    pontos: list            # [(x, y, z)] normalizados, imagem NÃO espelhada
    gesto: str              # categoria do MediaPipe (ex.: "Closed_Fist")
    confianca: float
    lado: str               # "Left"/"Right" segundo o MediaPipe
    tamanho: float          # pulso -> base do médio, em alturas de quadro
    pinca_indicador: float  # dist(polegar, indicador) / tamanho da mão
    pinca_medio: float      # dist(polegar, médio) / tamanho da mão
    dedos: dict = field(default_factory=dict)  # dedo -> levantado?

    @property
    def nome_gesto(self) -> str:
        return NOMES_GESTOS.get(self.gesto, self.gesto)

    def ponto_espelhado(self, i: int) -> tuple[float, float]:
        x, y, _ = self.pontos[i]
        return 1.0 - x, y


@dataclass
class Resultado:
    mao: Mao | None
    total_maos: int
    ignoradas_longe: int


class Detector:
    def __init__(self, tamanho_minimo_mao: float = 0.025):
        self.tamanho_minimo_mao = tamanho_minimo_mao
        with open(garantir_modelo(), "rb") as f:
            buffer = f.read()
        opcoes = vision.GestureRecognizerOptions(
            base_options=BaseOptions(model_asset_buffer=buffer),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,  # vê até duas para poder escolher e ignorar a outra
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._rec = vision.GestureRecognizer.create_from_options(opcoes)
        # Segundo reconhecedor para "zoom": roda num recorte da imagem em
        # resolução cheia quando a mão está longe demais para o quadro todo.
        self._rec_zoom = vision.GestureRecognizer.create_from_options(vision.GestureRecognizerOptions(
            base_options=BaseOptions(model_asset_buffer=buffer),
            running_mode=vision.RunningMode.IMAGE,
            num_hands=1,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
        ))
        self._zoom_centro: tuple[float, float] | None = None  # última mão vista no zoom
        self._zoom_visto = 0.0
        self._varredura = 0
        self._ultimo_ts = 0
        self._centro_anterior: tuple[float, float] | None = None
        self._aspecto = 4 / 3

    def fechar(self):
        self._rec.close()
        self._rec_zoom.close()

    # Recortes (x0, y0) de meia largura/altura varridos quando não há mão:
    # cobrem o quadro com sobreposição, começando pelo centro.
    _RECORTES = [(0.25, 0.25), (0.0, 0.25), (0.5, 0.25), (0.25, 0.0), (0.0, 0.0), (0.5, 0.0),
                 (0.25, 0.5), (0.0, 0.5), (0.5, 0.5)]

    def processar(self, quadro_bgr) -> Resultado:
        h, w = quadro_bgr.shape[:2]
        self._aspecto = w / h
        rgb = cv2.cvtColor(quadro_bgr, cv2.COLOR_BGR2RGB)
        pequeno = cv2.resize(rgb, (640, round(640 * h / w)), interpolation=cv2.INTER_AREA) if w > 640 else rgb
        ts = max(int(time.monotonic() * 1000), self._ultimo_ts + 1)
        self._ultimo_ts = ts
        res = self._rec.recognize_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=pequeno), ts)
        candidatas, longe = self._maos(res, 0.0, 0.0, 1.0, 1.0)
        total = len(res.hand_landmarks)

        if not candidatas:  # mão longe: tenta de novo num recorte ampliado
            agora = time.monotonic()
            if self._zoom_centro and agora - self._zoom_visto < 1.0:
                cx, cy = self._zoom_centro
                x0, y0 = min(max(cx - 0.25, 0.0), 0.5), min(max(cy - 0.25, 0.0), 0.5)
            else:
                x0, y0 = self._RECORTES[self._varredura % len(self._RECORTES)]
                self._varredura += 1
            px0, py0, pw, ph = int(x0 * w), int(y0 * h), w // 2, h // 2
            recorte = rgb[py0:py0 + ph, px0:px0 + pw].copy()
            rz = self._rec_zoom.recognize(mp.Image(image_format=mp.ImageFormat.SRGB, data=recorte))
            zc, zl = self._maos(rz, px0 / w, py0 / h, pw / w, ph / h)
            if zc:
                candidatas, longe = zc, 0
                total = max(total, len(rz.hand_landmarks))
                self._zoom_centro = (zc[0].pontos[MEDIO_BASE][0], zc[0].pontos[MEDIO_BASE][1])
                self._zoom_visto = agora
            else:
                longe += zl
        else:
            self._zoom_centro = None

        mao = self._escolher(candidatas)
        return Resultado(mao=mao, total_maos=total, ignoradas_longe=longe)

    def _maos(self, res, ox, oy, sx, sy) -> tuple[list[Mao], int]:
        """Converte o resultado do MediaPipe (de um recorte ox,oy,sx,sy) em Maos no quadro todo."""
        candidatas: list[Mao] = []
        longe = 0
        for i, pts in enumerate(res.hand_landmarks):
            pontos = [(ox + p.x * sx, oy + p.y * sy, p.z * sx) for p in pts]
            tamanho = self._dist(pontos, PULSO, MEDIO_BASE)
            if tamanho < self.tamanho_minimo_mao:
                longe += 1
                continue
            gesto, conf = "None", 0.0
            if i < len(res.gestures) and res.gestures[i]:
                gesto = res.gestures[i][0].category_name or "None"
                conf = res.gestures[i][0].score
            lado = res.handedness[i][0].category_name if i < len(res.handedness) and res.handedness[i] else "?"
            candidatas.append(Mao(
                pontos=pontos, gesto=gesto, confianca=conf, lado=lado, tamanho=tamanho,
                pinca_indicador=self._dist(pontos, POLEGAR_PONTA, INDICADOR_PONTA) / tamanho,
                pinca_medio=self._dist(pontos, POLEGAR_PONTA, MEDIO_PONTA) / tamanho,
                dedos=self._dedos(pontos),
            ))
        return candidatas, longe

    # --- auxiliares -------------------------------------------------------
    def _dist(self, pontos, a, b) -> float:
        (xa, ya, _), (xb, yb, _) = pontos[a], pontos[b]
        return math.hypot((xa - xb) * self._aspecto, ya - yb)

    def _dedos(self, p) -> dict:
        def levantado(pip, ponta):
            return self._dist(p, PULSO, ponta) > self._dist(p, PULSO, pip) * 1.12
        return {
            "polegar": self._dist(p, POLEGAR_PONTA, MINIMO_BASE) > self._dist(p, 3, MINIMO_BASE) * 1.05
                       and self._dist(p, POLEGAR_PONTA, INDICADOR_BASE) > self._dist(p, PULSO, MEDIO_BASE) * 0.35,
            "indicador": levantado(6, 8),
            "medio": levantado(10, 12),
            "anelar": levantado(14, 16),
            "minimo": levantado(18, 20),
        }

    def _escolher(self, maos: list[Mao]) -> Mao | None:
        """Segue uma só mão: a mais próxima da anterior; se não houver, a maior."""
        if not maos:
            self._centro_anterior = None
            return None
        def centro(m):
            return m.pontos[MEDIO_BASE][0], m.pontos[MEDIO_BASE][1]
        escolhida = None
        if self._centro_anterior and len(maos) > 1:
            cx, cy = self._centro_anterior
            perto = min(maos, key=lambda m: math.hypot(centro(m)[0] - cx, centro(m)[1] - cy))
            if math.hypot(centro(perto)[0] - cx, centro(perto)[1] - cy) < 0.25:
                escolhida = perto
        if escolhida is None:
            escolhida = max(maos, key=lambda m: m.tamanho)
        self._centro_anterior = centro(escolhida)
        return escolhida


class Camera:
    """Lê a webcam com pouca latência: descarta quadros entre os processados."""

    def __init__(self, indice: int = 0, largura: int = 1280, altura: int = 960):
        self.indice = indice
        self.cap = cv2.VideoCapture(indice, cv2.CAP_DSHOW)
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, largura)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, altura)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not self.cap.isOpened():
            self.cap.release()
            raise RuntimeError("Não foi possível abrir a câmera.")
        self._ultimo = 0.0

    def ler(self, fps_alvo: float):
        """Devolve um quadro no ritmo de fps_alvo, sem acumular atraso."""
        intervalo = 1.0 / fps_alvo
        while True:
            if not self.cap.grab():
                return None
            agora = time.perf_counter()
            if agora - self._ultimo >= intervalo * 0.95:
                self._ultimo = agora
                ok, quadro = self.cap.retrieve()
                return quadro if ok else None

    def fechar(self):
        self.cap.release()
