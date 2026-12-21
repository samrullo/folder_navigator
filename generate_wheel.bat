@echo off
setlocal

cd /d "%~dp0"

if not exist ".venv\" (
    echo Virtual environment not found. Run install.bat first.
    exit /b 1
)

call .venv\Scripts\activate.bat

if not exist "dist\" mkdir dist

echo Building folder_navigator wheel...
python -m build --wheel --no-isolation --outdir dist
if errorlevel 1 (
    echo Wheel build failed.
    exit /b 1
)

echo.
echo Wheel created in dist\
dir /b dist\folder_navigator-*.whl

endlocal
