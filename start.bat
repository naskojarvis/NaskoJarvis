@echo off
cd /d "%~dp0"
title NaskoJarvis
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Nasko for the first time...
  py -3 -m venv .venv || python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo Python was not found. Install it from https://python.org and tick "Add Python to PATH".
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m nasko.setup_deps
if errorlevel 1 pause
if not exist ".env" (
  copy .env.example .env >nul
  echo Paste your Gemini key after GEMINI_API_KEY= , save, and close Notepad.
  notepad .env
)
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 pause
