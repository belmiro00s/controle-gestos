@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Assistente de voz com IA local (opcional) ===
echo.
echo Precisa de placa NVIDIA com pelo menos 10 GB de memoria.
echo Vai instalar o Ollama e baixar cerca de 12 GB.
echo.
choice /m "Continuar"
if errorlevel 2 exit /b 0
if not exist ".venv\Scripts\python.exe" (
  echo Rode instalar.bat primeiro.
  pause
  exit /b 1
)
where nvidia-smi >nul 2>&1 || (
  echo Nao encontrei uma placa NVIDIA neste PC. A voz simples continua funcionando sem isso.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements-ia.txt || goto erro
".venv\Scripts\python.exe" -m gestos.modelo --ia || goto erro

set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA%" (
  winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements || goto erro
  timeout /t 8 /nobreak >nul
)
"%OLLAMA%" pull qwen3.5:9b || goto erro
echo.
echo Pronto! Feche o app pela bandeja, abra iniciar.bat e ligue "Controle por voz".
pause
exit /b 0

:erro
echo.
echo Algo deu errado. Veja a mensagem acima.
pause
exit /b 1
