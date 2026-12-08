@echo off
cd /d "%~dp0"
echo API Studio - http://127.0.0.1:8766
echo Fermer cette fenetre pour arreter le studio.
where py >nul 2>nul
if errorlevel 1 (
  python server.py
) else (
  py -3 server.py
)
pause
