# Controle por Gestos

Controla o mouse e a mídia do Windows 10/11 com gestos da mão na webcam.
Tudo roda no seu PC: nenhuma imagem é salva ou enviada. A internet só é usada
na instalação (bibliotecas e modelo de gestos).

## Instalar e abrir

Precisa de Windows 10/11 e uma webcam.

1. Baixe o projeto: no GitHub, botão **Code → Download ZIP**, e extraia numa pasta (ou `git clone`).
2. Dê dois cliques em `instalar.bat`. Se não houver Python 3.10–3.13, ele oferece instalar o 3.12 pelo winget (ou instale por python.org) e você roda o `instalar.bat` de novo.
3. Dê dois cliques em `iniciar.bat`. O app fica no ícone da bandeja, perto do relógio.

### Iniciar com o Windows

Por padrão o app só abre pelo `iniciar.bat`. Para ele abrir sozinho ao entrar no Windows (escondido na bandeja, no modo inativo):

- bandeja → Configurações → aba Geral → marque "Iniciar com o Windows" → Salvar.
- Para parar, desmarque a mesma opção.

Isso grava a entrada `ControleGestos` em `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. Se mover a pasta do app, desmarque e marque de novo para atualizar o caminho.

## Gestos

### Ativar

| Gesto | Ação |
|---|---|
| 🖐️ Palma aberta por 1 s | Ativa o modo **Mídia** por 5 s (renovados a cada gesto) |
| ☝️ Só o indicador levantado por 0,5 s, com o modo Mídia ativo | Entra no modo **Mouse** |

### Modo Mídia (ícone amarelo)

| Gesto | Ação |
|---|---|
| ✊ Punho | Play/pause |
| 👍 Joinha para cima | Volume + (segure para continuar subindo) |
| 👎 Joinha para baixo | Volume − (segure para continuar descendo) |
| ✌️ V | Próxima faixa |
| 🤏 Pinça, subindo ou descendo a mão | Ajuste fino do volume |
| 🤟 "Eu te amo" (polegar, indicador e mínimo) | Mudo / som ligado |
| 🤙 Hang loose (só polegar e mínimo) | Abre o programa escolhido em Configurações → Gestos de mídia |
| ✋ Palma deslizando rápido para o lado | Troca de janela (Alt+Tab) |

Os gestos valem com confiança mínima de 70%, depois de 0,4 s parados, e há 1 s
de intervalo entre comandos. O volume não espera esse intervalo.

### Modo Mouse (ícone verde)

| Gesto | Ação |
|---|---|
| Mover a mão | O cursor segue a base do indicador |
| 🤏 Pinça rápida (polegar + indicador) | Clique |
| 🤏🤏 Duas pinças seguidas | Clique duplo |
| 🤏 Pinça segurada por mais de 0,4 s | Arrastar (abra os dedos para soltar) |
| Pinça de polegar + dedo médio | Botão direito |
| ✌️ Indicador e médio levantados, subindo ou descendo a mão | Rolar a página |
| 🖐️ Palma aberta | Congela o cursor (descanso) |
| ✊ Punho por 1 s | Sai do modo Mouse |
| Mão fora da câmera por 10 s | Sai do modo Mouse |

### Teclado e mouse físico

| Atalho | Ação |
|---|---|
| **Ctrl+Alt+G** | Desliga a câmera e o controle na hora (apertar de novo liga) |
| Mexer no mouse físico | Pausa o modo Mouse por 2 s |

Você pode trocar a ação de cada gesto do modo Mídia em **Configurações → Gestos de mídia**.

## Voz

Ligue em bandeja → **Controle por voz** (vem desligado). Diga **"computador"** e o
comando, tudo junto ("computador, abre o navegador"), ou só "computador", espere o
sinal e fale. Sem essa palavra nada é executado. O reconhecimento roda no seu PC: o
áudio não é gravado nem enviado.

### Assistente com IA local (opcional)

Para desligar só a IA e liberar a placa de vídeo, clique com o botão direito no ícone da bandeja e
desmarque **Assistente com IA**. Os gestos e as frases prontas continuam funcionando.

Com placa NVIDIA de 10 GB ou mais, rode `instalar_ia.bat` (baixa uns 12 GB). A voz passa
a usar o Whisper e uma IA que roda no seu PC, pelo Ollama, e entende frases livres:

- "computador, abre o YouTube e procura uma receita de bolo"
- "computador, abaixa um pouco o som e fecha o Discord"
- "computador, abre o bloco de notas e escreve: comprar pão"
- "computador, que horas são?"

Ela responde em voz alta (dá para desligar em Configurações → Voz). Nos comandos rápidos,
como "pausa", só aparece o aviso. Para interromper,
é só falar qualquer coisa por cima: ela para e atende o que você disse, sem precisar de "computador"
("para" ou "chega" só a calam). Funciona também com o som nas caixas, porque o app tira a voz dela do
microfone. Se a frase ficar pela metade ("abre o..."), ela espera
mais 4 s pelo resto.

Quando a IA quer apertar Enter ou Delete, ela espera você dizer "confirma". Com um jogo
em tela cheia, a IA sai da placa de vídeo e ficam só as frases prontas abaixo. Ela só volta quando o
jogo fecha.

### Clicar por voz (com o assistente)

| Diga | O que faz |
|---|---|
| "clica em Salvar" | Clica no botão, link, aba ou campo com esse nome na janela da frente |
| "clique duplo em ...", "clique direito em ..." | O mesmo, com outro clique |
| "mostra os números", depois "sete" | Numera tudo que é clicável e clica no escolhido |
| "mostra a grade", depois "cinco", "clica" | Divide a tela em 9 e vai aproximando: para jogos e programas que não informam os botões |
| "esconde" | Tira os números ou a grade (somem sozinhos em 30 s) |

Com os números na tela não precisa dizer "computador" antes. Botões como Enviar, Excluir
e Comprar esperam um "confirma" (a grade não sabe o que há embaixo, então clica direto).
O app lê só nome e posição dos itens: não fotografa a tela.

### Fazer coisas dentro de qualquer programa (com o assistente)

| Diga | O que faz |
|---|---|
| "acha a Ana no WhatsApp", "toca Aquarela no Spotify" | Clica no item se estiver à vista; se não, usa a pesquisa do programa e abre o resultado |
| "vai nas configurações e liga o modo escuro" | Faz os passos em ordem, lendo o que aparece na janela |
| "coloca Recife no campo cidade e salva" | Preenche campos (menos os de senha) |
| "manda mensagem pra Maria dizendo que eu chego em dez minutos" | Abre a conversa, escreve e pergunta. **Só envia depois do "confirma"** |

Antes de escrever, confere se a conversa aberta é a da pessoa certa e não mexe em rascunhos que já
existam. Se houver mais de um contato parecido, pergunta qual. Se você mudar de janela, ele para.
Funciona nos programas que informam ao Windows o que há na tela; jogos, em geral, não informam.

### Frases prontas

| Para | Diga |
|---|---|
| Programas | "abre o ..." ou "vai para o ...": navegador, calculadora, explorador, bloco de notas, configurações, fotos |
| Programas com nome em inglês | cromo (Chrome), discorde (Discord), estime (Steam), zape (WhatsApp), músicas (Spotify), filmes (Stremio) |
| Janelas | fecha a janela, minimiza, maximiza, restaura, minimiza tudo, troca de janela, janela para a esquerda/direita, outro monitor, menu iniciar, bloqueia a tela |
| Mídia | pausa, toca, próxima, anterior, mudo, aumenta o volume, abaixa o volume, volume trinta |
| Edição | copia, cola, recorta, desfaz, refaz, salva, seleciona tudo, procura, apaga, apaga a palavra |
| Teclas | enter, escape, espaço, próximo campo, seta para cima/baixo/esquerda/direita |
| Navegador | nova aba, fecha a aba, reabre a aba, próxima aba, aba anterior, atualiza, volta, avança, tela cheia, aumenta/diminui o zoom |
| Mouse | clica, clique duplo, clique direito, sobe, desce, topo da página, fim da página |
| Desligar | para de ouvir (só a voz), desliga tudo (igual a Ctrl+Alt+G) |

O microfone é escolhido em Configurações → Voz. Um headset ajuda bastante. Para ver o que o app entende, sem executar nada:
`.venv\Scripts\python.exe diagnostico_voz.py`

## Segurança

- O botão do mouse é solto se a mão sumir, se o app travar ou se ele fechar.

## Dicas

- Use **Calibrar (30 s)** na bandeja para ajustar a área de alcance e a pinça ao seu jeito.
- A **Janela de teste** (bandeja) mostra a câmera, os pontos da mão e os valores da pinça.
- Configurações: `%APPDATA%\ControleGestos\config.json`. Registro de erros: `registro.log`, na mesma pasta.
