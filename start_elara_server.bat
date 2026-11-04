@echo off
cd /d C:\ELARA
call C:\ELARA\.venv\Scripts\activate.bat
set ELARA_HOST=0.0.0.0
set ELARA_PORT=8001
python -m elara.pc_server
