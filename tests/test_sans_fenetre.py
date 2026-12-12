"""Sous Windows, aucun programme lancé par omnipotent (git, PowerShell) ne doit ouvrir de fenêtre.

omnipotent tourne sans console (pythonw) : sans CREATE_NO_WINDOW, chaque appel à git ouvre une
console noire qui se referme aussitôt (signalé par Kothor : « plein de consoles » à chaque clic).
On se fait passer pour Windows et on note les options de chaque lancement.
"""

import subprocess
import sys

import pytest

from omnipotent import raccourci
from omnipotent.synchro import a_envoyer, recuperer

CREATE_NO_WINDOW = 0x08000000
VRAI_RUN = subprocess.run


@pytest.fixture
def faux_windows(monkeypatch):
    lancements = []

    def run(args, *a, **options):
        lancements.append((args, options.get("creationflags", 0)))
        if not VRAI_WINDOWS:
            options.pop("creationflags", None)  # sur Linux, l'option n'existe pas
        if args and args[0] == "powershell" and not VRAI_WINDOWS:
            return subprocess.CompletedProcess(args, 0, "", "")
        return VRAI_RUN(args, *a, **options)

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "run", run)
    return lancements


VRAI_WINDOWS = sys.platform == "win32"


def _sans_fenetre(lancements):
    assert lancements, "aucun programme lancé : le test ne vérifie rien"
    avec_fenetre = [args[:6] for args, drapeaux in lancements if not drapeaux & CREATE_NO_WINDOW]
    assert not avec_fenetre, f"lancés avec une fenêtre : {avec_fenetre}"


def test_git_lance_sans_fenetre(tmp_path, faux_windows):
    VRAI_RUN(["git", "init", "-q", "-b", "main", str(tmp_path / "donnees")], check=True)
    recuperer(tmp_path / "donnees", tmp_path / "base.db")
    a_envoyer(tmp_path / "donnees", tmp_path / "base.db")  # appelé à chaque rafraîchissement de l'interface
    _sans_fenetre(faux_windows)


def test_powershell_lance_sans_fenetre(tmp_path, faux_windows):
    raccourci.creer_raccourcis([tmp_path], bureau=False)
    _sans_fenetre(faux_windows)
