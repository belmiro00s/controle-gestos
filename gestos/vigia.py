"""Processo vigia: se o app morrer de repente (travou, foi finalizado), solta
os botões do mouse que ficaram apertados.

Uso interno: pythonw -m gestos.vigia <pid do app>
O app encerra o vigia quando fecha normalmente (aí ele mesmo já soltou tudo).
"""
import ctypes
import os
import subprocess
import sys

SYNCHRONIZE = 0x00100000
INFINITE = 0xFFFFFFFF
BOTOES = [(0x01, 0x0004), (0x02, 0x0010), (0x04, 0x0040)]  # (tecla virtual, evento "soltar")


def iniciar() -> subprocess.Popen | None:
    """Abre o vigia para este processo. Devolve o Popen para encerrá-lo depois."""
    exe = sys.executable
    sem_console = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.isfile(sem_console):
        exe = sem_console
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        return subprocess.Popen([exe, "-m", "gestos.vigia", str(os.getpid())], cwd=raiz,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:
        return None


def encerrar(proc: subprocess.Popen | None):
    if proc and proc.poll() is None:
        proc.terminate()


def _vigiar(pid: int):
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    h = k32.OpenProcess(SYNCHRONIZE, False, pid)
    if not h:
        return
    k32.WaitForSingleObject(h, INFINITE)
    for vk, soltar in BOTOES:
        if u32.GetAsyncKeyState(vk) & 0x8000:
            u32.mouse_event(soltar, 0, 0, 0, 0)


if __name__ == "__main__":
    _vigiar(int(sys.argv[1]))
