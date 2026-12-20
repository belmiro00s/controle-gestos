"""Filtro One Euro (Casiez et al., 2012): suave parado, rápido em movimento."""
import math


class _PassaBaixa:
    def __init__(self):
        self.y = None

    def __call__(self, x, alfa):
        self.y = x if self.y is None else alfa * x + (1 - alfa) * self.y
        return self.y


def _alfa(cutoff, dt):
    tau = 1.0 / (2 * math.pi * cutoff)
    return 1.0 / (1.0 + tau / dt)


class OneEuro:
    def __init__(self, min_cutoff=1.0, beta=0.01, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.reiniciar()

    def reiniciar(self):
        self._x, self._dx, self._t = _PassaBaixa(), _PassaBaixa(), None

    def __call__(self, x, t):
        if self._t is None:
            self._t = t
            self._dx(0.0, 1.0)
            return self._x(x, 1.0)
        dt = max(t - self._t, 1e-3)
        self._t = t
        dx = (x - self._x.y) / dt
        edx = self._dx(dx, _alfa(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        return self._x(x, _alfa(cutoff, dt))
