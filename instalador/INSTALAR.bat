@echo off
setlocal
title Camera do Sebo - instalar
set "APP=%LOCALAPPDATA%\Camera do Sebo\app"
if not exist "%~dp0arquivos\python\python.exe" (
  echo.
  echo   Primeiro extraia o arquivo zip: clique nele com o botao direito
  echo   e escolha "Extrair tudo". Depois abra o INSTALAR da pasta extraida.
  echo.
  pause
  exit /b 1
)
echo.
echo   Instalando a Camera do Sebo. Leva cerca de um minuto.
echo.
if exist "%APP%\python\python.exe" "%APP%\python\python.exe" "%APP%\programa\programa.py" --sair
robocopy "%~dp0arquivos" "%APP%" /MIR /R:3 /W:2 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
  echo   Nao consegui copiar os arquivos. Reinicie o PC e tente de novo.
  pause
  exit /b 1
)
copy /y "%~dp0DESINSTALAR.bat" "%LOCALAPPDATA%\Camera do Sebo\" >nul
"%APP%\python\python.exe" "%APP%\programa\instalar.py"
echo.
echo   Pronto. O painel abre no navegador em alguns segundos.
timeout /t 6 >nul
