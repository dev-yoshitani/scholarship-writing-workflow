@echo off
setlocal
chcp 65001 >nul
set "SCRIPT_DIR=%~dp0"

set "PY_CMD="
where py >nul 2>&1
if errorlevel 1 goto :try_python
py -3 -c "import sys; raise SystemExit(0 if sys.version_info.major == 3 and sys.version_info.minor >= 10 else 1)" >nul 2>&1
if errorlevel 1 goto :try_python
set "PY_CMD=py -3"
goto :run_install

:try_python
where python >nul 2>&1
if errorlevel 1 goto :no_python
python -c "import sys; raise SystemExit(0 if sys.version_info.major == 3 and sys.version_info.minor >= 10 else 1)" >nul 2>&1
if errorlevel 1 goto :no_python
set "PY_CMD=python"
goto :run_install

:no_python
echo [ERROR] Python 3.10 or later was not found in PATH.
if "%~1"=="" pause
exit /b 1

:run_install
%PY_CMD% -B -X utf8 "%SCRIPT_DIR%install_all.py" %*
set "EXIT_CODE=%errorlevel%"
if "%~1"=="" pause
exit /b %EXIT_CODE%
