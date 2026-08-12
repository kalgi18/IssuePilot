@echo off
REM Windows helper scripts for IssuePilot

if "%1"=="setup" goto setup
if "%1"=="api" goto api
if "%1"=="web" goto web
if "%1"=="test" goto test
if "%1"=="dev" goto dev
goto help

:setup
python -m venv .venv
call .venv\Scripts\activate.bat
pip install -e ".[dev]"
echo Backend ready. Run: scripts\dev.bat web  (after npm install in apps\web)
goto end

:api
call .venv\Scripts\activate.bat
python -m uvicorn issuepilot.api.main:app --reload --host 0.0.0.0 --port 8000
goto end

:web
cd apps\web
npm run dev
goto end

:test
call .venv\Scripts\activate.bat
python -m pytest tests -q
goto end

:dev
echo Open two terminals:
echo   scripts\dev.bat api
echo   scripts\dev.bat web
goto end

:help
echo Usage: scripts\dev.bat [setup^|api^|web^|test^|dev]
goto end

:end
