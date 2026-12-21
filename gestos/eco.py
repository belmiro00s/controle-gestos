"""Tira do microfone a voz do próprio assistente (som nas caixas), para sobrar só a pessoa.

O app sabe exatamente o que tocou: acha o atraso, estima como o quarto muda o som
(filtro de mínimos quadrados) e subtrai. A fala da pessoa não tem relação com o
que foi tocado, então passa inteira.
"""
from __future__ import annotations

import numpy as np

TAXA = 16000
BLOCO = TAXA // 10
FILTRO = 2048          # 128 ms de reverberação
ATRASO_MAX = int(1.5 * TAXA)
DEPOIS = TAXA           # ele se calou há até 1 s e o eco ainda está na janela


def _filtro(mic, ref):
    """Resolve o sistema de Toeplitz por gradiente conjugado, com FFT: poucos ms."""
    n = 1 << int(np.ceil(np.log2(len(mic) + FILTRO)))
    R = np.fft.rfft(ref, n)
    ac = np.fft.irfft(np.abs(R) ** 2, n)[:FILTRO]
    b = np.fft.irfft(np.fft.rfft(mic, n) * R.conj(), n)[:FILTRO]
    ac[0] = ac[0] * 1.001 + 1e-3
    A = np.fft.rfft(np.concatenate([ac, [0.0], ac[:0:-1]]))
    m = 2 * FILTRO
    h, r = np.zeros(FILTRO), b.copy()
    p, rr = r.copy(), float(r @ r)
    alvo = rr * 1e-6
    for _ in range(80):
        if rr <= alvo or rr == 0:
            break
        Ap = np.fft.irfft(np.fft.rfft(p, m) * A, m)[:FILTRO]
        a = rr / float(p @ Ap)
        h += a * p
        r -= a * Ap
        novo = float(r @ r)
        p, rr = r + (novo / rr) * p, novo
    return np.fft.irfft(np.fft.rfft(h, n) * R, n)[:len(mic)]


def limpar(mic, tocado):
    """mic: os últimos segundos do microfone; tocado: o que saiu, com ATRASO_MAX a mais no começo."""
    mic = mic.astype(np.float64)
    ref = np.pad(np.asarray(tocado, np.float64), (0, DEPOIS))
    maximo = ATRASO_MAX + DEPOIS
    if not np.any(ref):
        return mic
    n = 1 << int(np.ceil(np.log2(len(ref) + len(mic))))
    c = np.fft.irfft(np.fft.rfft(ref, n) * np.fft.rfft(mic, n).conj(), n)[:maximo + 1]
    inicio = max(0, int(np.argmax(np.abs(c))) - 160)  # mic[t] ~ ref[t + inicio]
    # O filtro só olha para trás: adianta a referência um pouco
    inicio = min(inicio + 320, maximo)
    r = ref[inicio:inicio + len(mic)]
    r = np.pad(r, (0, len(mic) - len(r)))
    return mic - _filtro(mic, r)


def niveis(x):
    b = np.asarray(x)[:len(x) // BLOCO * BLOCO].reshape(-1, BLOCO)
    return np.sqrt(np.mean(b * b, axis=1))
