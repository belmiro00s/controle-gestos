"""Ctrl+Alt+G: desliga câmera e controle na hora, de qualquer janela."""
import threading

from pynput import keyboard


class AtalhoEmergencia:
    def __init__(self, ao_apertar):
        self.evento = threading.Event()
        self._cb = ao_apertar
        self._ouvinte = keyboard.GlobalHotKeys({"<ctrl>+<alt>+g": self._disparar})
        self._ouvinte.daemon = True

    def _disparar(self):
        self.evento.set()
        try:
            self._cb()  # roda nesta thread: solta o mouse sem esperar o próximo quadro
        except Exception:
            pass

    def iniciar(self):
        self._ouvinte.start()

    def parar(self):
        self._ouvinte.stop()
