@echo off
rem Abre a Yara sem internet. Antes da primeira vez, siga o offline\README.md
title Yara offline
cd /d "%~dp0.."
set YARA_MODO=offline
set PORTA=8600
set PY=%USERPROFILE%\.venvs\yara\Scripts\python.exe
if not exist "%PY%" set PY=python

netstat -ano | findstr /r /c:":%PORTA% .*LISTENING" >nul
if not errorlevel 1 (
  echo A Yara ja esta aberta. Abrindo no navegador...
  start "" http://localhost:%PORTA%
  exit /b
)

rem Sem o Ollama ligado, a Yara abre mas falha na primeira pergunta
curl -s -m 3 -o nul http://localhost:11434/api/version
if errorlevel 1 (
  where ollama >nul 2>nul
  if errorlevel 1 (
    echo ATENCAO: a IA do aparelho, o Ollama, nao esta instalada. Veja o offline\README.md.
    echo A Yara vai abrir, mas so as respostas prontas vao funcionar.
  ) else (
    echo Ligando a IA do aparelho, o Ollama...
    start "Ollama" /min ollama serve
    timeout /t 5 /nobreak >nul
  )
)

echo Abrindo a Yara offline em http://localhost:%PORTA%
echo Deixe esta janela aberta enquanto usar. Para desligar, feche a janela.
"%PY%" -m streamlit run app.py --server.port %PORTA% --server.address localhost --server.headless false --server.showEmailPrompt false
echo.
echo A Yara foi desligada. Se apareceu algum erro acima, tire uma foto desta janela.
pause
