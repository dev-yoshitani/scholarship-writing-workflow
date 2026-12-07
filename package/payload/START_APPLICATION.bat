@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "LAUNCHER=.agents\skills\japanese-scholarship-writing\scripts\start_application.py"
if not exist "%LAUNCHER%" goto :no_launcher

set "PY_CMD="
where py >nul 2>&1
if errorlevel 1 goto :try_python
py -3 -c "import sys; raise SystemExit(0 if sys.version_info.major == 3 and sys.version_info.minor >= 10 else 1)" >nul 2>&1
if errorlevel 1 goto :try_python
set "PY_CMD=py -3"
goto :run_launcher

:try_python
where python >nul 2>&1
if errorlevel 1 goto :no_python
python -c "import sys; raise SystemExit(0 if sys.version_info.major == 3 and sys.version_info.minor >= 10 else 1)" >nul 2>&1
if errorlevel 1 goto :no_python
set "PY_CMD=python"
goto :run_launcher

:no_python
echo [ERROR] Python 3.10 or later was not found in PATH.
if "%~1"=="" pause
exit /b 1

:no_launcher
echo [ERROR] Launcher script not found: %LAUNCHER%
echo         Run package\install_all.py to sync the workspace.
if "%~1"=="" pause
exit /b 1

:run_launcher
%PY_CMD% -B -X utf8 "%LAUNCHER%" %*
set "EXIT_CODE=%errorlevel%"
if "%~1"=="" pause
exit /b %EXIT_CODE%
