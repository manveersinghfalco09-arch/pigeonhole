@echo off
rem Keeps running and sorts new downloads automatically. Close the window to stop.
set PY=python
where python >nul 2>nul || set PY=py
%PY% "%~dp0organizer.py" watch "%USERPROFILE%\Downloads"
pause
