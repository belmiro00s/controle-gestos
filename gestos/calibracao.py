"""Calibração de 30 s: área de alcance confortável e limiares da pinça."""
from __future__ import annotations

import threading

from .detector import INDICADOR_PONTA, Mao

FASES = [
    (0, 18, "area", "Mova o indicador por toda a área que você alcança com conforto, incluindo os cantos"),
    (18, 24, "aberta", "Mão aberta: polegar e indicador bem afastados"),
    (24, 30, "pinca", "Faça a pinça: encoste o polegar no indicador e segure"),
]
DURACAO = 30.0


def _percentil(valores, p):
    v = sorted(valores)
    if not v:
        return 0.0
    k = (len(v) - 1) * p
    i = int(k)
    return v[i] if i + 1 >= len(v) else v[i] + (v[i + 1] - v[i]) * (k - i)


class Calibracao:
    def __init__(self, ponto: int = INDICADOR_PONTA):
        self.ponto = ponto  # o mesmo ponto da mão que o cursor segue
        self.inicio: float | None = None
        self.pontos: list[tuple[float, float]] = []
        self.atual: tuple[float, float] | None = None
        self.aberta: list[float] = []
        self.fechada: list[float] = []
        self.fase = FASES[0][3]
        self.restante = DURACAO
        self.terminou = False
        self.cancelada = False
        self._trava = threading.Lock()

    def cancelar(self):
        self.cancelada = self.terminou = True

    def passo(self, mao: Mao | None, t: float) -> tuple[str, float]:
        if self.inicio is None:
            self.inicio = t
        dec = t - self.inicio
        self.restante = max(0.0, DURACAO - dec)
        if dec >= DURACAO:
            self.terminou = True
            return "Calibração concluída", 0.0
        for ini, fim, nome, texto in FASES:
            if ini <= dec < fim:
                self.fase = texto
                if mao is not None:
                    with self._trava:
                        if nome == "area":
                            self.atual = mao.ponto_espelhado(self.ponto)
                            self.pontos.append(self.atual)
                        elif nome == "aberta" and dec > ini + 1.0:
                            self.aberta.append(mao.pinca_indicador)
                        elif nome == "pinca" and dec > ini + 1.0:
                            self.fechada.append(mao.pinca_indicador)
                return texto, fim - dec
        return self.fase, self.restante

    def copia_pontos(self):
        with self._trava:
            return list(self.pontos), self.atual

    def resultado(self) -> tuple[dict, list[str]]:
        """Novos valores de configuração e um resumo em texto."""
        novos, resumo = {}, []
        xs = [p[0] for p in self.pontos]
        ys = [p[1] for p in self.pontos]
        if len(self.pontos) >= 60:
            x0, x1 = _percentil(xs, 0.03), _percentil(xs, 0.97)
            y0, y1 = _percentil(ys, 0.03), _percentil(ys, 0.97)
            if x1 - x0 >= 0.12 and y1 - y0 >= 0.10:
                # encolhe 8% de cada lado: as bordas da tela ficam fáceis de alcançar
                mx, my = (x1 - x0) * 0.08, (y1 - y0) * 0.08
                novos["regiao"] = {"x0": round(x0 + mx, 3), "x1": round(x1 - mx, 3),
                                   "y0": round(y0 + my, 3), "y1": round(y1 - my, 3)}
                novos["sensibilidade"] = 1.0
                resumo.append(f"Área do mouse: {(x1 - x0) * 100:.0f}% × {(y1 - y0) * 100:.0f}% da imagem "
                              "(sensibilidade volta para 1,0)")
            else:
                resumo.append("Área: a mão se moveu pouco; a área atual foi mantida.")
        else:
            resumo.append("Área: poucos pontos com a mão visível; a área atual foi mantida.")

        if len(self.aberta) >= 10 and len(self.fechada) >= 10:
            aberta, fechada = _percentil(self.aberta, 0.2), _percentil(self.fechada, 0.8)
            if aberta - fechada > 0.15:
                d = aberta - fechada
                fecha = round(fechada + d * 0.30, 2)
                abre = round(fechada + d * 0.50, 2)
                novos.update(pinca_fecha=fecha, pinca_abre=abre, pinca_congela=round(abre + 0.03, 2))
                resumo.append((f"Pinça: fecha abaixo de {fecha:.2f}, abre acima de {abre:.2f} "
                               f"(medido: fechada {fechada:.2f}, aberta {aberta:.2f})").replace(".", ","))
            else:
                resumo.append("Pinça: aberta e fechada ficaram parecidas; limites atuais mantidos.")
        else:
            resumo.append("Pinça: mão pouco visível nessas fases; limites atuais mantidos.")
        return novos, resumo
