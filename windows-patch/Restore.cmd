@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
py -3 -c "import sys; raise SystemExit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto try_python
set "launcher=py -3"
goto run

:try_python
python -c "import sys; raise SystemExit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto missing_python
set "launcher=python"

:run
%launcher% -B -X utf8 "%~dp0patch.py" restore %*
set "status=%errorlevel%"
if not defined TERN_ZH_NO_PAUSE pause
exit /b %status%

:missing_python
echo Python 3.10 or later is required. Check that py -3 or python works in your terminal.
if not defined TERN_ZH_NO_PAUSE pause
exit /b 1
