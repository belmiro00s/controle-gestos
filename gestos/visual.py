"""Desenho da janela de teste (imagem só na memória, nunca salva)."""
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .detector import CONEXOES

JANELA = "Controle por Gestos - Janela de teste"
_fontes: dict = {}
CORES_MODO = {"mouse": (120, 255, 140), "midia": (255, 210, 80), "calibrando": (120, 200, 255)}


def fonte(tam: int):
    if tam not in _fontes:
        try:
            _fontes[tam] = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", tam)
        except OSError:
            _fontes[tam] = ImageFont.load_default()
    return _fontes[tam]


def desenhar_mao(img, mao):
    h, w = img.shape[:2]
    pts = [(int(mao.ponto_espelhado(i)[0] * w), int(mao.ponto_espelhado(i)[1] * h)) for i in range(21)]
    for a, b in CONEXOES:
        cv2.line(img, pts[a], pts[b], (230, 230, 230), 2, cv2.LINE_AA)
    for i, p in enumerate(pts):
        cor = (0, 200, 255) if i in (4, 8, 12) else (80, 220, 80)
        cv2.circle(img, p, 5 if i in (4, 8, 12) else 3, cor, -1, cv2.LINE_AA)


def desenhar_textos(img, linhas):
    """Texto com acentos (o OpenCV não desenha ç/ã), sobre uma faixa escura."""
    altura = 16 + 26 * len(linhas)
    img[:altura] = (img[:altura] * 0.35).astype(np.uint8)
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(pil)
    y = 8
    for texto, tam, cor in linhas:
        d.text((12, y), texto, font=fonte(tam), fill=cor)
        y += 26
    return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


def desenhar_regiao(img, cfg):
    """Retângulo da área da câmera que cobre a tela inteira."""
    h, w = img.shape[:2]
    r, s = cfg["regiao"], max(0.3, float(cfg["sensibilidade"]))
    cx, cy = (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2
    mx, my = (r["x1"] - r["x0"]) / 2 / s, (r["y1"] - r["y0"]) / 2 / s
    cv2.rectangle(img, (int((cx - mx) * w), int((cy - my) * h)),
                  (int((cx + mx) * w), int((cy + my) * h)), (255, 180, 60), 1, cv2.LINE_AA)


def tela_mensagem(titulo: str, detalhe: str):
    img = np.zeros((480, 640, 3), np.uint8)
    return desenhar_textos(img, [(titulo, 22, (255, 200, 120)), (detalhe, 15, (170, 170, 170))])


def compor(quadro, res, st, cfg, fps, ms, fps_alvo):
    tela = cv2.flip(quadro, 1)
    desenhar_regiao(tela, cfg)
    linhas = [(f"Modo: {st.nome_modo}   Gesto: {st.gesto}", 22, CORES_MODO.get(st.modo, (255, 255, 255)))]
    if st.acao:
        linhas.append((st.acao, 17, (255, 220, 140)))
    mao = res.mao
    if mao:
        desenhar_mao(tela, mao)
        from .mouse import ponto_cursor  # anel no ponto que o cursor segue
        h, w = tela.shape[:2]
        px, py = mao.ponto_espelhado(ponto_cursor(cfg))
        cv2.circle(tela, (int(px * w), int(py * h)), 11, (255, 180, 60), 2, cv2.LINE_AA)
        dedos = " ".join(n[:3] for n, v in mao.dedos.items() if v) or "-"
        linhas += [
            (f"MediaPipe: {mao.nome_gesto} ({mao.confianca:.0%})", 15, (200, 230, 255)),
            (f"Pinça indicador {mao.pinca_indicador:.2f}  |  médio {mao.pinca_medio:.2f}"
             f"  |  dedos: {dedos}  |  mão {mao.tamanho:.2f}", 15, (200, 230, 255)),
        ]
    extra = f"  |  {res.ignoradas_longe} mão(s) longe ignorada(s)" if res.ignoradas_longe else ""
    linhas.append((f"{fps:.0f} qps (alvo {fps_alvo})  |  {ms:.0f} ms por quadro{extra}", 15, (170, 170, 170)))
    linhas.append(("Palma 1 s: Mídia  ·  na Mídia, indicador 0,5 s: Mouse  ·  M: Mouse direto  ·  "
                   "Q/Esc: fechar esta janela", 15, (170, 170, 170)))
    return desenhar_textos(tela, linhas)
