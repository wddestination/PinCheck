@echo off
setlocal
cd /d "%~dp0"
python -X utf8 tools/handoff.py progress --watch
if errorlevel 1 pause
