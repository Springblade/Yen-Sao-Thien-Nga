@echo off
cd /d "%~dp0"
if not exist .venv (py -m venv .venv)
call .venv\Scripts\activate
python -m pip install -r backend\requirements.txt
if exist config.bat call config.bat
if not defined THIENNGA_ADMIN_PIN set THIENNGA_ADMIN_PIN=123456
echo.
echo Website: http://localhost:8000
echo Admin:   http://localhost:8000/admin
echo PIN mac dinh: 123456 - Hay doi truoc khi su dung that.
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
pause
