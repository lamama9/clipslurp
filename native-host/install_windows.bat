@echo off
setlocal
set SCRIPT_DIR=%~dp0

echo Reel Grabber - native messaging host setup
echo ============================================
echo.

echo Installing the server's Python packages...
python -m pip install --disable-pip-version-check -r "%SCRIPT_DIR%..\server\requirements.txt"
if errorlevel 1 (
  echo.
  echo Could not install the Python packages. Make sure "python" is on your PATH.
  pause
  exit /b 1
)

echo Creating launcher...
(
  echo @echo off
  echo python "%%~dp0host.py" %%*
) > "%SCRIPT_DIR%host_launcher.bat"

echo Writing native messaging manifest...
python "%SCRIPT_DIR%_write_manifest.py"
if errorlevel 1 (
  echo.
  echo Something went wrong running Python. Make sure "python" is on your PATH.
  pause
  exit /b 1
)

echo Registering the host with Chrome for your user account...
reg add "HKCU\Software\Google\Chrome\NativeMessagingHosts\com.reelgrabber.host" /ve /t REG_SZ /d "%SCRIPT_DIR%com.reelgrabber.host.json" /f

echo.
echo Done. Reload the extension at chrome://extensions, then try
echo "Start local server" in the side panel.
pause
