"""Comandos de mídia (teclas multimídia) e volume do Windows (pycaw)."""
from __future__ import annotations

import os
import threading

import comtypes
from pycaw.pycaw import AudioUtilities
from pynput.keyboard import Controller, Key

ACOES = {
    "play_pause": "Play/pause",
    "proxima": "Próxima faixa",
    "anterior": "Faixa anterior",
    "parar": "Parar",
    "volume_mais": "Volume +",
    "volume_menos": "Volume −",
    "mudo": "Mudo / som ligado",
    "trocar_janela": "Trocar de janela (Alt+Tab)",
    "abrir_programa": "Abrir programa",
    "nenhuma": "Nenhuma",
}
ACOES_VOLUME = {"volume_mais", "volume_menos"}
_TECLAS = {
    "play_pause": Key.media_play_pause,
    "proxima": Key.media_next,
    "anterior": Key.media_previous,
    "parar": Key.media_stop,
}


class ControleMidia:
    def __init__(self, passo_volume: float = 0.04, programa: str = ""):
        self.teclado = Controller()
        self.passo_volume = passo_volume
        self.programa = programa
        self._com = threading.local()

    def _endpoint(self):
        """Pega o dispositivo de saída atual (muda se plugar um fone)."""
        if not getattr(self._com, "ok", False):
            comtypes.CoInitialize()
            self._com.ok = True
        return AudioUtilities.GetSpeakers().EndpointVolume

    def volume(self) -> float:
        try:
            return self._endpoint().GetMasterVolumeLevelScalar()
        except Exception:
            return 0.0

    def definir_volume(self, v: float) -> float:
        v = min(max(v, 0.0), 1.0)
        try:
            ep = self._endpoint()
            if v > 0 and ep.GetMute():
                ep.SetMute(0, None)
            ep.SetMasterVolumeLevelScalar(v, None)
        except Exception:
            pass
        return v

    def executar(self, acao: str) -> str:
        """Executa a ação e devolve o texto para o aviso."""
        if acao in _TECLAS:
            self.teclado.tap(_TECLAS[acao])
            return ACOES[acao]
        if acao == "volume_mais":
            return f"Volume {self.definir_volume(self.volume() + self.passo_volume):.0%}"
        if acao == "volume_menos":
            return f"Volume {self.definir_volume(self.volume() - self.passo_volume):.0%}"
        if acao == "mudo":
            try:
                ep = self._endpoint()
                ep.SetMute(0 if ep.GetMute() else 1, None)
                return "Mudo" if ep.GetMute() else "Som ligado"
            except Exception:
                return "Mudo"
        if acao == "trocar_janela":
            with self.teclado.pressed(Key.alt):
                self.teclado.tap(Key.tab)
            return "Trocou de janela"
        if acao == "abrir_programa":
            if not self.programa:
                return "Escolha o programa em Configurações"
            try:
                os.startfile(self.programa)
                return "Abrindo " + os.path.splitext(os.path.basename(self.programa.rstrip("\\/")))[0]
            except OSError:
                return "Não consegui abrir o programa"
        return ""
