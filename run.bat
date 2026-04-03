@echo off
title Drawing Checker - Running...
echo.
echo ============================================
echo   Starting Drawing Checking Tool...
echo   This may take a few minutes per drawing.
echo ============================================
echo.
python "%~dp0check_drawings.py"
pause
