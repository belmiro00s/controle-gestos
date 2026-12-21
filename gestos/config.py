"""Configurações com valores padrão, salvas em %APPDATA%\\ControleGestos."""
import copy
import json
import os

PASTA = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ControleGestos")
ARQUIVO = os.path.join(PASTA, "config.json")

PADRAO = {
    "camera": 0,
    "tamanho_minimo_mao": 0.035,  # mãos menores que isso (longe) são ignoradas
    # Área central da câmera (imagem espelhada, 0..1) que cobre a tela inteira
    "regiao": {"x0": 0.20, "x1": 0.80, "y0": 0.15, "y1": 0.70},
    "so_monitor_principal": False,
    "sensibilidade": 0.8,       # >1 encolhe a área: menos movimento do braço
    "ponto_cursor": "base",       # "base" do indicador (estável) ou "ponta" (mais preciso, treme mais)
    "suavizacao": 1.5,            # One Euro min_cutoff (menor = mais suave, porém com mais atraso)
    "resposta": 0.015,           # One Euro beta (maior = menos atraso em movimento rápido)
    "zona_morta": 0.04,           # cursor parado só solta quando o dedo anda mais que isso (x tamanho da mão)
    # Pinça (distância polegar-dedo / tamanho da mão)
    "pinca_fecha": 0.28,
    "pinca_abre": 0.42,
    "pinca_congela": 0.45,        # congela o cursor quando a pinça começa a fechar
    "tempo_arrastar_s": 0.4,      # pinça mantida por mais que isso = arrastar
    "velocidade_rolagem": 8.0,    # "dentes" da roda por comprimento de mão
    "rolagem_invertida": False,
    "pausa_mouse_fisico_s": 2.0,
    "tempo_sair_punho_s": 1.0,
    "tempo_sem_mao_s": 10.0,
    "tempo_entrar_mouse_s": 0.5,
    # Modo Mídia
    "tempo_ativar_midia_s": 1.0,  # palma aberta por 1 s ativa
    "duracao_midia_s": 5.0,       # renovados a cada gesto
    "confianca_midia": 0.70,
    "estavel_midia_s": 0.4,
    "intervalo_midia_s": 1.0,     # entre comandos (o volume não espera)
    "repeticao_volume_s": 0.25,   # volume repete enquanto o joinha estiver mantido
    "passo_volume": 0.04,
    "volume_por_mao": 0.30,       # pinça: subir 1 comprimento de mão = +30%
    "acoes_midia": {
        "punho": "play_pause",
        "joinha_cima": "volume_mais",
        "joinha_baixo": "volume_menos",
        "v": "proxima",
        "eu_te_amo": "mudo",
        "hang_loose": "abrir_programa",
        "deslizar": "trocar_janela",
    },
    "programa": "",               # aberto pelo gesto "abrir programa" (vazio = pergunta nas Configurações)
    "deslizar_distancia": 0.25,   # palma andando de lado: fração da largura da imagem
    "deslizar_tempo_s": 0.5,      # ...dentro deste tempo
    "voz": False,                 # controle por voz ("computador, abre o navegador")
    "assistente": True,           # usa Whisper + IA local quando instalados (instalar_ia.bat)
    "falar_respostas": True,      # o assistente responde em voz alta
    "volume_fala": 0.8,
    "modelo_ia": "qwen3.5:9b",
    "microfone": "",              # nome do microfone da voz (vazio = padrão do Windows)
    "som": True,
    "tamanho_aviso": 1.6,         # tamanho do aviso no canto (1,0 = pequeno)
    "fps_inativo": 10,
    "fps_midia": 15,
    "fps_mouse": 30,
}


def carregar() -> dict:
    cfg = copy.deepcopy(PADRAO)
    try:
        with open(ARQUIVO, encoding="utf-8") as f:
            salvo = json.load(f)
        for k, v in salvo.items():
            if k in cfg and isinstance(cfg[k], dict) and isinstance(v, dict):
                cfg[k].update(v)
            elif k in cfg:
                cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg


def salvar(cfg: dict) -> None:
    os.makedirs(PASTA, exist_ok=True)
    temp = ARQUIVO + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(temp, ARQUIVO)
