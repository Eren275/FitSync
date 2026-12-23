@echo off
cd /d "%~dp0"
echo FITSYNC - webcam + Bluetooth. Stand 2-3 m from the laptop.
venv\Scripts\python.exe run_all.py --show
pause
