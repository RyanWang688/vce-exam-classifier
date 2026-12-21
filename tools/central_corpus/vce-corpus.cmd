@echo off
setlocal
set "PY=%APPDATA%\uv\python\cpython-3.13-windows-x86_64-none\python.exe"
set "ENTRY=D:\workshop\vce-central\bin\access.py"
if not exist "%PY%" goto fallback
"%PY%" -I -B "%ENTRY%" %*
exit /b %errorlevel%
:fallback
py -3 -I -B "%ENTRY%" %*
exit /b %errorlevel%
