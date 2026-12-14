@echo off
rem Abre la ventana de PRUEBA "limpiar lo que escucho" de Lepton Supress (sin consola).
rem Es aparte de la app principal: no la cierra ni la cambia.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo No encontre el entorno de Python del proyecto ^(.venv^). Avisale al coordinador.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m lepton_supress.llamada
