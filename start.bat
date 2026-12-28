@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
title Teacher Workbench
where python >nul 2>nul
if %errorlevel% NEQ 0 goto use_py
python -X utf8 scripts\runner.py serve %*
goto finished

:use_py
py -3 -X utf8 scripts\runner.py serve %*

:finished
if errorlevel 1 pause
endlocal
