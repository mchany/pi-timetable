@echo off
setlocal
for %%I in ("%~dp0..\..\.local-tools") do set "CAD_TOOLS=%%~fI"
set "CAD_SCRIPTS=%CAD_TOOLS%\cad-venv\Scripts"
if not exist "%CAD_SCRIPTS%\cad.exe" (
    echo Text-to-CAD is missing. See hardware\enclosure\AGENTS.md for setup. 1>&2
    exit /b 1
)
set "PATH=%CAD_SCRIPTS%;%PATH%"
set "CAD_STATE_DIR=%CAD_TOOLS%\cad-state"
set "CAD_CACHE_DIR=%CAD_TOOLS%\cad-cache"
set "CAD_ENGINE_DIR=%CAD_TOOLS%\cad-engine"
set "XDG_CACHE_HOME=%CAD_TOOLS%\cad-cache"
set "UV_CACHE_DIR=%CAD_TOOLS%\uv-cache"
set "UV_PYTHON_INSTALL_DIR=%CAD_TOOLS%\cad-python"
set "MPLCONFIGDIR=%CAD_TOOLS%\cad-cache\matplotlib"
set "CAD_TELEMETRY=0"
set "CAD_UPDATE_CHECK=0"
"%CAD_SCRIPTS%\cad.exe" %*
exit /b %errorlevel%
