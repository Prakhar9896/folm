@echo off
title Stop FOLM Services
echo ===================================================
echo           Stopping FOLM Background Services
echo ===================================================
echo.

echo 1. Stopping Qdrant Vector DB...
taskkill /F /IM qdrant.exe >nul 2>&1

echo 2. Stopping FastAPI Backend and Hotkey Listener...
powershell -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*main:app*' -or $_.CommandLine -like '*desktop_app.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

echo.
echo ===================================================
echo [Success] All FOLM services stopped successfully!
echo ===================================================
timeout /t 3
