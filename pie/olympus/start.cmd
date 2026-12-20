@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
set "PYTHONPATH=%CD%\pie\src;%TEMP%\athena-oracle-ii-runtime;%LOCALAPPDATA%\athena-publishing-1"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "OPENBLAS_NUM_THREADS=1"
if not defined OLYMPUS_AUTHOR set "OLYMPUS_AUTHOR=%USERPROFILE%\.codex\worktrees\athena\vce-exam-classifier"
if not defined OLYMPUS_PYTHON set "OLYMPUS_PYTHON=D:\workshop\vce-math-intelligence\engine\.venv\Scripts\python.exe"
if not "%~1"=="" goto launch
echo Local teacher token for this Windows operator
"%OLYMPUS_PYTHON%" -B pie\olympus\adapter.py teacher local || exit /b 1
:launch
"%OLYMPUS_PYTHON%" -B pie\olympus\adapter.py %*
set "rc=%ERRORLEVEL%"
popd
exit /b %rc%
