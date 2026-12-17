@echo off
setlocal
pushd "%~dp0" || exit /b 1
node build-python.js --backend-only
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
