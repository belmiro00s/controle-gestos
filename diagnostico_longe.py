"""Diagnóstico de distância: fique longe da câmera com a palma aberta.
Usa a mesma configuração e lógica do app. Nada é salvo: só imprime números."""
import time

from gestos import config
from gestos.detector import Camera, Detector
from gestos.motor import _chave

if __name__ == "__main__":
    cfg = config.carregar()
    print("Fique LONGE, onde nao funciona, com a palma aberta para a camera.")
    print("Voce tem 15 segundos para ir ate la...", flush=True)
    time.sleep(15)
    cam = Camera(cfg["camera"])
    det = Detector(cfg["tamanho_minimo_mao"])
    fim = time.time() + 15
    while time.time() < fim:
        q = cam.ler(10)
        if q is None:
            continue
        r = det.processar(q)
        m = r.mao
        if m:
            print(f"tam={m.tamanho:.3f} gesto={m.gesto} conf={m.confianca:.2f} "
                  f"pinca={m.pinca_indicador:.2f}/{m.pinca_medio:.2f} chave={_chave(m, cfg)}", flush=True)
        else:
            print(f"sem mao (vistas={r.total_maos}, longe={r.ignoradas_longe})", flush=True)
    cam.fechar()
    det.fechar()
    print("Fim. Pode voltar.")
