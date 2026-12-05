@echo off
rem One-click sort: double-click this file to tidy your Downloads folder.
set PY=python
where python >nul 2>nul || set PY=py
%PY% "%~dp0organizer.py" organize "%USERPROFILE%\Downloads"
echo.
echo Done. To reverse this, double-click undo-last.bat
pause
