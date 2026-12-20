"""Download único do modelo do Gesture Recognizer (só é usado na primeira vez)."""
import os
import urllib.request

URL_MODELO = (
    "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/"
    "gesture_recognizer/float16/latest/gesture_recognizer.task"
)
PASTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modelos")
CAMINHO_MODELO = os.path.join(PASTA, "gesture_recognizer.task")


def garantir_modelo() -> str:
    if os.path.isfile(CAMINHO_MODELO) and os.path.getsize(CAMINHO_MODELO) > 1_000_000:
        return CAMINHO_MODELO
    os.makedirs(PASTA, exist_ok=True)
    temp = CAMINHO_MODELO + ".baixando"
    print("Baixando o modelo de gestos (cerca de 8 MB)...")
    urllib.request.urlretrieve(URL_MODELO, temp)
    os.replace(temp, CAMINHO_MODELO)
    print("Modelo salvo em", CAMINHO_MODELO)
    return CAMINHO_MODELO


if __name__ == "__main__":
    garantir_modelo()
