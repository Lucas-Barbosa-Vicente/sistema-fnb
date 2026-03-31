@echo off
title Sistema F&B
color 0A
echo.
echo  ========================================
echo    Sistema F^&B - Iniciando...
echo  ========================================
echo.

cd /d "%~dp0"

echo  Iniciando servidor...
start /B python main.py

echo  Aguardando servidor subir...
timeout /t 3 /nobreak > nul

echo  Abrindo no navegador...
start http://localhost:3000

echo.
echo  Sistema rodando! Nao feche esta janela.
echo  Para encerrar, feche esta janela.
echo.
pause
