"""Range les lignes de journal en attente (changelog.d/*.md) dans CHANGELOG.md.

Chaque PR écrit sa ligne dans un fichier à elle (changelog.d/<sujet>.md) : deux PR menées en même temps
ne modifient jamais le même endroit. Après la fusion, ce script (lancé par l'action « Après fusion »)
les place en tête de la version en cours de CHANGELOG.md — la plus récemment ajoutée en haut — puis
efface les fichiers.

    python outils/journal.py [dossier du dépôt]
"""

import subprocess
import sys
from pathlib import Path

DOSSIER = "changelog.d"


def _ajoute_le(racine: Path, fichier: Path) -> int:
    """Heure (secondes) du premier commit qui a ajouté le fichier ; 0 s'il n'est pas encore commité."""
    try:
        r = subprocess.run(["git", "log", "--diff-filter=A", "--format=%ct", "--", str(fichier.relative_to(racine))],
                           cwd=racine, capture_output=True, text=True, check=True)
        heures = r.stdout.split()
        return int(heures[-1]) if heures else 0
    except (OSError, subprocess.CalledProcessError, ValueError):
        return 0


def en_attente(racine: Path) -> list[Path]:
    """Fichiers en attente, du plus ancien au plus récent (à égalité : par nom)."""
    fichiers = [f for f in (racine / DOSSIER).glob("*.md") if f.name.lower() != "readme.md"]
    return sorted(fichiers, key=lambda f: (_ajoute_le(racine, f) or float("inf"), f.name))


def inserer(journal: str, lignes: list[str]) -> str:
    """Ajoute les lignes juste sous le premier titre de version (« ## … »), en tête de cette version."""
    texte = journal.split("\n")
    for i, ligne in enumerate(texte):
        if ligne.startswith("## "):
            return "\n".join(texte[:i + 1] + lignes + texte[i + 1:])
    # pas encore de version : en créer une
    return "\n".join(texte + ["", "## (en cours)", *lignes, ""])


def ranger(racine: str | Path = ".") -> int:
    """Range les lignes en attente ; renvoie le nombre de fichiers rangés."""
    racine = Path(racine).resolve()
    fichiers = en_attente(racine)
    if not fichiers:
        return 0
    nouvelles: list[str] = []
    for f in reversed(fichiers):  # la plus récente en haut
        contenu = f.read_text(encoding="utf-8").strip()
        if contenu:
            nouvelles += [ligne.rstrip() for ligne in contenu.split("\n")]
    journal = racine / "CHANGELOG.md"
    ancien = journal.read_text(encoding="utf-8") if journal.exists() else "# Journal des changements\n"
    journal.write_text(inserer(ancien, nouvelles), encoding="utf-8", newline="\n")
    for f in fichiers:
        f.unlink()
    return len(fichiers)


if __name__ == "__main__":
    n = ranger(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(f"{n} ligne(s) de journal rangée(s) dans CHANGELOG.md." if n else "Aucune ligne de journal en attente.")
