"""Controle por Gestos: mouse e mídia do Windows pela webcam.

Fica na bandeja do Windows. Tudo roda no seu PC: nenhuma imagem é salva
ou enviada. Ctrl+Alt+G desliga câmera e controle na hora.
"""
import ctypes
import logging
import logging.handlers
import os
import sys
import threading

from gestos import config, sistema, vigia


def _registro():
    os.makedirs(config.PASTA, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(os.path.join(config.PASTA, "registro.log"),
                                             maxBytes=200_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    raiz = logging.getLogger()
    raiz.addHandler(h)
    raiz.setLevel(logging.INFO)
    return logging.getLogger("gestos")


def _instancia_unica():
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\ControleGestosInstancia")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def main(abrir_teste: bool = False):
    sistema.ativar_dpi()
    if not _instancia_unica():
        ctypes.windll.user32.MessageBoxW(None, "O Controle por Gestos já está aberto (veja a bandeja do Windows).",
                                         "Controle por Gestos", 0x40)
        return
    log = _registro()
    proc_vigia = vigia.iniciar()

    from gestos.atalho import AtalhoEmergencia
    from gestos.aviso import Aviso
    from gestos.bandeja import Bandeja
    from gestos.janelas import JanelaCalibracao, JanelaConfig
    from gestos.servico import Servico
    from gestos.voz import Voz

    cfg = config.carregar()
    aviso = Aviso(tamanho=cfg["tamanho_aviso"])
    aviso.iniciar()
    servico = Servico(cfg, aviso)
    voz = Voz(cfg, servico, aviso)

    def sair():
        servico.parar()  # solta o mouse na hora
        voz.parar()
        bandeja.icon.stop()

    bandeja = Bandeja(
        servico,
        voz,
        ao_config=lambda: aviso.chamar(lambda: JanelaConfig.abrir(aviso.root, cfg, servico)),
        ao_calibrar=lambda: aviso.chamar(lambda: JanelaCalibracao.abrir(aviso.root, cfg, servico)),
        ao_sair=sair,
    )
    servico.ao_mudar_modo = bandeja.atualizar
    voz.ao_mudar = lambda: bandeja.icon.update_menu()
    atalho = AtalhoEmergencia(servico.alternar)

    def erro_fatal(*args):
        servico.motor.desligar()  # nunca deixa botão do mouse apertado
        info = args if len(args) == 3 else (args[0].exc_type, args[0].exc_value, args[0].exc_traceback)
        log.error("erro não tratado", exc_info=info)
    sys.excepthook = erro_fatal
    threading.excepthook = erro_fatal

    servico.mostrar_teste = abrir_teste
    servico.start()
    voz.start()
    atalho.iniciar()
    aviso.mostrar("inativo", "Inativo", "", "Pronto. Palma aberta por 1 s ativa o modo Mídia.")
    log.info("iniciado")
    try:
        bandeja.icon.run()
    finally:
        servico.parar()
        servico.join(3)
        voz.parar()
        voz.join(3)
        servico.motor.desligar()
        atalho.parar()
        aviso.fechar()
        vigia.encerrar(proc_vigia)
        log.info("encerrado")


if __name__ == "__main__":
    main(abrir_teste="--teste" in sys.argv)
