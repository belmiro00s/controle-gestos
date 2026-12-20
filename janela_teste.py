"""Abre o app já com a janela de teste (câmera, pontos da mão, gesto e modo).

Na janela: M entra/sai do modo Mouse; Q ou Esc fecha só a janela.
O app continua na bandeja do Windows. Nenhuma imagem é salva ou enviada.
"""
from app import main

if __name__ == "__main__":
    main(abrir_teste=True)
