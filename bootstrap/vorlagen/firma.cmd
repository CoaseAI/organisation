@echo off
setlocal
rem Befehl der Firma. Alle Pfade haengen am Ort dieser Datei.
set "FIRMA=%~dp0"
if "%FIRMA:~-1%"=="\" set "FIRMA=%FIRMA:~0,-1%"
set "PYTHON=%FIRMA%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
set "COASE_HOME=%FIRMA%"
"%PYTHON%" "%FIRMA%\geruest\plattformen\cli.py" %*
exit /b %ERRORLEVEL%
