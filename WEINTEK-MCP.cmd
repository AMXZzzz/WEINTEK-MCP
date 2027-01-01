@echo off
"%~dp0.venv\Scripts\python.exe" -I -X utf8 "%~dp0server.py" %*
exit /b %ERRORLEVEL%
