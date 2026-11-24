@echo off
cd /d "%~dp0dataflow-agent-pack"
call run_dataflow.bat %*
exit /b %ERRORLEVEL%
