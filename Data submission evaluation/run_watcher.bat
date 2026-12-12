@echo off
rem SAPHFIRE 2026 upload watcher: emails an evaluation report for every new upload.
rem Started at log-in by Task Scheduler; safe to double-click (only one instance runs).
cd /d "%~dp0"
rem The venv sits three levels above this folder (...\My Coding\Python\.venv); the
rem second path is the old location on the other PC.
set "PYW=%~dp0..\..\..\.venv\Scripts\pythonw.exe"
if not exist "%PYW%" set "PYW=C:\Users\g.gkatzelis\Desktop\My Folders\My Coding\Python\.venv\Scripts\pythonw.exe"
"%PYW%" watcher.py
