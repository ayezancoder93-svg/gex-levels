@echo off
cd /d "%~dp0"
echo Making the GEX levels. This takes about one minute...
py -m pip install -q --disable-pip-version-check -r requirements.txt
py build.py > data\last_run.txt 2>&1
if errorlevel 1 (
  echo It did not work. The reason is in data\last_run.txt
  start "" notepad data\last_run.txt
  pause
  exit /b 1
)
findstr /b NOTE data\last_run.txt
py dashboard.py
start "" dashboard.html
echo Done. The dashboard is open in your browser.
pause
