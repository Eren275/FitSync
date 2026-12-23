@echo off
cd /d "%~dp0"
echo FITSYNC with the Unity AR window. Show the printed marker to the camera.
venv\Scripts\python.exe run_all.py --ar
pause
