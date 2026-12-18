@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist "runtime\python.exe" goto run
echo [FAIL] Missing runtime\python.exe
set "code=1"
goto done
:run
"runtime\python.exe" -I -S -B -X utf8 "tools\preflight.py" %*
set "code=%errorlevel%"
:done
popd
if "%~1"=="" pause
exit /b %code%
