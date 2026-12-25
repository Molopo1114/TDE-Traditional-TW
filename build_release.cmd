@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found.
    echo Run install.cmd first, then retry this script.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing PyInstaller...
    ".venv\Scripts\python.exe" -m pip install --upgrade pyinstaller
    if errorlevel 1 (
        echo [ERROR] Could not install PyInstaller.
        pause
        exit /b 1
    )
)

echo [INFO] Building the Windows portable release...
".venv\Scripts\python.exe" "scripts\package_release.py"
if errorlevel 1 (
    echo [ERROR] Release build failed. Review the messages above.
    pause
    exit /b 1
)

echo.
echo [SUCCESS] Release build completed.
echo Output: dist\TDE_Win64_Portable.zip
echo Executable: dist\TDE\TDE.exe
pause
exit /b 0
