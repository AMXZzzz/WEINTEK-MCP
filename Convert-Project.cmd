@echo off
setlocal DisableDelayedExpansion
if not "%~2"=="" goto usage
"%~dp0.venv\Scripts\python.exe" -I -X utf8 "%~dp0convert_project.py" "%~f1"
goto finish
:usage
"%~dp0.venv\Scripts\python.exe" -I -X utf8 "%~dp0convert_project.py"
:finish
set "rc=%errorlevel%"
pause
exit /b %rc%
