@echo off
cd /d "%~dp0"
venv\Scripts\python.exe tests\test_all.py
venv\Scripts\python.exe tests\test_phase4.py
venv\Scripts\python.exe tests\test_contributions.py
pause
