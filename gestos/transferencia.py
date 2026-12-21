"""Área de transferência: põe um texto para colar e devolve o que a pessoa tinha copiado."""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

_u = ctypes.WinDLL("user32")
_k = ctypes.WinDLL("kernel32")
_u.OpenClipboard.argtypes = [wintypes.HWND]
_u.GetClipboardData.argtypes, _u.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
_u.SetClipboardData.argtypes, _u.SetClipboardData.restype = [wintypes.UINT, wintypes.HANDLE], wintypes.HANDLE
_u.EnumClipboardFormats.argtypes, _u.EnumClipboardFormats.restype = [wintypes.UINT], wintypes.UINT
_u.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_k.GlobalAlloc.argtypes, _k.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], wintypes.HANDLE
_k.GlobalLock.argtypes, _k.GlobalLock.restype = [wintypes.HANDLE], ctypes.c_void_p
_k.GlobalUnlock.argtypes = _k.GlobalFree.argtypes = [wintypes.HANDLE]
_k.GlobalSize.argtypes, _k.GlobalSize.restype = [wintypes.HANDLE], ctypes.c_size_t

TEXTO = 13
_DESENHOS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}  # não são memória comum; o Windows refaz a partir dos outros
MAXIMO = 60_000_000


def _abrir() -> bool:
    for _ in range(20):
        if _u.OpenClipboard(None):
            return True
        time.sleep(0.02)  # outro programa está usando
    return False


def _por(formato: int, dados: bytes):
    h = _k.GlobalAlloc(0x0002, max(1, len(dados)))
    p = _k.GlobalLock(h)
    ctypes.memmove(p, dados, len(dados))
    _k.GlobalUnlock(h)
    if not _u.SetClipboardData(formato, h):
        _k.GlobalFree(h)


def guardar() -> list[tuple[int, bytes]] | None:
    """Tudo o que está copiado; None se não dá para guardar com segurança."""
    if not _abrir():
        return None
    try:
        itens, total, f = [], 0, 0
        while f := _u.EnumClipboardFormats(f):
            if f in _DESENHOS:
                continue
            h = _u.GetClipboardData(f)
            tamanho = _k.GlobalSize(h) if h else 0
            total += tamanho
            if total > MAXIMO:
                return None
            p = _k.GlobalLock(h) if tamanho else None
            if p:
                itens.append((f, ctypes.string_at(p, tamanho)))
                _k.GlobalUnlock(h)
        return itens
    finally:
        _u.CloseClipboard()


def devolver(itens: list[tuple[int, bytes]]):
    if _abrir():
        try:
            _u.EmptyClipboard()
            for f, dados in itens:
                _por(f, dados)
        finally:
            _u.CloseClipboard()


def por_texto(texto: str) -> bool:
    if not _abrir():
        return False
    try:
        _u.EmptyClipboard()
        _por(TEXTO, (texto + "\0").encode("utf-16-le"))
        # Fica fora do histórico (Win+V) e da nuvem
        _por(_u.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), b"\0")
        return True
    finally:
        _u.CloseClipboard()
