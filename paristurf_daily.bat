@echo off
REM Lanceur du pipeline quotidien Paris-Turf (decouverte + capture + envoi).
REM Appele par la tache planifiee (8h / 20h). Se place dans le dossier du projet.
cd /d "%~dp0"
".venv\Scripts\python.exe" paristurf_daily.py --limit 4 >> "out\paristurf_daily.task.log" 2>&1
