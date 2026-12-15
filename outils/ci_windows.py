"""La CI doit-elle tester aussi sous Windows ? Oui seulement si la PR touche à ce qui se comporte
différemment sur le PC de Kothor : lanceur, synchronisation (git), fichiers de données, processus et
fenêtres, raccourci, scripts .bat/.ps1, dépendances, ou la CI elle-même. Après fusion, main est toujours
testé sous Windows.

    git diff --name-only origin/main...HEAD | python outils/ci_windows.py   → écrit « windows=true|false »
"""

import fnmatch
import sys

TOUCHE_WINDOWS = [
    "omnipotent/__main__.py",    # lanceur (interface, arrêt de l'ancienne version, sauvegarde auto)
    "omnipotent/synchro.py",     # git, fins de ligne
    "omnipotent/donnees.py",     # fichiers texte, chemins, encodage
    "omnipotent/processus.py",   # consoles sans fenêtre
    "omnipotent/raccourci.py",   # raccourci Windows
    "omnipotent/essai.py",       # « Essayer une PR » : venv, processus, effacement de dossiers
    "omnipotent/presence.py",    # marque de présence (git)
    "omnipotent/base.py",        # ouverture de la base, fichiers verrouillés
    "omnipotent/mise_a_jour.py", # mise à jour du code : git, nouvelle version détachée, pip
    "*.bat", "*.ps1", "*.ico",
    "pyproject.toml",
    ".github/workflows/*",
    "outils/ci_windows.py",
    "tests/test_synchro.py", "tests/test_donnees.py", "tests/test_conflits.py", "tests/test_sans_fenetre.py",
    "tests/test_raccourci.py", "tests/test_essai.py", "tests/test_presence.py", "tests/test_garde_fou_envoi.py",
    "tests/test_mise_a_jour.py",
]


def windows_necessaire(fichiers: list[str]) -> bool:
    return any(fnmatch.fnmatch(f, motif) for f in fichiers for motif in TOUCHE_WINDOWS)


if __name__ == "__main__":
    fichiers = [ligne.strip() for ligne in sys.stdin if ligne.strip()]
    print(f"windows={'true' if windows_necessaire(fichiers) else 'false'}")
