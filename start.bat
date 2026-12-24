@echo off
rem Double-click to start DashGen. Close this window to stop it.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Open
pause
