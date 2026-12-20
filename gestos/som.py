"""Sons curtos de troca de modo, gerados na memória (sem arquivos)."""
import io
import math
import struct
import threading
import wave
import winsound

_TAXA = 22050


def _tons(notas, dur=0.07, volume=0.25) -> bytes:
    amostras = bytearray()
    for freq in notas:
        n = int(_TAXA * dur)
        for i in range(n):
            env = min(1.0, i / 200, (n - i) / 400)  # sem estalos
            amostras += struct.pack("<h", int(32767 * volume * env * math.sin(2 * math.pi * freq * i / _TAXA)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(_TAXA)
        w.writeframes(bytes(amostras))
    return buf.getvalue()


SONS = {
    "midia": _tons([523, 659]),        # dó-mi, subindo
    "mouse": _tons([659, 784, 1047]),  # mi-sol-dó
    "sair": _tons([659, 440]),         # descendo
}


def tocar(nome: str):
    dados = SONS.get(nome)
    if dados:
        threading.Thread(target=winsound.PlaySound, args=(dados, winsound.SND_MEMORY), daemon=True).start()
