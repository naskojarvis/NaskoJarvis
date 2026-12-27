@echo off
cd /d "%~dp0"
title Nasko checks his tools
echo Trying every tool in a scratch folder. This takes some minutes. Your own files and data are not touched.
".venv\Scripts\python.exe" -m nasko.toolcheck
echo.
echo The full list is in data\toolcheck.txt
pause
