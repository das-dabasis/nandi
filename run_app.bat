@echo off
setlocal
cd /d "%~dp0"

rem Use the environment prepared for this checkout when it is available.
if exist "%~dp0.venv\Scripts\python.exe" goto venv_python
if exist "%~dp0venv\Scripts\python.exe" goto legacy_venv_python

rem Fall back to a standard system Python, avoiding the free-threaded build.
py -3.13 -c "pass" >nul 2>nul
if errorlevel 1 goto fallback_python
py -3.13 "%~dp0run_app.py"
goto finished

:venv_python
"%~dp0.venv\Scripts\python.exe" "%~dp0run_app.py"
goto finished

:legacy_venv_python
"%~dp0venv\Scripts\python.exe" "%~dp0run_app.py"
goto finished

:fallback_python
python "%~dp0run_app.py"

:finished
set "APP_EXIT_CODE=%errorlevel%"
if not "%APP_EXIT_CODE%"=="0" (
    echo Nandi could not start. Exit code %APP_EXIT_CODE%. See the error above.
    pause
)
exit /b %APP_EXIT_CODE%
