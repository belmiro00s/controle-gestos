"""Controle por voz, 100% local: "computador, abre o navegador".

Dois motores: o assistente (Whisper + IA local, precisa de placa NVIDIA e do
instalar_ia.bat) e o simples (Vosk, só as frases da lista, em qualquer PC). Com
um jogo em tela cheia o assistente sai da placa de vídeo e fica o simples.

O áudio vive só na memória durante o reconhecimento: nada é gravado nem
enviado. Sem a palavra de ativação, nada é executado.
"""
from __future__ import annotations

import collections
import json
import logging
import queue
import re
import threading
import time

import numpy as np

from . import eco, ouvido
from .cerebro import Cerebro, SemIA, descarregar, hora_ou_data
from .comandos import Comandos, listar_programas
from .modelo import garantir_modelo_voz

log = logging.getLogger("gestos")
logging.getLogger("faster_whisper").setLevel(logging.WARNING)
ATIVACAO = "computador"
TAXA = 16000
CONFIANCA = 0.7        # mínima da palavra de ativação
JANELA = 35             # blocos (3,5 s) analisados enquanto ele fala
ESPERA_RESTO_S = 4.0    # quando a frase fica pela metade
ESPERA_COMANDO_S = 6.0  # depois de "computador" sozinho


def _tela_cheia() -> bool:
    """Jogo em tela cheia exclusiva ou programa cobrindo a tela toda?"""
    import ctypes
    estado = ctypes.c_int()
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(estado))
    return estado.value in (2, 3)


# Tela cheia nestes é vídeo ou apresentação, não jogo: a IA volta assim que sair
_NAO_JOGOS = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "vlc", "mpc-hc64", "mpc-be64", "potplayermini64",
              "applicationframehost", "video.ui", "microsoft.media.player", "spotify", "netflix", "powerpnt", "explorer",
              "searchhost", "startmenuexperiencehost", "shellexperiencehost", "lockapp", "claude", "discord", "code",
              "obs64", "textinputhost", "nvidia overlay", "gamebar", "pythonw", "python"}


def _jogo_na_tela(todas: bool = False) -> tuple[int, float] | None:
    """(processo, quando abriu) do jogo que cobre a tela; todas: olha também as janelas de trás."""
    import ctypes
    from ctypes import wintypes
    import psutil
    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = wintypes.HWND
    u.MonitorFromWindow.restype = wintypes.HANDLE
    u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    u.IsWindowVisible.argtypes = [wintypes.HWND]

    class Info(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("tela", wintypes.RECT), ("util", wintypes.RECT), ("f", wintypes.DWORD)]

    def ver(h):
        if not h or not u.IsWindowVisible(h) or u.GetWindowLongW(h, -16) & 0x00C00000 == 0x00C00000 \
                or u.GetWindowLongW(h, -20) & 0x80:  # com barra de título ou janela auxiliar
            return None
        r, i, pid = wintypes.RECT(), Info(n=ctypes.sizeof(Info)), wintypes.DWORD()
        u.GetWindowRect(h, ctypes.byref(r))
        u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(i))
        t = i.tela
        if r.left > t.left or r.top > t.top or r.right < t.right or r.bottom < t.bottom:
            return None
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        try:
            p = psutil.Process(pid.value)
            return None if p.name().lower().removesuffix(".exe") in _NAO_JOGOS else (pid.value, p.create_time())
        except psutil.Error:
            return None
    achado = ver(u.GetForegroundWindow())
    if achado or not todas:
        return achado
    lista = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        lista.append(h)
        return True
    u.EnumWindows(cb, 0)
    return next((a for a in map(ver, lista) if a), None)


