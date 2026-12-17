@echo off
rem Lance omnipotent sous Windows : met a jour le code, puis ouvre l'interface dans le navigateur.
rem Double-cliquer sur ce fichier (ou sur le raccourci « omnipotent » du bureau). Cette fenetre se ferme seule apres quelques secondes :
rem la recuperation des donnees s'affiche dans le navigateur. Pour arreter : bouton « Quitter ».
chcp 65001 > nul
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo L'installation n'est pas faite : lancer d'abord installer-windows.bat
  pause
  exit /b 1
)
echo Mise a jour du code...
set AVANT=
for /f %%i in ('git rev-parse HEAD 2^>nul') do set AVANT=%%i
git pull -q --ff-only || echo (code non mis a jour, on continue avec la version actuelle)
rem Ce que le pull n'a pas pu prendre (interface encore en construction juste apres une fusion) :
rem attendre qu'elle soit prete, puis prendre la nouvelle version (memes verifications que le bouton)
".venv\Scripts\python.exe" -m omnipotent mettre-a-jour
rem Reinstaller seulement si la liste des composants a change (pyproject.toml)
if defined AVANT (
  git diff --quiet %AVANT% HEAD -- pyproject.toml || (
    echo Mise a jour des composants...
    ".venv\Scripts\python.exe" -m pip install -q -e . > nul 2>&1
  )
)
rem Raccourci avec le logo (dossier d'omnipotent et bureau), cree une seule fois
if not exist "omnipotent.lnk" ".venv\Scripts\python.exe" -m omnipotent raccourci > nul 2>&1
echo Ouverture d'omnipotent dans le navigateur...
start "" ".venv\Scripts\pythonw.exe" -m omnipotent interface --recuperer
