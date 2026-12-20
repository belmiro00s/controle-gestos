"""Coisas do Windows: escala de tela (DPI) e área de todos os monitores."""
import ctypes
import ctypes.wintypes as wt
import time

_user32 = ctypes.windll.user32


def ativar_dpi():
    """Coordenadas em pixels reais em qualquer escala (125%, 150%...) e monitor."""
    try:
        _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
        return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        _user32.SetProcessDPIAware()


def tela_virtual():
    """(esquerda, topo, largura, altura) cobrindo todos os monitores."""
    return (_user32.GetSystemMetrics(76), _user32.GetSystemMetrics(77),
            _user32.GetSystemMetrics(78), _user32.GetSystemMetrics(79))


_MonitorProc = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)
_cache = {"t": -10.0, "rects": []}


def monitores():
    """Lista de retângulos (esq, topo, dir, baixo) de cada monitor (relida a cada 2 s)."""
    agora = time.monotonic()
    if agora - _cache["t"] < 2.0 and _cache["rects"]:
        return _cache["rects"]
    rects = []

    def cb(_h, _dc, r, _l):
        rc = r.contents
        rects.append((rc.left, rc.top, rc.right, rc.bottom))
        return 1
    _user32.EnumDisplayMonitors(None, None, _MonitorProc(cb), 0)
    _cache["t"], _cache["rects"] = agora, rects
    return rects


def limitar_aos_monitores(x, y):
    """Leva o ponto ao monitor mais próximo (evita os vãos entre telas de tamanhos diferentes)."""
    melhor, menor = (x, y), None
    for l, t, r, b in monitores():
        cx, cy = min(max(x, l), r - 1), min(max(y, t), b - 1)
        d = (cx - x) ** 2 + (cy - y) ** 2
        if menor is None or d < menor:
            melhor, menor = (cx, cy), d
    return melhor
