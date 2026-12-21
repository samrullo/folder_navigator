@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

where uv >nul 2>&1
if errorlevel 1 (
    echo uv is not installed. Install it with: pip install uv
    exit /b 1
)

set "HASH_FILE=.venv\.pyproject.toml.hash"
set "NEED_INSTALL=0"

if not exist ".venv\" (
    echo Creating virtual environment...
    uv venv
    if errorlevel 1 exit /b 1
    set "NEED_INSTALL=1"
)

for /f "delims=" %%H in ('powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 'pyproject.toml').Hash"') do set "CURRENT_HASH=%%H"

if not exist "%HASH_FILE%" (
    set "NEED_INSTALL=1"
) else (
    set /p STORED_HASH=<"%HASH_FILE%"
    if not "!CURRENT_HASH!"=="!STORED_HASH!" set "NEED_INSTALL=1"
)

if "!NEED_INSTALL!"=="1" (
    echo Installing or updating dependencies from pyproject.toml...
    call .venv\Scripts\activate.bat
    uv pip install --trusted-host pnv-it-lreg0001.mgmt.msci.org --find-links ./py_wheels/ -e ".[dev]"
    if errorlevel 1 exit /b 1
    echo !CURRENT_HASH!> "%HASH_FILE%"
    echo Done.
) else (
    echo Dependencies are up to date.
)

endlocal
