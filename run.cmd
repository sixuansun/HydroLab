@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto setup
".venv\Scripts\python.exe" -c "import streamlit, numpy, pandas, plotly, scipy, SALib" >nul 2>&1
if errorlevel 1 goto setup
".venv\Scripts\python.exe" launch.py
if errorlevel 1 goto failed
exit /b 0

:setup
where uv >nul 2>&1
if errorlevel 1 goto manual
echo Preparing Python 3.12 and HydroLab dependencies via uv...
uv run --no-project --python 3.12 --with-requirements requirements.txt python launch.py
if errorlevel 1 goto failed
exit /b 0

:manual
echo Please install Python 3.12 or uv, then follow README.md.
pause
exit /b 1

:failed
echo HydroLab could not start. See the error above and README.md.
pause
exit /b 1
