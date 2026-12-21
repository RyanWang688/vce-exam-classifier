@echo off
rem ADR-0001 unified profile: one version lock, unified runtime, no ATHENA author worktree or corpus role.
setlocal
set "OLYMPUS_PROFILE=unified"
pushd "%~dp0..\.." || exit /b 1
set "PYTHONPATH=%CD%\pie\src"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "OPENBLAS_NUM_THREADS=1"
if not defined OLYMPUS_PYTHON set "OLYMPUS_PYTHON=D:\workshop\vce-olympus-runtime\Scripts\python.exe"
if not exist "%OLYMPUS_PYTHON%" exit /b 1
where git >nul 2>nul || exit /b 1
if not "%~1"=="" goto launch
echo Local teacher token for this Windows operator (unified store)
"%OLYMPUS_PYTHON%" -B pie\olympus\adapter.py teacher local || exit /b 1
:launch
"%OLYMPUS_PYTHON%" -B pie\olympus\adapter.py %*
set "rc=%ERRORLEVEL%"
popd
exit /b %rc%
