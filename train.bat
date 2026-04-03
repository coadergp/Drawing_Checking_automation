@echo off
echo ============================================
echo   Drawing Error Model Training
echo ============================================
echo.
echo This will train the model using drawings in Training_Data/
echo.

python train_model.py

if errorlevel 1 (
    echo.
    echo Training failed! Make sure Python and all dependencies are installed.
    echo Run setup.bat first if needed.
    pause
)
