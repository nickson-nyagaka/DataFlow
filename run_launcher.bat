@echo off
cd /d "%~dp0dataflow-agent-pack"
call run_launcher.bat %*
exit /b %ERRORLEVEL%
