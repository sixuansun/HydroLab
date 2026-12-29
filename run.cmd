@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "entry="
if "%~1"=="" set "entry=launch.py"
if "%~1"=="--headless" set "entry=launch.py"
if not exist ".venv\Scripts\python.exe" goto setup
".venv\Scripts\python.exe" -c "import streamlit, numpy, pandas, plotly, scipy, SALib" >nul 2>&1
if errorlevel 1 goto setup
".venv\Scripts\python.exe" %entry% %*
if errorlevel 1 goto failed
exit /b 0

:setup
where uv >nul 2>&1
if errorlevel 1 goto manual
echo Preparing Python 3.12 and HydroLab dependencies via uv...
uv run --no-project --python 3.12 --with-requirements requirements.txt python %entry% %*
if errorlevel 1 goto failed
exit /b 0

:manual
echo Install uv or prepare .venv as described in README.md.
if not "%~1"=="" exit /b 1
pause
exit /b 1

:failed
if not "%~1"=="" exit /b %errorlevel%
echo HydroLab could not start. See the error above and README.md.
pause
exit /b 1
