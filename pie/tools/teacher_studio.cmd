@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
set "PYTHONPATH=%CD%\pie\src;%TEMP%\athena-oracle-ii-runtime;%LOCALAPPDATA%\athena-publishing-1"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
echo Open http://127.0.0.1:8768/methods#assessment after ATHENA starts. Ctrl+C stops the server.
"D:\workshop\vce-math-intelligence\engine\.venv\Scripts\python.exe" -B pie\tools\studio.py --port 8768
set "rc=%ERRORLEVEL%"
popd
exit /b %rc%
