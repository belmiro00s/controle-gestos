"""Download único dos modelos (só é usado na primeira vez)."""
import os
import shutil
import sys
import urllib.request
import zipfile

URL_MODELO = (
    "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/"
    "gesture_recognizer/float16/latest/gesture_recognizer.task"
)
NOME_VOZ = "vosk-model-small-pt-0.3"
URL_VOZ = f"https://alphacephei.com/vosk/models/{NOME_VOZ}.zip"
PASTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modelos")
CAMINHO_MODELO = os.path.join(PASTA, "gesture_recognizer.task")
CAMINHO_VOZ = os.path.join(PASTA, NOME_VOZ)
NOME_FALA = "pt_BR-faber-medium"
URL_FALA = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium/"
REPO_WHISPER = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
CAMINHO_WHISPER = os.path.join(PASTA, "whisper-turbo")


def _dizer(texto):
    if sys.stdout:  # com pythonw não há console
        print(texto)


def garantir_modelo() -> str:
    if os.path.isfile(CAMINHO_MODELO) and os.path.getsize(CAMINHO_MODELO) > 1_000_000:
        return CAMINHO_MODELO
    os.makedirs(PASTA, exist_ok=True)
    temp = CAMINHO_MODELO + ".baixando"
    _dizer("Baixando o modelo de gestos (cerca de 8 MB)...")
    urllib.request.urlretrieve(URL_MODELO, temp)
    os.replace(temp, CAMINHO_MODELO)
    _dizer(f"Modelo salvo em {CAMINHO_MODELO}")
    return CAMINHO_MODELO


def garantir_modelo_voz() -> str:
    if os.path.isdir(CAMINHO_VOZ):
        return CAMINHO_VOZ
    os.makedirs(PASTA, exist_ok=True)
    temp, extraido = CAMINHO_VOZ + ".zip.baixando", CAMINHO_VOZ + ".extraindo"
    _dizer("Baixando o modelo de voz em português (cerca de 31 MB)...")
    urllib.request.urlretrieve(URL_VOZ, temp)
    shutil.rmtree(extraido, ignore_errors=True)
    with zipfile.ZipFile(temp) as z:
        z.extractall(extraido)
    os.replace(os.path.join(extraido, NOME_VOZ), CAMINHO_VOZ)  # só aparece quando está completo
    shutil.rmtree(extraido, ignore_errors=True)
    os.remove(temp)
    _dizer(f"Modelo salvo em {CAMINHO_VOZ}")
    return CAMINHO_VOZ


def garantir_whisper() -> str:
    if not os.path.isfile(os.path.join(CAMINHO_WHISPER, "model.bin")):
        from huggingface_hub import snapshot_download
        _dizer("Baixando o Whisper (cerca de 1,6 GB)...")
        snapshot_download(REPO_WHISPER, local_dir=CAMINHO_WHISPER)
    return CAMINHO_WHISPER


def garantir_voz_falada() -> str:
    """Voz brasileira do Piper que lê as respostas."""
    caminho = os.path.join(PASTA, "voz-faber", f"{NOME_FALA}.onnx")
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    for destino in (caminho + ".json", caminho):
        if not os.path.isfile(destino):
            _dizer("Baixando a voz das respostas (cerca de 60 MB)...")
            urllib.request.urlretrieve(URL_FALA + os.path.basename(destino), destino + ".baixando")
            os.replace(destino + ".baixando", destino)
    return caminho


if __name__ == "__main__":
    if "--ia" in sys.argv:
        garantir_whisper()
        garantir_voz_falada()
    else:
        garantir_modelo()
        garantir_modelo_voz()
