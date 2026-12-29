@echo off
setlocal
cd /d "%~dp0"
python -m pincheck.workbench --pick --open --port 0
if errorlevel 1 pause
