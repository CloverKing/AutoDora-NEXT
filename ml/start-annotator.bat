@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-annotator.ps1" -OpenBrowser %*
endlocal
