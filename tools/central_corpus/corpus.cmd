@echo off
setlocal
set "PY=%APPDATA%\uv\python\cpython-3.13-windows-x86_64-none\python.exe"
if exist "%PY%" (
  "%PY%" -I -B "%~dp0access.py" %*
  exit /b
)
py -3 -I -B "%~dp0access.py" %*
