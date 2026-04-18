@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Rebuilding ExchangeRatesTrial.exe ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_exe.ps1"
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo OK. You can double-click:
echo   %~dp0ExchangeRatesTrial.exe
echo or
echo   %~dp0dist\ExchangeRatesTrial.exe
pause
