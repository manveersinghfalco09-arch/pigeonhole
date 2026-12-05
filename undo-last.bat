@echo off
rem Puts the files from the most recent sort back where they were.
set PY=python
where python >nul 2>nul || set PY=py
%PY% "%~dp0organizer.py" undo "%USERPROFILE%\Downloads"
pause
