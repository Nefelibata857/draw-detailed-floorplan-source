@echo off
setlocal
set "WB_PACKAGES=%LOCALAPPDATA%\WorkBuddyCadRuntime\packages"
set "WB_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
set "WB_PY_ARGS="
if exist "%WB_PYTHON%" goto ready
where py.exe >nul 2>&1
if errorlevel 1 goto fallback
set "WB_PYTHON=py.exe"
set "WB_PY_ARGS=-3"
goto ready

:fallback
set "WB_PYTHON=python.exe"

:ready
if /i "%~1"=="install" goto install
if exist "%WB_PACKAGES%" set "PYTHONPATH=%WB_PACKAGES%;%PYTHONPATH%"
if /i "%~1"=="tarch" goto delivery
if /i "%~1"=="inspect-dwg" goto delivery
if /i "%~1"=="prepare-image" goto image
if /i "%~1"=="compare-reference" goto compare
if /i "%~1"=="deliver" goto bundle
"%WB_PYTHON%" %WB_PY_ARGS% "%~dp0render.py" %*
exit /b %ERRORLEVEL%

:delivery
"%WB_PYTHON%" %WB_PY_ARGS% "%~dp0cad_delivery.py" %*
exit /b %ERRORLEVEL%

:image
shift /1
"%WB_PYTHON%" %WB_PY_ARGS% "%~dp0prepare_image.py" %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:compare
rem SHIFT does not change %%*. Pass the subcommand through to a launcher-free mode.
"%WB_PYTHON%" %WB_PY_ARGS% "%~dp0compare_reference.py" %*
exit /b %ERRORLEVEL%

:bundle
"%WB_PYTHON%" %WB_PY_ARGS% "%~dp0deliver.py" %*
exit /b %ERRORLEVEL%

:install
"%WB_PYTHON%" %WB_PY_ARGS% -m pip install --target "%WB_PACKAGES%" "ezdxf>=1.3,<2" "shapely>=2,<3" "matplotlib>=3.8,<4"
exit /b %ERRORLEVEL%
