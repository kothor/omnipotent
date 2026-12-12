@echo off
rem Lance omnipotent sous Windows : met à jour le code, récupère les données, ouvre l'interface.
rem Double-cliquer sur ce fichier. Pour arrêter : fermer cette fenêtre.
chcp 65001 > nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo L'installation n'est pas faite : lancer d'abord installer-windows.bat
  pause
  exit /b 1
)
echo Mise a jour du code...
git pull -q --ff-only || echo (code non mis a jour, on continue avec la version actuelle)
".venv\Scripts\python.exe" -m pip install -q -e . > nul
echo Recuperation des donnees...
".venv\Scripts\python.exe" -m omnipotent recuperer
if errorlevel 1 (
  echo.
  echo La recuperation a echoue : voir le message ci-dessus, et demander a Claude si besoin.
  echo L'interface s'ouvre quand meme, sur la version locale.
  pause
)
".venv\Scripts\python.exe" -m omnipotent interface
