"""Raccourci Windows « omnipotent », avec le logo, pour lancer l'application.

Un fichier .bat ne peut pas porter d'icône : on crée un raccourci (.lnk) vers omnipotent.bat qui,
lui, en a une. Il est posé dans le dossier d'omnipotent et sur le bureau. La création passe par
PowerShell (présent sur tout Windows) ; les chemins lui sont donnés par des variables
d'environnement, pour ne pas avoir à les protéger dans la ligne de commande.
"""

import hashlib
import os
import shutil
import sys
from pathlib import Path

from omnipotent.processus import lancer

RACINE = Path(__file__).resolve().parent.parent  # dossier du dépôt : omnipotent.bat, omnipotent.ico
DOSSIER_ICONES = "icones-raccourci"  # copies datées de l'icône (ignorées par git)

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$dossiers = @($env:OMNI_DOSSIERS -split '\|' | Where-Object { $_ })
if ($env:OMNI_BUREAU -eq '1') { $dossiers += [Environment]::GetFolderPath('Desktop') }
foreach ($d in $dossiers) {
  $l = $shell.CreateShortcut((Join-Path $d 'omnipotent.lnk'))
  $l.TargetPath = $env:OMNI_CIBLE
  $l.WorkingDirectory = Split-Path $env:OMNI_CIBLE
  $l.IconLocation = "$($env:OMNI_ICONE),0"
  $l.WindowStyle = 7
  $l.Description = 'Lancer omnipotent'
  $l.Save()
  Write-Output (Join-Path $d 'omnipotent.lnk')
}
"""


class ErreurRaccourci(Exception):
    pass


def icone_versionnee(racine: Path = RACINE) -> Path:
    """Copie de omnipotent.ico dont le nom dépend du contenu (omnipotent-<empreinte>.ico).

    Windows garde en mémoire l'icône d'un fichier d'après son chemin : un raccourci qui pointe toujours vers
    « omnipotent.ico » garderait l'ancienne image quand le logo change. Avec un nouveau nom à chaque logo,
    il prend le nouveau tout de suite. Les copies des anciens logos sont retirées.
    """
    source = racine / "omnipotent.ico"
    empreinte = hashlib.sha256(source.read_bytes()).hexdigest()[:10]
    dossier = racine / DOSSIER_ICONES
    dossier.mkdir(exist_ok=True)
    cible = dossier / f"omnipotent-{empreinte}.ico"
    if not cible.exists():
        shutil.copyfile(source, cible)
    for ancienne in dossier.glob("omnipotent-*.ico"):
        if ancienne != cible:
            ancienne.unlink(missing_ok=True)
    return cible


def rafraichir_icones() -> None:
    """Demande à Windows de relire ses icônes (sans effet ailleurs ; un échec n'empêche rien)."""
    if sys.platform == "win32":
        try:
            lancer(["ie4uinit.exe", "-show"], capture_output=True)
        except OSError:
            pass


def creer_raccourcis(dossiers: list[Path] | None = None, bureau: bool = True,
                     racine: Path = RACINE) -> list[str]:
    """Crée les raccourcis ; renvoie leurs chemins. Seulement sous Windows."""
    if sys.platform != "win32":
        raise ErreurRaccourci("les raccourcis ne se créent que sous Windows")
    dossiers = [racine] if dossiers is None else dossiers
    env = dict(os.environ, OMNI_CIBLE=str(racine / "omnipotent.bat"), OMNI_ICONE=str(icone_versionnee(racine)),
               OMNI_DOSSIERS="|".join(str(d) for d in dossiers), OMNI_BUREAU="1" if bureau else "0")
    r = lancer(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", SCRIPT], env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise ErreurRaccourci(f"création du raccourci impossible : {r.stderr.strip()}")
    rafraichir_icones()
    return [ligne for ligne in r.stdout.splitlines() if ligne.strip()]
