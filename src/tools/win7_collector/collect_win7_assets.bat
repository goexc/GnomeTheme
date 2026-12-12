@echo off
setlocal EnableExtensions

title Aero7 Glass - Windows 7 Asset Collector

set "SCRIPT_DIR=%~dp0"
set "PS1_FILE=%SCRIPT_DIR%collect_win7_assets.ps1"

if not exist "%PS1_FILE%" (
    echo [ERROR] Missing required script: "%PS1_FILE%"
    echo Please copy BOTH collect_win7_assets.bat and collect_win7_assets.ps1 to the same folder.
    echo.
    pause
    exit /b 1
)

rem Always launch native 64-bit PowerShell on 64-bit Windows 7 (avoid WOW64 System32 redirection)
set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if defined PROCESSOR_ARCHITEW6432 (
    if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" (
        set "PS_EXE=%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    )
)

if not exist "%PS_EXE%" (
    echo [ERROR] Windows PowerShell was not found at: "%PS_EXE%"
    pause
    exit /b 1
)

rem If CLI arguments were passed, forward them directly without interactive prompt
if not "%~1"=="" (
    "%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%PS1_FILE%" %*
    exit /b %ERRORLEVEL%
)

echo ======================================================================
echo   Aero7 Glass Suite - Windows 7 Ultimate Asset Collector
echo ======================================================================
echo.
echo   Select collection mode (press Enter for default [1]):
echo.
echo     [1] Standard (Recommended, ~45-70 MB ZIP)
echo         Core icons, Control Panel .cpl, ExplorerFrame/Start Orb,
echo         PhotoViewer, Aero .msstyles, Cursors, Gadgets, Avatars, img0
echo.
echo     [2] Full Reference Pack (~120-200 MB ZIP)
echo         Everything in [1] + ALL Win7 Wallpapers + ALL System Sounds
echo.
echo     [3] Minimal (~25-35 MB ZIP)
echo         Core DLLs/EXEs for win_asset_converter.py + Cursors + Aero theme
echo.
echo     [4] Standard + Segoe UI Fonts (~50-75 MB ZIP)
echo.
echo     [5] Full + Segoe UI Fonts (~125-205 MB ZIP)
echo.

set "CHOICE="
set /p "CHOICE=  Enter 1, 2, 3, 4, or 5 [default=1]: "

set "EXTRA_ARGS=-Mode Standard"
if "%CHOICE%"=="2" set "EXTRA_ARGS=-Mode Full"
if "%CHOICE%"=="3" set "EXTRA_ARGS=-Mode Minimal"
if "%CHOICE%"=="4" set "EXTRA_ARGS=-Mode Standard -IncludeFonts"
if "%CHOICE%"=="5" set "EXTRA_ARGS=-Mode Full -IncludeFonts"

echo.
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%PS1_FILE%" %EXTRA_ARGS%
set "EXIT_CODE=%ERRORLEVEL%"

echo.
pause
exit /b %EXIT_CODE%
