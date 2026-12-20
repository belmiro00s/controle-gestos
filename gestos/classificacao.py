"""Gestos do app derivados dos pontos da mão (pinças, dois dedos)."""
import math

from .detector import Mao

ASPECTO = 4 / 3  # câmera 640x480

# Limiares em proporção ao tamanho da mão (funcionam perto e longe)
PINCA_FECHA = 0.28
PINCA_ABRE = 0.42


def dois_dedos(mao: Mao, abre: float = PINCA_ABRE) -> bool:
    """Indicador e médio levantados, anelar e mínimo dobrados, sem pinça."""
    d = mao.dedos
    return (d["indicador"] and d["medio"] and not d["anelar"] and not d["minimo"]
            and mao.pinca_indicador > abre and mao.pinca_medio > abre)


def palma_pelos_dedos(mao: Mao) -> bool:
    """Palma aberta pelos pontos: cinco dedos esticados. Vale quando o
    classificador do MediaPipe não reconhece (comum com a mão longe)."""
    if mao.gesto not in ("None", "Open_Palm"):
        return False  # o MediaPipe viu outro gesto: confia nele
    p, t = mao.pontos, mao.tamanho

    def dist(a, b):  # em tamanhos de mão
        return math.hypot((p[a][0] - p[b][0]) * ASPECTO, p[a][1] - p[b][1]) / t

    # Dedo esticado: ponta bem longe do pulso (dobrado fica perto de 1,0)
    esticados = (dist(0, 8) > 1.55 and dist(0, 12) > 1.65 and dist(0, 16) > 1.55
                 and dist(0, 20) > 1.3)
    polegar_aberto = dist(4, 5) > 0.6
    return esticados and polegar_aberto and mao.pinca_indicador > 0.6


def hang_loose(mao: Mao) -> bool:
    """Polegar e mínimo esticados, indicador, médio e anelar dobrados."""
    if mao.gesto not in ("None", "ILoveYou"):
        return False
    p, t = mao.pontos, mao.tamanho

    def dist(a, b):
        return math.hypot((p[a][0] - p[b][0]) * ASPECTO, p[a][1] - p[b][1]) / t

    dobrados = dist(0, 8) < 1.25 and dist(0, 12) < 1.25 and dist(0, 16) < 1.25
    return dobrados and dist(0, 20) > 1.3 and dist(4, 5) > 0.7


def gesto_app(mao: Mao | None) -> str:
    if mao is None:
        return "Sem mão"
    d = mao.dedos
    if mao.pinca_indicador < PINCA_FECHA:
        return "Pinça (polegar + indicador)"
    if mao.pinca_medio < PINCA_FECHA and mao.pinca_indicador > PINCA_ABRE:
        return "Pinça (polegar + médio)"
    if d["indicador"] and d["medio"] and not d["anelar"] and not d["minimo"]:
        return "Dois dedos (rolagem)" if mao.gesto != "Victory" else "V / dois dedos"
    if d["indicador"] and not d["medio"] and not d["anelar"] and not d["minimo"]:
        return "Indicador levantado"
    if hang_loose(mao):
        return "Hang loose (polegar + mínimo)"
    return mao.nome_gesto
