@echo off
setlocal
rem ============================================================
rem  DupFinder launcher - works on any Windows PC with Python 3.8+
rem  Looks for a Python GUI interpreter in several common places.
rem ============================================================
set "HERE=%~dp0"
set "APP=%HERE%dupfinder.py"

rem 1) portable Python placed next to the app
if exist "%HERE%python\pythonw.exe" (
    start "" "%HERE%python\pythonw.exe" "%APP%"
    exit /b 0
)
if exist "%HERE%pythonw.exe" (
    start "" "%HERE%pythonw.exe" "%APP%"
    exit /b 0
)

rem 2) official Python launcher (py.exe/pyw.exe), check tkinter first
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import tkinter" >nul 2>nul
    if not errorlevel 1 (
        start "" pyw -3 "%APP%"
        exit /b 0
    )
)

rem 3) pythonw.exe on PATH
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%APP%"
    exit /b 0
)

rem 4) default install locations
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%D\pythonw.exe" (
        start "" "%%D\pythonw.exe" "%APP%"
        exit /b 0
    )
)
for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-3*-64") do (
    if exist "%%D\pythonw.exe" (
        start "" "%%D\pythonw.exe" "%APP%"
        exit /b 0
    )
)
for /d %%D in ("%ProgramFiles%\Python3*") do (
    if exist "%%D\pythonw.exe" (
        start "" "%%D\pythonw.exe" "%APP%"
        exit /b 0
    )
)

echo.
echo  [X] Python with tkinter was not found on this computer.
echo.
echo  Option A - use the packaged DupFinder.exe (no Python needed).
echo  Option B - install Python 3.8+ from:
echo             https://www.python.org/downloads/windows/
echo             During setup keep "tcl/tk and IDLE" checked (default).
echo.
pause
