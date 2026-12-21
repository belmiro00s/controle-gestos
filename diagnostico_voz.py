"""Diagnóstico da voz: mostra o que o app entende, SEM executar nada.
O áudio não é gravado. Ctrl+C encerra (ou sozinho após 60 s)."""
import json
import threading
import time

import numpy as np
import sounddevice as sd

from gestos import config
from gestos.voz import TAXA, Voz, interpretar, microfones


class _Mudo:
    ligado = threading.Event()

    def mostrar_voz(self, *a):
        pass

    def desligar_emergencia(self):
        pass


if __name__ == "__main__":
    voz = Voz(config.carregar(), _Mudo(), _Mudo())
    voz._preparar()
    rec = voz.novo_reconhecedor()
    print('Fale por 60 s. Ex.: "computador", "computador abre o navegador", "computador volume trinta"', flush=True)
    fim, pico = time.time() + 60, 0
    numero = microfones().get(voz.cfg["microfone"])
    print("Microfone:", voz.cfg["microfone"] if numero is not None else "padrão do Windows", flush=True)
    with sd.RawInputStream(device=numero, samplerate=TAXA, blocksize=TAXA // 10, dtype="int16", channels=1) as mic:
        while time.time() < fim:
            dados = bytes(mic.read(TAXA // 10)[0])
            pico = max(pico, int(np.abs(np.frombuffer(dados, "int16").astype(int)).max()))
            if rec.AcceptWaveform(dados):
                r = json.loads(rec.Result())
                if r.get("result"):
                    palavras = " ".join(f"{p['word']}({p['conf']:.2f})" for p in r["result"])
                    tipo, frase = interpretar(r, False)
                    existe = "" if tipo != "comando" else " OK" if frase in voz.comandos.tabela else " (não é comando)"
                    print(f"volume={pico:5d} | {palavras} -> {tipo} {frase}{existe}", flush=True)
                pico = 0
    print("Fim.")
