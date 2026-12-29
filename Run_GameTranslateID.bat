@echo off
cd /d "%~dp0"
start "" pythonw "%~dp0main.py"
if errorlevel 1 (
    python "%~dp0main.py"
    pause
)
