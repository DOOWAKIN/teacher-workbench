@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
where python >nul 2>nul
if %errorlevel% NEQ 0 goto use_py
python -X utf8 scripts\runner.py backup
goto finished

:use_py
py -3 -X utf8 scripts\runner.py backup

:finished
pause
endlocal
