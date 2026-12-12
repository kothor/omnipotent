@echo off
rem Installation d'omnipotent sous Windows (une seule fois). Double-cliquer sur ce fichier.
rem Il faut avoir installé Git et Python (voir docs/installation.md).
chcp 65001 > nul
cd /d "%~dp0"
where git > nul 2>&1 || (echo Git n'est pas installe : voir docs\installation.md & pause & exit /b 1)
where py > nul 2>&1 && (set PY=py) || (set PY=python)
%PY% --version > nul 2>&1 || (echo Python n'est pas installe : voir docs\installation.md & pause & exit /b 1)
echo 1/4 Environnement Python...
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv || (pause & exit /b 1)
echo 2/4 Installation d'omnipotent...
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
".venv\Scripts\python.exe" -m pip install -q -e . || (pause & exit /b 1)
echo 3/4 Telechargement des donnees (environ 250 Mo, quelques minutes)...
if not exist "..\omnipotent-donnees\.git" (
  git -c core.autocrlf=false clone https://github.com/kothor/omnipotent-donnees.git ..\omnipotent-donnees || (pause & exit /b 1)
)
git -C ..\omnipotent-donnees config core.autocrlf false
echo 4/4 Construction de la base (quelques minutes sous Windows)...
".venv\Scripts\python.exe" -m omnipotent recuperer || (pause & exit /b 1)
echo.
".venv\Scripts\python.exe" -m omnipotent raccourci > nul 2>&1
echo Installation terminee. Pour travailler : double-cliquer sur le raccourci omnipotent du bureau
echo (ou sur omnipotent.bat).
pause
