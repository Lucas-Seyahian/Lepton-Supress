@echo off
rem Instala (o actualiza) Lepton Supress para este usuario. No necesita permisos de administrador.
title Lepton Supress - Instalacion
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0programa\instalacion\instalar.ps1" %*
if errorlevel 1 pause
