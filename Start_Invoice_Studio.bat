@echo off
cd /d "%~dp0"
echo Starting Invoice PDF Studio at http://127.0.0.1:8765 ...
python app_server.py
pause
