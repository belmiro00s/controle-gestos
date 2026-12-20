@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Controle por Gestos: instalacao ===
echo.

set "PYV="
for %%v in (3.12 3.13 3.11 3.10) do (
  if not defined PYV (
    py -%%v --version >nul 2>&1 && set "PYV=%%v"
  )
)
if not defined PYV (
  echo Nao encontrei o Python 3.10 a 3.13.
  where winget >nul 2>&1 || goto sem_python
  choice /m "Instalar o Python 3.12 agora pelo winget"
  if errorlevel 2 goto sem_python
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements || goto sem_python
  echo.
  echo Python instalado. Feche esta janela e rode instalar.bat de novo.
  pause
  exit /b 0
)
echo Usando Python %PYV%.

if not exist ".venv\Scripts\python.exe" (
  echo Criando o ambiente virtual em .venv ...
  py -%PYV% -m venv .venv || goto erro
)

echo Instalando as bibliotecas - pode levar alguns minutos...
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto erro
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto erro

echo Baixando o modelo de gestos - unica vez que o app usa a internet...
".venv\Scripts\python.exe" -m gestos.modelo || goto erro

echo.
echo Pronto! Abra o app com iniciar.bat. Ele fica no icone da bandeja do Windows.
echo Para abrir sozinho ao ligar o PC: bandeja, Configuracoes, "Iniciar com o Windows".
pause
exit /b 0

:sem_python
echo Instale o Python 3.12 em https://www.python.org/downloads/ e rode este arquivo de novo.
pause
exit /b 1

:erro
echo.
echo Algo deu errado. Veja a mensagem acima.
pause
exit /b 1
