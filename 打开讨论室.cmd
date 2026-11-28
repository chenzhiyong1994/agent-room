@echo off
setlocal
cd /d "%~dp0"
python server.py --port 8766 --open-browser
if errorlevel 1 pause
