"""Diagnóstico de distância: fique longe da câmera com a palma aberta.
Nada é salvo: só imprime números."""
import time

import cv2

from gestos.detector import Camera, Detector, MEDIO_BASE


def rodar(largura, altura, segundos=12):
    cam = Camera(0, largura, altura)
    det = Detector(0.0)
    q = cam.ler(30)
    print(f"\n== {largura}x{altura} (recebido {q.shape[1]}x{q.shape[0]}) ==")
    for i in range(3, 0, -1):
        print(f"  comecando em {i}...", flush=True)
        time.sleep(1)
    fim = time.time() + segundos
    n = achou = 0
    tamanhos = []
    while time.time() < fim:
        q = cam.ler(10)
        if q is None:
            continue
        brilho = q.mean()
        r = det.processar(q)
        n += 1
        if r.mao:
            achou += 1
            tamanhos.append(r.mao.tamanho)
            via = "zoom" if det._zoom_centro else "inteira"
            print(f"  mao tam={r.mao.tamanho:.3f} gesto={r.mao.gesto} ({via}) brilho={brilho:.0f}", flush=True)
        else:
            print(f"  nada (brilho={brilho:.0f})", flush=True)
    print(f"  RESUMO: mao em {achou}/{n} quadros; tamanho medio "
          f"{(sum(tamanhos) / len(tamanhos)) if tamanhos else 0:.3f}")
    cam.fechar()
    det.fechar()


if __name__ == "__main__":
    print("Fique LONGE, onde nao funciona, com a palma aberta para a camera.")
    print("Voce tem 15 segundos para ir ate la...", flush=True)
    time.sleep(15)
    rodar(1280, 960)
    rodar(640, 480)
    input("\nFim. Pode voltar. Enter para fechar.")
