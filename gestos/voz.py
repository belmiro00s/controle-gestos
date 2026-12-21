"""Controle por voz, 100% local (Vosk): "computador, abre o navegador".

O áudio vive só na memória durante o reconhecimento: nada é gravado nem
enviado. Sem a palavra de ativação, nada é executado.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time

from .comandos import Comandos, listar_programas
from .modelo import garantir_modelo_voz

log = logging.getLogger("gestos")
ATIVACAO = "computador"
TAXA = 16000
CONFIANCA = 0.7        # mínima da palavra de ativação
ESPERA_COMANDO_S = 6.0  # depois de "computador" sozinho


def microfones() -> dict[str, int]:
    """Nome -> número. Só DirectSound: tem o nome completo e converte a taxa sozinho."""
    import sounddevice as sd
    apis = sd.query_hostapis()
    return {d["name"]: i for i, d in enumerate(sd.query_devices())
            if d["max_input_channels"] and apis[d["hostapi"]]["name"] == "Windows DirectSound"
            and i != min(apis[d["hostapi"]]["devices"])}  # o primeiro é só um atalho para o padrão


def interpretar(resultado: dict, armado: bool) -> tuple[str, str]:
    """Resultado do Vosk -> ("nada" | "ativou" | "comando", frase).

    Tudo antes da ativação é descartado. Um [unk] no meio do comando
    (palavra desconhecida) invalida a frase, para não executar por engano.
    """
    palavras = resultado.get("result", [])
    for i, p in enumerate(palavras):
        if p["word"] == ATIVACAO and p.get("conf", 1.0) >= CONFIANCA:
            frase = " ".join(q["word"] for q in palavras[i + 1:])
            return ("comando", frase) if frase else ("ativou", "")
    if armado and palavras:
        return "comando", " ".join(p["word"] for p in palavras)
    return "nada", ""


class Voz(threading.Thread):
    def __init__(self, cfg: dict, servico, aviso, ao_mudar=lambda: None):
        super().__init__(name="voz", daemon=True)
        self.cfg, self.servico, self.aviso, self.ao_mudar = cfg, servico, aviso, ao_mudar
        self._parar = threading.Event()
        self._modelo = None
        self.comandos: Comandos | None = None
        self._armado_ate = 0.0

    # --- comandos (chamados de outras threads) ----------------------------
    def alternar(self):
        self.definir(not self.cfg["voz"])

    def definir(self, ligada: bool):
        from . import config
        self.cfg["voz"] = ligada
        config.salvar(self.cfg)
        if not ligada:
            self.aviso.mostrar_voz("", "Controle por voz desligado")
        self.ao_mudar()

    def parar(self):
        self._parar.set()

    def _ativa(self) -> bool:
        """Ctrl+Alt+G (servico.ligado) desliga o microfone junto com a câmera."""
        return self.cfg["voz"] and self.servico.ligado.is_set() and not self._parar.is_set()

    # --- laço principal ---------------------------------------------------
    def run(self):
        ultima = self.cfg["voz"]
        while not self._parar.is_set():
            if self.cfg["voz"] != ultima:  # mudou nas Configurações
                ultima = self.cfg["voz"]
                self.ao_mudar()
            if not self._ativa():
                self._parar.wait(0.2)
                continue
            try:
                self._preparar()
                self._ouvir()
            except ImportError:
                log.exception("bibliotecas de voz ausentes")
                self.aviso.mostrar_voz("", "Falta instalar a voz: rode instalar.bat", 6)
                self.cfg["voz"] = False
                self.ao_mudar()
            except Exception:
                log.exception("erro no controle por voz")
                if self._ativa():
                    self.aviso.mostrar_voz("", "Sem microfone ou erro na voz. Tentando de novo...", 4)
                self._parar.wait(5)

    def _preparar(self):
        if self._modelo is not None:
            return
        import vosk
        vosk.SetLogLevel(-1)
        self.aviso.mostrar_voz("", "Preparando a voz...", 10)
        modelo = vosk.Model(garantir_modelo_voz())
        self.comandos = Comandos(self.cfg, listar_programas(), lambda: self.definir(False),
                                 self.servico.desligar_emergencia)
        # Só ficam as frases em que o modelo conhece todas as palavras
        conhecidas: dict[str, bool] = {}

        def conhece(p):
            if p not in conhecidas:
                conhecidas[p] = modelo.vosk_model_find_word(p) >= 0
            return conhecidas[p]
        frases = [f for f in self.comandos.tabela if all(conhece(p) for p in f.split())]
        self._gramatica = json.dumps([ATIVACAO] + frases + [f"{ATIVACAO} {f}" for f in frases] + ["[unk]"],
                                     ensure_ascii=False)
        self._modelo = modelo
        log.info("voz pronta: %d frases", len(frases))

    def novo_reconhecedor(self):
        import vosk
        rec = vosk.KaldiRecognizer(self._modelo, TAXA, self._gramatica)
        rec.SetWords(True)
        return rec

    def _ouvir(self):
        import sounddevice as sd
        audio: queue.Queue = queue.Queue(maxsize=50)

        def chegou(dados, _n, _t, _estado):
            try:
                audio.put_nowait(bytes(dados))
            except queue.Full:
                pass
        sd._terminate()  # reabre a lista de microfones (pode ter plugado outro)
        sd._initialize()
        rec = self.novo_reconhecedor()
        escolhido = self.cfg["microfone"]
        numero = microfones().get(escolhido) if escolhido else None
        inicio = 'Ouvindo. Diga "computador" e o comando'
        if escolhido and numero is None:
            log.warning("microfone escolhido não encontrado; usando o padrão")
            inicio = f"{escolhido} não encontrado. Usando o microfone padrão"
        with sd.RawInputStream(device=numero, samplerate=TAXA, blocksize=TAXA // 10, dtype="int16", channels=1, callback=chegou):
            log.info("ouvindo: %s", escolhido if numero is not None else "microfone padrão")
            self.aviso.mostrar_voz("", inicio, 4)
            while self._ativa() and self.cfg["microfone"] == escolhido:
                try:
                    bloco = audio.get(timeout=2)
                except queue.Empty:
                    raise RuntimeError("o microfone parou de responder")
                if rec.AcceptWaveform(bloco):
                    self.tratar(json.loads(rec.Result()), time.monotonic())

    def tratar(self, resultado: dict, agora: float):
        tipo, frase = interpretar(resultado, agora < self._armado_ate)
        if tipo == "nada":
            return
        if tipo == "ativou":
            self._armado_ate = agora + ESPERA_COMANDO_S
            if self.cfg["som"]:
                from . import som
                som.tocar("midia")
            self.aviso.mostrar_voz("", "Pode falar...", ESPERA_COMANDO_S)
            return
        self._armado_ate = 0.0
        texto = self.comandos.executar(frase)
        limpa = frase.replace("[unk]", "...")
        self.aviso.mostrar_voz(f'"{limpa}"', texto or "Não entendi")
