"""Voz do assistente (Piper, local): fala as respostas pelo som padrão do Windows."""
from __future__ import annotations

import collections
import logging
import re
import threading
import time

import numpy as np

from .comandos import por_extenso
from .modelo import garantir_voz_falada

log = logging.getLogger("gestos")
_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro"]


def _hora(m) -> str:
    h, minuto = int(m.group(1)), int(m.group(2))
    if h > 23 or minuto > 59:
        return m.group(0)
    horas = re.sub(r"\bum$", "uma", re.sub(r"\bdois$", "duas", por_extenso(h)))
    return horas + (f" e {por_extenso(minuto)}" if minuto else (" hora" if h == 1 else " horas"))


def _data(m) -> str:
    dia, mes = int(m.group(1)), int(m.group(2))
    return f"{dia} de {_MESES[mes - 1]} de {m.group(3)}" if 1 <= mes <= 12 else m.group(0)


def para_falar(texto: str) -> str:
    """Troca o que soa mal lido ao pé da letra: horas, datas, %, links e símbolos."""
    t = re.sub(r"https?://(?:www\.)?([^\s/]+)\S*", r"\1", texto)
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b", _hora, t)
    t = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", _data, t)
    t = re.sub(r"(\d)\s*%", r"\1 por cento", t)
    t = re.sub(r"[*_`#\"“”™®]", "", t)
    return " ".join(t.split())


class Fala:
    def __init__(self):
        from piper_tts import PiperVoice
        self.tocado: collections.deque = collections.deque()
        self.taxa = 22050
        self.voz = PiperVoice.load(garantir_voz_falada())
        list(self.gerar("pronto"))  # aquece: a primeira vez é lenta

    def gerar(self, texto: str, volume: float = 1.0):
        """Devolve pedaços (int16, taxa), um por frase: a primeira já toca enquanto o resto é gerado."""
        from piper_tts import SynthesisConfig
        for p in self.voz.synthesize(para_falar(texto), SynthesisConfig(volume=volume)):
            yield p.audio_int16_array, p.sample_rate

    def falar(self, texto: str, volume: float, continuar=lambda: True):
        """Fala e só volta quando termina. Para na hora se continuar() virar falso."""
        import sounddevice as sd
        fila: list = []
        acabou = threading.Event()
        parar = threading.Event()
        taxa = self.voz.config.sample_rate

        def gerar():  # as próximas frases já ficam prontas enquanto a atual toca
            try:
                for audio, _ in self.gerar(texto, volume):
                    if parar.is_set():
                        return
                    fila.append(np.ascontiguousarray(audio))
            except Exception:
                log.exception("não consegui gerar a fala")
            finally:
                acabou.set()

        def tocar(saida, n, _tempo, _estado):
            saida[:] = 0
            feito = 0
            while feito < n and fila:
                parte = fila[0][:n - feito]
                saida[feito:feito + len(parte), 0] = parte
                feito += len(parte)
                if len(parte) == len(fila[0]):
                    fila.pop(0)
                else:
                    fila[0] = fila[0][len(parte):]
            self.tocado.append(saida[:, 0].copy())

        self.tocado = collections.deque(maxlen=4000)
        self.taxa = taxa
        try:
            threading.Thread(target=gerar, daemon=True).start()
            with sd.OutputStream(samplerate=taxa, channels=1, dtype="int16", callback=tocar) as saida:
                while (fila or not acabou.is_set()) and continuar():
                    time.sleep(0.03)
                parar.set()
                if not continuar():
                    saida.abort()
        except Exception:
            log.exception("não consegui falar a resposta")
        finally:
            parar.set()

    def ultimos(self, segundos: float):
        """O que acabou de sair nas caixas, em 16 kHz (com zeros antes, se falou menos que isso)."""
        n = int(segundos * self.taxa)
        partes, total = [], 0
        for p in reversed(list(self.tocado)):
            partes.append(p)
            total += len(p)
            if total >= n:
                break
        x = np.concatenate(partes[::-1]).astype(np.float64)[-n:] if partes else np.zeros(0)
        x = np.pad(x, (n - len(x), 0))
        m = int(segundos * 16000)
        return np.fft.irfft(np.fft.rfft(x)[:m // 2 + 1], m) * m / n
