"""Ícone na bandeja do Windows: ligar/desligar, janela de teste, configurações, sair."""
from __future__ import annotations

import pystray
from PIL import Image, ImageDraw

CORES = {"inativo": (154, 160, 166), "midia": (244, 180, 0), "mouse": (52, 168, 83), "desligado": (234, 67, 53)}
TITULOS = {"inativo": "Inativo", "midia": "Modo Mídia", "mouse": "Modo Mouse", "desligado": "Desligado"}


def _icone(cor) -> Image.Image:
    """Uma mão simples sobre um círculo colorido."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=cor + (255,))
    branco = (255, 255, 255, 255)
    d.rounded_rectangle((19, 30, 45, 52), 7, fill=branco)              # palma
    for x, topo in ((20, 16), (27, 11), (34, 12), (41, 17)):           # dedos
        d.rounded_rectangle((x, topo, x + 5, 36), 3, fill=branco)
    d.rounded_rectangle((10, 32, 24, 38), 3, fill=branco)               # polegar
    return img


class Bandeja:
    def __init__(self, servico, voz, ao_config, ao_calibrar, ao_sair):
        self.servico = servico
        self._imagens = {m: _icone(c) for m, c in CORES.items()}
        menu = pystray.Menu(
            pystray.MenuItem("Ligado", lambda: servico.alternar(),
                             checked=lambda _: servico.ligado.is_set(), default=True),
            pystray.MenuItem("Controle por voz", lambda: voz.alternar(), checked=lambda _: voz.cfg["voz"]),
            pystray.MenuItem("Assistente com IA", lambda: voz.alternar_ia(),
                             checked=lambda _: voz.cfg["assistente"], enabled=lambda _: voz.cfg["voz"]),
            pystray.MenuItem("Janela de teste", self._teste, checked=lambda _: servico.mostrar_teste),
            pystray.MenuItem("Configurações...", lambda: ao_config()),
            pystray.MenuItem("Calibrar (30 s)...", lambda: ao_calibrar()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Sair", lambda: ao_sair()),
        )
        self.icon = pystray.Icon("ControleGestos", self._imagens["inativo"],
                                 "Controle por Gestos: Inativo", menu)

    def _teste(self):
        self.servico.mostrar_teste = not self.servico.mostrar_teste
        if self.servico.mostrar_teste and not self.servico.ligado.is_set():
            self.servico.ligar()

    def atualizar(self, modo: str):
        self.icon.icon = self._imagens.get(modo, self._imagens["inativo"])
        self.icon.title = f"Controle por Gestos: {TITULOS.get(modo, modo)}"
        self.icon.update_menu()
