@echo off
setlocal
set "OLYMPUS_PROFILE=qualification"
pushd "%~dp0..\.." || exit /b 1
set "PYTHONPATH=%CD%\pie\src"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "OPENBLAS_NUM_THREADS=1"
if not defined OLYMPUS_AUTHOR set "OLYMPUS_AUTHOR=%USERPROFILE%\.codex\worktrees\athena\vce-exam-classifier"
if not defined OLYMPUS_PYTHON set "OLYMPUS_PYTHON=%LOCALAPPDATA%\ATHENA-Olympus\Methods-Q1-runtime\Scripts\python.exe"
if not exist "%OLYMPUS_PYTHON%" exit /b 1
if "%~1"=="intake" goto intake
if "%~1"=="cohort" goto cohort
if "%~1"=="export" goto export
if not "%~1"=="" goto launch
echo Local teacher token for this Windows operator
"%OLYMPUS_PYTHON%" -B pie\olympus\adapter.py teacher local || exit /b 1
:launch
"%OLYMPUS_PYTHON%" -B pie\olympus\adapter.py %*
goto result
:intake
"%OLYMPUS_PYTHON%" -B pie\olympus\workbench.py "%~2"
goto result
:cohort
"%OLYMPUS_PYTHON%" -B pie\olympus\qualify.py "%~2"
goto result
:export
"%OLYMPUS_PYTHON%" -B pie\olympus\deliver.py "%~2" "%~3"
:result
set "rc=%ERRORLEVEL%"
popd
exit /b %rc%
