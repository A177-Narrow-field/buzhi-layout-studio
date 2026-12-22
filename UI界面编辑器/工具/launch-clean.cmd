@echo off
rem Installed-app launcher used by Inno Setup after an update.
rem v1.6.6 and older updaters launched the installer while it still inherited
rem PyInstaller onefile parent markers. Never let those reach the new EXE.
setlocal
set "_PYI_APPLICATION_HOME_DIR="
set "_PYI_ARCHIVE_FILE="
set "_PYI_PARENT_PROCESS_LEVEL="
set "_PYI_SPLASH_IPC="
set "_MEIPASS="
set "_MEIPASS2="
set "PYINSTALLER_RESET_ENVIRONMENT=1"
if "%~1"=="" exit /b 2
start "" "%~1"
exit /b 0
