@echo off
echo ==================================================
echo             Starting FOLM Services
echo ==================================================
cd backend
venv\Scripts\python start_services.py
echo.
echo FOLM is now running in the background!
echo Press [Ctrl + Shift + Space] to toggle the search overlay.
echo Check your system tray for the FOLM icon.
echo ==================================================
timeout /t 5
