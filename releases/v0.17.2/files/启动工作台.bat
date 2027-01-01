@echo off
chcp 65001 >nul
cd /d "%~dp0"
title taobao-vdemo
netstat -ano | findstr /r /c:":8765 .*LISTENING" >nul
if not errorlevel 1 (
  echo 工作台已在运行，直接打开浏览器...
  start "" "http://127.0.0.1:8765/"
  exit /b 0
)
set "PY="
if exist "D:\workbuddy\taobao-vdemo\runtime\python.exe" set "PY=D:\workbuddy\taobao-vdemo\runtime\python.exe"
if not defined PY if exist "%~dp0runtime\python.exe" set "PY=%~dp0runtime\python.exe"
if not defined PY (
  python -c "import sys" >nul 2>nul && set "PY=python"
)
if not defined PY (
  for /d %%D in ("%USERPROFILE%\.workbuddy\binaries\python\versions\*") do if exist "%%~fD\python.exe" set "PY=%%~fD\python.exe"
)
if not defined PY (
  echo 未找到 Python，请先安装 Python 3.13 并勾选 Add to PATH。
  pause
  exit /b 1
)
echo 正在启动工作台 http://127.0.0.1:8765/ ...
echo 关闭本窗口即停止服务。
"%PY%" scripts\serve.py --open
pause
