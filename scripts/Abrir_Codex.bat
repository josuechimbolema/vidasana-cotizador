@echo off
title Codex
echo Abriendo la consola de Codex desde C:\...
wsl.exe bash -lc "cd /mnt/c && exec codex"
if errorlevel 1 (
    echo.
    echo No se pudo iniciar Codex. Verifique que WSL y Codex esten disponibles.
    pause
)
