@echo off
REM Open-source Windows GUI self-test CLI shim for MontageBench Build VMs.
REM Place both `cua-driver.cmd` and `cua_driver.py` on PATH (e.g., C:\Benchmark\bin).
setlocal
set "SCRIPT_DIR=%~dp0"
if exist "C:\Python312\python.exe" (
    "C:\Python312\python.exe" "%SCRIPT_DIR%cua_driver.py" %*
) else (
    python "%SCRIPT_DIR%cua_driver.py" %*
)
exit /b %ERRORLEVEL%
