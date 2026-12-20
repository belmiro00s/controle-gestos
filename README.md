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

## Segurança

- O botão do mouse é solto se a mão sumir, se o app travar ou se ele fechar.

## Dicas

- Use **Calibrar (30 s)** na bandeja para ajustar a área de alcance e a pinça ao seu jeito.
- A **Janela de teste** (bandeja) mostra a câmera, os pontos da mão e os valores da pinça.
- Configurações: `%APPDATA%\ControleGestos\config.json`. Registro de erros: `registro.log`, na mesma pasta.
