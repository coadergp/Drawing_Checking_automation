@echo off
title Drawing Checker - Setup
echo.
echo ============================================
echo   Drawing Checker - First Time Setup
echo ============================================
echo.

:: Check if Python is installed
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo   ERROR: Python is NOT installed!
    echo.
    echo   Please install Python first:
    echo   1. Go to https://www.python.org/downloads/
    echo   2. Download and run the installer
    echo   3. IMPORTANT: Check "Add Python to PATH" during install
    echo   4. After installing, run this setup.bat again
    echo.
    pause
    exit /b
)

echo   Python found:
python --version
echo.
echo   Installing required packages...
echo   (This may take 5-10 minutes on first run)
echo.

echo   [1/2] Installing core packages...
pip install PyMuPDF Pillow opencv-python easyocr numpy certifi

echo.
echo   [2/2] Installing CAD and advanced feature packages...
pip install ezdxf matplotlib trimesh

:: Create Primary_Drawings folder if it doesn't exist
if not exist "%~dp0Primary_Drawings" (
    mkdir "%~dp0Primary_Drawings"
    echo.
    echo   Created "Primary_Drawings" folder.
)

echo.
echo ============================================
echo   Setup complete!
echo ============================================
echo.
echo   NEXT STEPS:
echo   1. Put your drawings (PDF/PNG/JPG/DXF/DWG/
echo      STEP/STL) in the Primary_Drawings folder
echo   2. Double-click run.bat
echo   3. Open Error_Overlay folder for results:
echo      - _checked.pdf     (error overlay)
echo      - _report.txt      (error list)
echo      - _dimensions.csv  (open in Excel)
echo      - _certificate.pdf (compliance cert)
echo      - _BATCH_SUMMARY.csv (all files summary)
echo.
echo   OPTIONAL:
echo   - Edit custom_rules.json to add your own rules
echo   - For DWG files: install ODA File Converter
echo     (free) from opendesign.com
echo.
pause
