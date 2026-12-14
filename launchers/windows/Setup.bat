@echo off
setlocal EnableDelayedExpansion
set "ROOT_DIR=%~dp0..\.."
pushd "%ROOT_DIR%" >nul
py -3 -c "import sys; raise SystemExit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 (
  py -3 "%ROOT_DIR%\setup.py"
  set "RESULT=%ERRORLEVEL%"
  popd
  pause
  exit /b !RESULT!
)
python -c "import sys; raise SystemExit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 (
  python "%ROOT_DIR%\setup.py"
  set "RESULT=%ERRORLEVEL%"
  popd
  pause
  exit /b !RESULT!
)
echo Python 3.9 or newer was not found. Install Python 3 and run Setup.bat again.
popd
pause
exit /b 127
