@echo off
title Rig Locator
cd /d "%~dp0"
py -3 --version >nul 2>&1 && (set "PY=py -3") || (set "PY=python")
%PY% --version >nul 2>&1
if errorlevel 1 (
  echo Python is not installed. Install Python 3.9 or newer from python.org, then try again.
  pause
  exit /b 1
)
%PY% rig_locator.py
if errorlevel 1 pause
