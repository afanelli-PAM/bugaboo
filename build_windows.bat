@echo off
setlocal EnableDelayedExpansion

echo ============================================================
echo  Bugaboo ^| Windows Build Script
echo ============================================================
echo.

:: ── Check Python ────────────────────────────────────────────────────────────
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.10+
    pause & exit /b 1
)

:: ── Install / upgrade build tools ───────────────────────────────────────────
echo [1/5] Installing build dependencies...
pip install --quiet --upgrade pyinstaller pillow 2>&1
if errorlevel 1 (
    echo [ERROR] Failed to install PyInstaller
    pause & exit /b 1
)

:: ── Convert PNG icon to ICO (if Pillow available) ───────────────────────────
echo [2/5] Generating .ico icon...
python -c ^
"from PIL import Image; ^
img=Image.open('assets/flea_icon.png').convert('RGBA'); ^
img.save('assets/flea_icon.ico', format='ICO', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)]); ^
print('Icon generated: assets/flea_icon.ico')" 2>&1
if errorlevel 1 (
    echo [WARNING] Could not generate .ico — using default icon
)

:: ── Clean previous build ────────────────────────────────────────────────────
echo [3/5] Cleaning previous build...
if exist "build"  rmdir /s /q "build"
if exist "dist\Bugaboo" rmdir /s /q "dist\Bugaboo"

:: ── PyInstaller ─────────────────────────────────────────────────────────────
echo [4/5] Building with PyInstaller...
pyinstaller bugaboo.spec --noconfirm 2>&1
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed!
    pause & exit /b 1
)
echo Build successful: dist\Bugaboo\Bugaboo.exe

:: ── NSIS Installer (optional) ───────────────────────────────────────────────
echo [5/5] Creating installer...
where makensis >nul 2>&1
if errorlevel 1 (
    echo [INFO] NSIS not found — skipping installer creation.
    echo        Install NSIS from https://nsis.sourceforge.io/ to build an installer.
    echo.
    echo Portable build is ready at: dist\Bugaboo\
    goto :done
)
makensis bugaboo_installer.nsi
if errorlevel 1 (
    echo [WARNING] NSIS installer creation failed, but portable build is ready.
    goto :done
)
echo Installer ready: dist\Bugaboo-Setup.exe

:done
echo.
echo ============================================================
echo  Build complete!
echo ============================================================
pause
