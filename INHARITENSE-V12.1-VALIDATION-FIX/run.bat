@echo off
setlocal
cd /d "%~dp0"
rem Local development launcher (SQLite on localhost).
set "APP_ENV=development"
set "DATABASE_URL="
set "INHARITENSE_DB_PATH="
set "HOST=127.0.0.1"
set "PORT=5000"
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul
    if errorlevel 1 (
        where python >nul 2>nul
        if errorlevel 1 (
            echo Python was not found. Install Python 3.10 or newer first.
            goto failed
        )
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo.
echo Open http://127.0.0.1:5000 in your browser.
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo INHARITENSE could not start. Review the error above.
pause
exit /b 1
