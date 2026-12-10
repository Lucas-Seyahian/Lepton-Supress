@echo off
rem Desinstala Lepton Supress de este usuario. No necesita permisos de administrador.
title Lepton Supress - Desinstalacion
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0programa\instalacion\desinstalar.ps1" %*
if errorlevel 1 pause
