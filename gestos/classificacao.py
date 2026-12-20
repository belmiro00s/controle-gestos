"""Gestos do app derivados dos pontos da mão (pinças, dois dedos)."""
from .detector import Mao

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
    d = mao.dedos
    return all(d[k] for k in ("polegar", "indicador", "medio", "anelar", "minimo")) and mao.pinca_indicador > 0.5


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
    return mao.nome_gesto
