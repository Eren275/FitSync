@echo off
cd /d "%~dp0"
if exist venv\Scripts\python.exe venv\Scripts\python.exe -c "" 2>nul || rmdir /s /q venv 2>nul
if not exist venv\Scripts\python.exe py -3.12 -m venv venv 2>nul
if not exist venv\Scripts\python.exe py -3.11 -m venv venv 2>nul
if not exist venv\Scripts\python.exe py -3.10 -m venv venv 2>nul
if not exist venv\Scripts\python.exe uv venv --seed --python 3.12 venv 2>nul
if not exist venv\Scripts\python.exe (
  echo Python 3.10, 3.11 or 3.12 was not found. Install Python 3.12 from python.org, then run this file again.
  pause
  exit /b 1
)
venv\Scripts\python.exe -m pip --version >nul 2>nul || venv\Scripts\python.exe -m ensurepip
venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo INSTALL FAILED. Read the message above.
) else (
  echo Install finished. Double-click run_real.bat, or run_demo.bat without a camera.
)
pause
