"""Repère les valeurs écrites en dur dans l'interface (interface/src) : noms de modèles, de tags, de liens,
d'états ou de statuts recopiés dans le code au lieu d'être lus depuis le serveur, et couleurs écrites
ailleurs que dans les variables de style.css (Kothor, 22/12 : rien de nouveau codé en dur).

Sert au test garde-fou tests/test_garde_fou_en_dur.py ; se lance aussi seul :
    python outils/valeurs_en_dur.py        (liste ce qu'il trouve)
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SOURCES = RACINE / "interface" / "src"

# mots de l'interface elle-même, qui sont aussi des noms du catalogue de l'échantillon
MOTS_DE_L_INTERFACE = {"Type", "Autre"}

COULEUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(")
COMMENTAIRES = re.compile(r"<!--.*?-->|/\*.*?\*/|(?<![:\"'])//[^\n]*", re.DOTALL)


def mots_du_catalogue(cx) -> set[str]:
    """Les noms que l'interface doit lire du serveur : modèles, tags, liens, états et statuts."""
    from omnipotent.edition import commun

    def q(sql):
        return {r[0] for r in cx.execute(sql) if r[0]}

    mots = (q("SELECT code FROM type") | q("SELECT libelle FROM terme") | q("SELECT libelle FROM type_relation")
            | q("SELECT libelle_inverse FROM type_relation") | set(commun.ETATS) | set(commun.STATUTS))
    return {m for m in mots if len(m) > 2} - MOTS_DE_L_INTERFACE


def _fichiers(dossier: Path):
    return sorted(f for f in dossier.iterdir() if f.suffix in (".svelte", ".js"))


def _sans_commentaires(texte: str) -> str:
    return COMMENTAIRES.sub("", texte)


def noms_en_dur(dossier: Path, mots: set[str]) -> Counter:
    """(fichier, nom) → nombre de fois où le nom est écrit tel quel : entre guillemets ou seul entre deux
    balises (« "Faction" », « >validée< »)."""
    trouves: Counter = Counter()
    motif = {m: re.compile(r"[\"'`>]" + re.escape(m) + r"[\"'`<]") for m in mots}
    for f in _fichiers(dossier):
        texte = _sans_commentaires(f.read_text(encoding="utf-8"))
        for m, r in motif.items():
            n = len(r.findall(texte))
            if n:
                trouves[(f.name, m)] = n
    return trouves


def couleurs_en_dur(dossier: Path) -> list[str]:
    """Couleurs écrites hors des variables : dans un .svelte ou un .js, ou dans style.css ailleurs que sur une
    ligne qui déclare une variable (« --fond: #… »)."""
    trouvees = []
    for f in _fichiers(dossier):
        for i, ligne in enumerate(_sans_commentaires(f.read_text(encoding="utf-8")).splitlines(), 1):
            if COULEUR.search(ligne.replace("#[0-9a-fA-F]", "")):
                trouvees.append(f"{f.name}:{i}")
    css = dossier / "style.css"
    if css.exists():
        for i, ligne in enumerate(css.read_text(encoding="utf-8").splitlines(), 1):
            sans = re.sub(r"/\*.*?\*/", "", ligne)
            reste = re.sub(r"--[\w-]+\s*:[^;]*;?", "", sans)  # déclarations de variables : permises
            if COULEUR.search(reste):
                trouvees.append(f"style.css:{i}")
    return trouvees


def _echantillon():
    from omnipotent.base import ouvrir
    from omnipotent.notion.export import Export
    from omnipotent.notion.importer import importer

    cx = ouvrir(":memory:")
    importer(cx, Export(RACINE / "tests" / "echantillon"))
    return cx


if __name__ == "__main__":
    for (f, m), n in sorted(noms_en_dur(SOURCES, mots_du_catalogue(_echantillon())).items()):
        print(f"{f}\t{m}\t{n}")
    for c in couleurs_en_dur(SOURCES):
        print(f"{c}\tcouleur")
