@echo off
chcp 65001 >nul
cd /d "%~dp0"
python "布置工坊.py"
if errorlevel 1 (
  echo.
  echo 启动失败。请检查是否已安装依赖：python -m pip install -r requirements.txt
  pause
)
