@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "APP_DEBUG="
set "DB_PATH=%CD%\med_stat.sqlite"
set "PY=.venv\Scripts\python.exe"
if not exist "med_stat.sqlite" (
    echo Missing med_stat.sqlite. Extract the complete project ZIP into a new folder.
    goto fail
)
if exist "%PY%" goto install
if exist ".venv" (
    echo Found an incomplete .venv. Please use a fresh project folder.
    goto fail
)
for %%V in (3.14 3.13 3.12 3.11) do (
    py -%%V -V >nul 2>&1 && (
        py -%%V -m venv .venv
        if errorlevel 1 goto fail
        goto install
    )
)
python -c "import sys; sys.exit(not (3,11) <= sys.version_info < (3,15))" >nul 2>&1
if errorlevel 1 goto needpython
python -m venv .venv
if errorlevel 1 goto fail

:install
"%PY%" -c "import sys; sys.exit(not (3,11) <= sys.version_info < (3,15))"
if errorlevel 1 goto needpython
set "PIP_OPTIONS="
if exist "wheelhouse\*.whl" set "PIP_OPTIONS=--no-index --find-links=wheelhouse"
"%PY%" -m pip install --disable-pip-version-check %PIP_OPTIONS% -r requirements.txt
if errorlevel 1 goto fail
if not defined PORT set "PORT=5000"
echo Open the local URL printed below. Press Ctrl+C to stop.
"%PY%" src\app.py
if errorlevel 1 goto fail
popd
exit /b 0

:needpython
echo Install 64-bit Python 3.12 or 3.14 from python.org and add it to PATH.
:fail
echo Startup stopped. See README.md for manual setup.
popd
pause
exit /b 1
