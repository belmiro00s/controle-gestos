"""Ouvido do assistente: separa as falas do microfone e transcreve com o Whisper
na placa de vídeo. O áudio vive só na memória."""
from __future__ import annotations

import difflib
import glob
import os
import sys
import unicodedata
import re

import numpy as np

from .modelo import CAMINHO_WHISPER

TAXA = 16000
BLOCO = TAXA // 10
# O Whisper imita o estilo da dica: frases curtas de comando deram bem mais acerto nos testes
DICA = ("Computador, pausa. Computador, abre o Chrome. Computador, que horas são? "
        "Computador, fecha o Discord e a Steam. Computador, volume trinta.")


def _dlls_da_nvidia():
    """As bibliotecas CUDA vêm pelo pip; o Windows precisa saber onde estão."""
    for pasta in glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "*", "bin")):
        os.add_dll_directory(pasta)
        if pasta not in os.environ["PATH"]:
            os.environ["PATH"] = pasta + os.pathsep + os.environ["PATH"]


def disponivel() -> bool:
    """Tem o modelo, a biblioteca e uma placa NVIDIA?"""
    if not os.path.isfile(os.path.join(CAMINHO_WHISPER, "model.bin")):
        return False
    try:
        _dlls_da_nvidia()
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


class Falas:
    """Recebe blocos de 0,1 s e devolve cada fala inteira quando ela termina."""

    def __init__(self, silencio_s=0.7, maximo_s=15.0, minimo_s=0.3):
        self.silencio, self.maximo, self.minimo = (round(s * 10) for s in (silencio_s, maximo_s, minimo_s))
        self.niveis: list[float] = []  # últimos 10 s, para medir o ruído de fundo
        self.zerar()

    def zerar(self):
        self.antes: list = []
        self.fala: list = []
        self.quietos = self.fortes = 0
        self.longa = False

    @property
    def falando(self) -> bool:
        return bool(self.fala)

    def bloco(self, dados: bytes):
        x = np.frombuffer(dados, np.int16).astype(np.float32)
        nivel = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        self.niveis = (self.niveis + [nivel])[-100:]
        piso = sorted(self.niveis)[len(self.niveis) // 10]  # as pausas entre palavras já mostram o ruído
        forte = nivel > max(piso * 3.0, 60.0)
        if not self.fala:
            self.antes = (self.antes + [x])[-5:]
            if forte:
                self.fala, self.antes, self.quietos, self.fortes = self.antes, [], 0, 1
            return None
        self.fala.append(x)
        self.fortes += forte
        self.quietos = 0 if forte else self.quietos + 1
        if len(self.fala) > self.maximo:
            self.longa, self.fala = True, self.fala[-1:]  # conversa ou vídeo: não é comando
        if self.quietos < self.silencio:
            return None
        fala, valida = self.fala, not self.longa and self.fortes >= self.minimo
        self.zerar()
        return np.concatenate(fala) / 32768.0 if valida else None


class Whisper:
    def __init__(self):
        _dlls_da_nvidia()
        from faster_whisper import WhisperModel
        self.modelo = WhisperModel(CAMINHO_WHISPER, device="cuda", compute_type="int8_float16")
        self.transcrever(np.zeros(TAXA, np.float32), vad=False)  # aquece: a primeira vez é lenta

    def transcrever(self, audio, vad=True) -> str:
        partes, _ = self.modelo.transcribe(audio, language="pt", beam_size=3, vad_filter=vad,
                                           initial_prompt=DICA, condition_on_previous_text=False,
                                           without_timestamps=True, temperature=0.0)
        return " ".join(p.text.strip() for p in partes
                        if p.avg_logprob > -1.0 and p.no_speech_prob < 0.6).strip()


def simplificar(texto: str) -> str:
    """Minúsculas, sem acento nem pontuação (para comparar frases)."""
    t = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return " ".join(re.findall(r"[\w%]+", t))


_INICIO = re.compile(r"^\W*(?:(?:ei|oi|ok|okay|e|o|ol[aá]|hey)\W+)?(\w+)[\s,.!?:;-]*", re.I)


def separar_ativacao(texto: str) -> str | None:
    """'Computador, abre o Chrome.' -> 'abre o Chrome.'; None se não começa com a ativação.

    Aceita escritas próximas ("computadô", "compootador"), mas não "computadores"."""
    m = _INICIO.match(texto)
    if not m:
        return None
    palavra = simplificar(m.group(1))
    if palavra.endswith("s") or difflib.SequenceMatcher(None, palavra, "computador").ratio() < 0.85:
        return None
    return texto[m.end():].strip()


_PARAR = re.compile(r"((para|pare|parar|chega|cala( a)? boca|cale se|silencio|quieto|espera( ai)?|cancela|deixa|"
                    r"ta bom|pode parar|para de falar|nao)( |$))+")
# Terminar assim quer dizer que a pessoa parou para pensar no meio da frase
_CONTINUA = set("e o a os as de do da dos das no na nos nas em um uma para pra pro com que por ao meu minha "
                "ate se ou mas tipo entao".split())
_FALTA_O_QUE = set("abre abrir fecha fechar pesquisa pesquisar procura escreve escrever digita clica clicar "
                   "toca coloca bota quero quer queria vai aumenta diminui".split())


def incompleta(pedido: str) -> bool:
    """'abre o', 'pesquisa', 'quero que tipo...': falta o resto da frase."""
    limpo = pedido.strip().lower()
    palavras = simplificar(limpo).split()
    if not palavras:
        return False
    if limpo.endswith(("...", "…")) or re.search(r"\b(h[ãa]|hum+|hm+|ahn?|eh)\W*$", limpo):
        return True
    if len(palavras) == 1:
        return palavras[0] in _FALTA_O_QUE
    return palavras[-1] in _CONTINUA and not re.search(r"é\W*$", limpo)


def eh_eco(texto: str, resposta: str) -> bool:
    """O microfone está pegando a voz do assistente (som nas caixas)?"""
    ditas, dita = simplificar(texto).split(), simplificar(resposta).split()
    iguais = sum(b.size for b in difflib.SequenceMatcher(None, ditas, dita, False).get_matching_blocks())
    return iguais >= 3 and iguais >= 0.5 * len(ditas)


def interrompe(texto: str, resposta: str, livre: bool, janela_cheia: bool = False) -> str | None:
    """O que o microfone ouviu enquanto o assistente falava é a pessoa interrompendo?

    "chamou" (disse computador), "parar" (disse para, chega...), "respondeu" (só se
    livre: ele fez uma pergunta) ou None. O eco da própria resposta não conta."""
    ouvido_ = simplificar(texto)
    dita = simplificar(resposta).split()
    if not ouvido_:
        return None
    if "computador" in ouvido_.split() and "computador" not in dita:
        return "chamou"
    novas = [p for p in ouvido_.split()
             if not any(difflib.SequenceMatcher(None, p, d).ratio() >= 0.6 for d in dita)]
    if _PARAR.fullmatch(ouvido_) or _PARAR.fullmatch(" ".join(novas)):
        return "respondeu" if livre else "parar"
    if livre:
        # O eco repete a resposta na mesma ordem, e em 3 s traria bem mais que 4 palavras
        ditas = ouvido_.split()
        iguais = sum(b.size for b in difflib.SequenceMatcher(None, ditas, dita, False).get_matching_blocks())
        if iguais <= 0.5 * len(ditas) or (janela_cheia and len(ditas) <= 4):
            return "respondeu"
    return None


def depois_da_ativacao(texto: str) -> str | None:
    """Como separar_ativacao, mas aceita sobras da voz do assistente antes de "computador"."""
    achados = list(re.finditer(r"\bcomputador\b", texto, re.I))
    return texto[achados[-1].end():].strip(" ,.!?") if achados else None
