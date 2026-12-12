"""Lancement des programmes externes (git, PowerShell) sans fenêtre.

Sous Windows, omnipotent tourne sans console (pythonw, lancé par omnipotent.bat) : chaque programme
en ligne de commande qu'il lance ouvrirait alors sa propre fenêtre noire, aussitôt refermée (git est
appelé à chaque rafraîchissement de l'état de la synchronisation). ``CREATE_NO_WINDOW`` l'empêche.
"""

import subprocess
import sys

# valeur de subprocess.CREATE_NO_WINDOW (la constante n'existe que sous Windows)
CREATE_NO_WINDOW = 0x08000000


def lancer(args: list[str], **options) -> subprocess.CompletedProcess:
    """Comme subprocess.run, mais sans jamais ouvrir de fenêtre sous Windows."""
    if sys.platform == "win32":
        options["creationflags"] = options.get("creationflags", 0) | CREATE_NO_WINDOW
    return subprocess.run(args, check=options.pop("check", False), **options)
