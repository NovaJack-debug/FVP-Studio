@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "model=build\fvp-model.exe"
if "%PROCESSOR_ARCHITECTURE%"=="x86" if not defined PROCESSOR_ARCHITEW6432 set "model=build\fvp-model-x86.exe"
if not exist "%model%" goto missing
if not exist "build\slider.hcb" goto missing
if not exist "build\slider.bin" goto missing
"%model%" play "build\slider.hcb" align-2x "font=MS PGothic" --bin art "build\slider.bin"
set "status=%errorlevel%"
if not "%status%"=="0" pause
popd
exit /b %status%
:missing
echo Build the research model and run python -S tests/fixtures.py first.
echo See player.md for the steps.
pause
popd
exit /b 1
