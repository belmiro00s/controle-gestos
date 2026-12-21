"""Voz do assistente (Piper, local): fala as respostas pelo som padrão do Windows."""
from __future__ import annotations

import logging
import re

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
        saida = None
        try:
            for audio, taxa in self.gerar(texto, volume):
                if saida is None:
                    saida = sd.OutputStream(samplerate=taxa, channels=1, dtype="int16")
                    saida.start()
                for i in range(0, len(audio), taxa // 10):
                    if not continuar():
                        saida.abort()
                        return
                    saida.write(np.ascontiguousarray(audio[i:i + taxa // 10]).reshape(-1, 1))
            if saida:
                saida.stop()  # espera tocar o que falta
        except Exception:
            log.exception("não consegui falar a resposta")
        finally:
            if saida:
                saida.close()
