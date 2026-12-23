@echo off
setlocal
title Camera do Sebo - desinstalar
set "APP=%LOCALAPPDATA%\Camera do Sebo\app"
echo.
echo   Isto remove o programa. As fotos em "Fotos do Sebo" continuam no PC.
echo.
choice /c SN /m "  Desinstalar"
if errorlevel 2 exit /b
if exist "%APP%\python\python.exe" (
  "%APP%\python\python.exe" "%APP%\programa\programa.py" --sair
  "%APP%\python\python.exe" "%APP%\programa\instalar.py" --tirar
)
rmdir /s /q "%APP%"
echo   Programa removido.
pause
