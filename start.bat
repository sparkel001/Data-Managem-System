@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Missing project environment. Run setup first.
  goto failed
)
".venv\Scripts\python.exe" -E -s -X utf8 -m scripts.launch %*
if errorlevel 1 goto failed
popd
exit /b 0
:failed
popd
if "%~1"=="" pause
exit /b 1