def _aberto(jogo: tuple[int, float]) -> bool:
    import psutil
    try:  # a hora de abertura evita confundir com outro programa que reusou o número
        return psutil.Process(jogo[0]).create_time() == jogo[1]
    except psutil.Error:
        return False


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
        self.whisper: ouvido.Whisper | None = None
        self.cerebro: Cerebro | None = None
        self.fala = None  # voz das respostas (Piper)
        self._audio: queue.Queue = queue.Queue()
        self._sobra: collections.deque = collections.deque()  # áudio da interrupção, para reouvir inteiro
        self._interrompido = False
        self._nivel_voz = 1200.0  # volume da voz da pessoa neste microfone (vai aprendendo)
        self._meio = None  # (áudio, prazo) de uma frase que ficou pela metade
        self._em_silencio = False
        self._evitar_ate = 0.0  # até quando não usar o microfone escolhido (falhou)
        self._mic_ruim = ""
        self._tem_ia: bool | None = None
        self._cheia_desde: float | None = None
        self._limpou = False
        self._jogo = None  # (processo, abertura) do jogo; () = nenhum; None = ainda não olhou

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

    def alternar_ia(self):
        """Liga ou desliga só a IA; os gestos e as frases prontas continuam."""
        from . import config
        ligada = self.cfg["assistente"] = not self.cfg["assistente"]
        config.salvar(self.cfg)
        log.info("assistente com IA %s pelo menu", "ligado" if ligada else "desligado")
        if not ligada:
            texto = "Assistente com IA desligado"
        elif self._jogo:
            texto = "Assistente com IA ligado: volta quando o jogo fechar"
        else:
            texto = "Assistente com IA ligado"
        self.aviso.mostrar_voz("", texto, 4)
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
                if self.whisper and not self._parar.is_set() and (not self.cfg["voz"] or not self._quer_ia()):
                    self._soltar_ia()  # voz ou IA desligada, ou um jogo aberto: libera a placa
                self._parar.wait(0.2)
                continue
            try:
                if self._quer_ia():
                    self._preparar_ia()
                else:
                    self._soltar_ia()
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

    # --- assistente (Whisper + IA) ------------------------------------------
    def _em_jogo(self) -> bool:
        """Com um jogo aberto, a placa de vídeo é dele: a IA só volta quando ele fechar.

        Vídeo em tela cheia também tira a IA, mas ela volta ao sair da tela cheia."""
        agora = time.monotonic()
        if self._jogo and _aberto(self._jogo):
            return True
        if self._jogo is None and not self.whisper:  # abrindo o app com um jogo já aberto: nem carrega
            self._jogo = _jogo_na_tela(True) or ()
            if self._jogo:
                return True
        self._jogo = ()
        if not _tela_cheia():
            self._cheia_desde = None
            return False
        self._cheia_desde = self._cheia_desde or agora
        if agora - self._cheia_desde <= 5:
            return False
        self._jogo = _jogo_na_tela() or ()
        return True

    def _quer_ia(self) -> bool:
        if not self.cfg["assistente"] or self._em_jogo():
            return False
        if self._tem_ia is None:
            self._tem_ia = ouvido.disponivel()
        return self._tem_ia

    def _preparar_ia(self):
        if self.whisper:
            return
        self.aviso.mostrar_voz("", "Preparando o assistente...", 30)
        if self.comandos is None:
            self._criar_comandos()
        self.whisper = ouvido.Whisper()
        self.cerebro = Cerebro(self.cfg, self.comandos, self._ativa,
                               lambda texto: self.aviso.mostrar_voz("", texto, 6))
        if self.comandos.tela is None:
            from .tela import Tela
            self.comandos.tela = Tela(self.aviso, self.comandos)
            from .conversa import Conversa
            self.comandos.conversa = Conversa(self.comandos, self.comandos.tela)
        if self.cerebro.preparar():
            self.cerebro.carregar()
        else:
            log.warning("IA local indisponível: só as frases prontas")
            self.cerebro = None
        if self.fala is None:
            try:
                from .fala import Fala
                self.fala = Fala()
            except Exception:
                log.exception("sem a voz das respostas: só o aviso escrito")
        self._rapidas = {ouvido.simplificar(f): f for f in self.comandos.tabela}
        log.info("assistente pronto (IA: %s)", bool(self.cerebro))

    def _soltar_ia(self):
        if self.whisper:
            log.info("assistente fora da placa de vídeo")
            if self.cerebro:
                self.cerebro.descarregar()
            self.whisper = self.cerebro = None
            import gc
            gc.collect()
        elif self._jogo and not self._limpou:  # o app abriu com o jogo na tela: a IA pode ter ficado carregada
            descarregar(self.cfg)
        self._limpou = True

    def tratar_fala(self, audio, agora: float, final: bool = False):
        if self._meio and not final:  # continuação da frase que ficou pela metade
            audio = np.concatenate([self._meio[0], audio])
            self._armado_ate = agora + 1
        self._meio = None
        texto = self.whisper.transcrever(audio)
        if not texto:
            return
        pedido = ouvido.separar_ativacao(texto)
        if pedido is None and self._interrompido:
            pedido = ouvido.depois_da_ativacao(texto)
        if self._interrompido and ouvido.so_parar(pedido or texto):
            self._interrompido = False
            if self.comandos.pendente:  # "não", "para" por cima da pergunta: não faz
                self.comandos.pendente = None
                self._armado_ate = 0.0
                self.aviso.mostrar_voz(f'"{texto}"', "Cancelado")
            return  # só queria silêncio
        self._interrompido = False
        if pedido is None:
            tela = self.comandos.tela
            if agora >= self._armado_ate:
                # Com números na tela, "sete" vale sem "computador"; conversa comum é ignorada
                if not (tela and tela.modo and tela.e_escolha(texto)):
                    return
            pedido = texto
        if not ouvido.simplificar(pedido):
            self._armar(agora)
            return
        if not final and ouvido.simplificar(pedido) not in self._rapidas and ouvido.incompleta(pedido):
            self._meio = (audio, time.monotonic() + ESPERA_RESTO_S)
            self._armado_ate = agora + ESPERA_RESTO_S + 1
            self.aviso.mostrar_voz(f'"{pedido}"', "Pode continuar...", ESPERA_RESTO_S)
            return
        self._armado_ate = 0.0
        self._nivel_voz += 0.3 * (float(np.percentile(eco.niveis(audio * 32768.0), 75)) - self._nivel_voz)
        self.aviso.mostrar_voz(f'"{pedido}"', "...", 20)
        resposta = self.atender(pedido)
        self.aviso.mostrar_voz(f'"{pedido}"', resposta, min(12.0, 4 + len(resposta) / 18))
        if self.fala and self.cfg["falar_respostas"] and not self._em_silencio:
            if self._falar(resposta) and not self.comandos.pendente:
                self._armado_ate = time.monotonic() + 8  # interrompeu: o que vier é para ele
                return
        if self.comandos.pendente:
            self._armado_ate = time.monotonic() + 15
        elif self._pediu_algo(resposta):  # perguntou algo: a resposta não precisa de "computador"
            self._armado_ate = time.monotonic() + 10

    @staticmethod
    def _pediu_algo(resposta: str) -> bool:
        return "?" in resposta or bool(re.search(r"\b(me diga|me fale|diga |preciso saber|não entendi)", resposta, re.I))

    def _falar(self, resposta: str) -> bool:
        """Fala a resposta ouvindo o microfone. True se a pessoa falou por cima.

        O eco da própria voz é subtraído; se sobrar fala de alguém, ele se cala e o
        que a pessoa disse vira o próximo pedido."""
        from .fala import para_falar
        calar = threading.Event()
        dita = f"{resposta} {para_falar(resposta)}"
        ultimos: collections.deque = collections.deque([bytes(TAXA // 5)] * JANELA, maxlen=JANELA)
        while not self._audio.empty():  # o que chegou enquanto pensava
            ultimos.append(self._audio.get_nowait())
        self.fala.tocado.clear()
        t = threading.Thread(target=self.fala.falar, daemon=True, args=(
            resposta, self.cfg["volume_fala"], lambda: self._ativa() and not calar.is_set()))
        t.start()
        novos, seguidas, terminou, pessoa = 0, 0, None, False
        while True:
            if not t.is_alive():
                terminou = terminou or time.monotonic()
                if time.monotonic() - terminou > 0.6:  # o som ainda leva um tempo para chegar ao microfone
                    break
            novos += self._receber(ultimos)
            if novos < 3:
                continue
            novos = 0
            limpo = self._sem_eco(ultimos)
            fortes = self._da_pessoa(limpo, ultimos)
            if fortes[-10:].sum() < 3:
                seguidas = 0
                continue
            texto = self.whisper.transcrever((limpo / 32768.0).astype(np.float32))
            forte = fortes[-15:].sum() >= 5
            if ouvido.eh_da_pessoa(texto, dita, forte):
                seguidas += 1
                if seguidas >= 2 or (forte and len(texto.split()) >= 3):
                    pessoa = True
                    break
            else:
                seguidas = 0
        calar.set()
        t.join(2)
        if pessoa:
            fim = time.monotonic() + 0.5  # espera o resto do eco passar, para subtrair também
            while time.monotonic() < fim:
                self._receber(ultimos)
            limpo = self._sem_eco(ultimos)
            quais = np.flatnonzero(self._da_pessoa(limpo, ultimos))
            comeco = 0
            if len(quais):  # só a última fala: antes dela pode haver resto de eco
                pulos = np.flatnonzero(np.diff(quais) > 6)
                comeco = max(0, int(quais[pulos[-1] + 1] if len(pulos) else quais[0]) - 3)
            x = np.clip(limpo[comeco * ouvido.BLOCO:], -32000, 32000).astype(np.int16)
            self._sobra.extend(x[k:k + ouvido.BLOCO].tobytes() for k in range(0, len(x), ouvido.BLOCO))
            self._interrompido = True
            log.info("fala interrompida")
        return pessoa

    def _receber(self, ultimos) -> int:
        novos = 0
        try:
            bloco = self._audio.get(timeout=0.1)
            while True:
                ultimos.append(bloco)
                novos += 1
                bloco = self._audio.get_nowait()
        except queue.Empty:
            return novos

    def _sem_eco(self, ultimos):
        mic = np.frombuffer(b"".join(ultimos), np.int16)
        return eco.limpar(mic, self.fala.ultimos((len(mic) + eco.ATRASO_MAX) / TAXA))

    def _da_pessoa(self, limpo, ultimos):
        """Quais blocos de 0,1 s têm som que não é eco nem o ruído do quarto."""
        sobra = eco.niveis(limpo)
        bruto = eco.niveis(np.frombuffer(b"".join(ultimos), np.int16).astype(np.float64))
        com_som = sobra[bruto > 1]
        piso = float(np.percentile(com_som, 15)) if len(com_som) else 0.0
        return (sobra > max(min(600.0, max(150.0, 0.25 * self._nivel_voz)), 2.0 * piso)) & (sobra > 0.45 * bruto)

    def atender(self, pedido: str) -> str:
        simples = ouvido.simplificar(pedido)
        self._em_silencio = False
        if self.comandos.pendente:
            if simples in ("confirma", "confirmo", "sim", "pode", "confirmar", "envia", "pode enviar", "pode mandar", "manda",
                           "sim confirma", "sim pode enviar", "sim pode mandar", "isso confirma"):
                return self.comandos.confirmar()
            self.comandos.pendente = None
            if simples in ("cancela", "cancelar", "nao", "deixa"):
                return "Cancelado"
        if self.comandos.tela:
            resposta = self.comandos.tela.atender(pedido)
            if resposta and resposta.startswith("Não achei") and self.cerebro and " e " in f" {simples} ":
                # "clica em X e escreve Y": clica primeiro, o resto é outro pedido
                primeiro, resto = re.split(r"\s*,?\s+e\s+", pedido, maxsplit=1)
                clicou = self.comandos.tela.atender(primeiro)
                if clicou and clicou.startswith("Cliquei"):
                    time.sleep(0.4)
                    depois = self.atender(resto)
                    self._em_silencio = False
                    return f"{clicou}. {depois}"
                resposta = clicou if clicou and not clicou.startswith("Não achei") else None
            if resposta is not None:
                self._em_silencio = resposta.startswith(("Cliquei", "Pronto", "Aproximei"))
                return resposta
        if simples in self._rapidas:  # frase pronta: na hora, sem a IA
            resposta = self.comandos.executar(self._rapidas[simples])
            if self.cerebro:
                self.cerebro.anotar(pedido, resposta)
            # Comando rápido não fala, a não ser que algo tenha dado errado
            self._em_silencio = not resposta.startswith(("Não ", "Nenhuma "))
            return resposta
        relogio = hora_ou_data(simples)
        if relogio:
            return relogio
        if not self.cerebro:
            return "Não entendi"
        try:
            return self.cerebro.pedir(pedido)
        except SemIA:
            log.exception("IA local não respondeu")
            return "A IA local não respondeu. Tente de novo"

    def _armar(self, agora: float):
        self._armado_ate = agora + ESPERA_COMANDO_S
        if self.cfg["som"]:
            from . import som
            som.tocar("midia")
        self.aviso.mostrar_voz("", "Pode falar...", ESPERA_COMANDO_S)

    def _criar_comandos(self):
        self.comandos = Comandos(self.cfg, listar_programas(), lambda: self.definir(False),
                                 self.servico.desligar_emergencia)

    # --- simples (Vosk) -------------------------------------------------------
    def _preparar(self):
        if self._modelo is not None:
            return
        import vosk
        vosk.SetLogLevel(-1)
        self.aviso.mostrar_voz("", "Preparando a voz...", 10)
        modelo = vosk.Model(garantir_modelo_voz())
        if self.comandos is None:
            self._criar_comandos()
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
        audio = self._audio = queue.Queue(maxsize=300)
        self._sobra.clear()
        self._meio, self._interrompido = None, False

        recebidos = [0]  # contado na chegada: vale mesmo com o laço ocupado pensando ou falando

        def chegou(dados, _n, _t, _estado):
            recebidos[0] += 1
            try:
                audio.put_nowait(bytes(dados))
            except queue.Full:
                pass
        sd._terminate()  # reabre a lista de microfones (pode ter plugado outro)
        sd._initialize()
        com_ia = self.whisper is not None
        falas = ouvido.Falas()
        rec = None if com_ia else self.novo_reconhecedor()
        conferir = time.monotonic() + 2
        escolhido = self.cfg["microfone"]
        numero = microfones().get(escolhido) if escolhido else None
        if numero is not None and escolhido == self._mic_ruim and time.monotonic() < self._evitar_ate:
            numero = None
        inicio = 'Ouvindo. Diga "computador" e o comando'
        if escolhido and numero is None:
            log.warning("microfone escolhido sem sinal ou desconectado; usando o padrão")
            inicio = f"{escolhido} sem sinal. Usando o microfone padrão"
        with sd.RawInputStream(device=numero, samplerate=TAXA, blocksize=TAXA // 10, dtype="int16", channels=1, callback=chegou):
            log.info("ouvindo: %s", escolhido if numero is not None else "microfone padrão")
            self.aviso.mostrar_voz("", inicio, 4)
            espera = 10.0  # fone Bluetooth leva alguns segundos para abrir o microfone
            medir = 0.0  # começa a medir no primeiro áudio
            while self._ativa() and self.cfg["microfone"] == escolhido:
                try:
                    bloco = self._sobra.popleft() if self._sobra else audio.get(timeout=espera)
                    espera = 4.0
                except queue.Empty:
                    if numero is not None:
                        self._trocar_mic(escolhido)
                        return
                    raise RuntimeError("o microfone parou de responder")
                passou = time.monotonic() - medir
                if not medir or passou >= 10:
                    # Deviam chegar 10 blocos por segundo; menos de 6 já corta as palavras
                    if medir and numero is not None and recebidos[0] < 6 * passou:
                        self._trocar_mic(escolhido)
                        return
                    recebidos[0], medir = 0, time.monotonic()
                if time.monotonic() >= conferir and not falas.falando:
                    conferir = time.monotonic() + 2
                    if self._quer_ia() != com_ia:
                        return  # entrou ou saiu de um jogo: troca de motor
                if com_ia:
                    if self.comandos.tela:
                        self.comandos.tela.conferir_prazo()
                    antes = falas.falando
                    fala = falas.bloco(bloco)
                    if falas.falando and not antes and time.monotonic() < self._armado_ate:
                        self._armado_ate += 15  # já começou a falar: não perde o prazo no meio
                    if fala is not None:
                        self.tratar_fala(fala, time.monotonic())
                    elif self._meio and not falas.falando and time.monotonic() > self._meio[1]:
                        self._armado_ate = time.monotonic() + 1
                        self.tratar_fala(self._meio[0], time.monotonic(), final=True)  # não continuou
                    continue
                if rec.AcceptWaveform(bloco):
                    self.tratar(json.loads(rec.Result()), time.monotonic())

    def _trocar_mic(self, nome: str):
        """O microfone escolhido está falhando (comum em Bluetooth): usa o padrão por
        pelo menos 5 min (volta a tentar quando o áudio for reaberto depois disso)."""
        log.warning("áudio falhando em %s; usando o microfone padrão", nome)
        self._mic_ruim, self._evitar_ate = nome, time.monotonic() + 300

    def tratar(self, resultado: dict, agora: float):
        tipo, frase = interpretar(resultado, agora < self._armado_ate)
        if tipo == "nada":
            return
        if tipo == "ativou":
            self._armar(agora)
            return
        self._armado_ate = 0.0
        texto = self.comandos.executar(frase)
        limpa = frase.replace("[unk]", "...")
        self.aviso.mostrar_voz(f'"{limpa}"', texto or "Não entendi")
