@echo off
title Clear Error Overlay
echo.
echo ============================================
echo   Clearing all Error_Overlay folders...
echo ============================================
echo.

for /d /r "%~dp0" %%d in (Error_Overlay) do (
    if exist "%%d" (
        del /q "%%d\*.*" 2>nul
        echo   Cleared: %%d
    )
)

echo.
echo   Done! All error overlay files deleted.
echo.
pause
