"""Jeux de données joints aux sources (fichiers CSV, TSV, TAB) : lecture, et ligne désignée par une citation.

Un jeu de données (Archigos, Correlates of War…) est joint à sa fiche Source comme une image
(``fichiers.ranger`` puis ``Edition.joindre``) : il voyage avec les données et ne change jamais (son nom est
l'empreinte de son contenu ; une nouvelle version est un autre fichier). Une citation de cette source désigne
une ligne par un **repère**, écrit dans sa localisation :

- ``obsid=GUA-1978`` : la ou les lignes dont la colonne ``obsid`` vaut ``GUA-1978`` ;
- ``country_name=Argentina ; date=1955-11-13`` : plusieurs conditions, toutes vraies ;
- ``ligne 12`` : la 12e ligne de données (l'en-tête n'est pas comptée), pour un fichier sans identifiant ;
- ``[Intra-StateWarData_v4.1.csv] WarNum=500`` : quand plusieurs jeux sont joints à la même source, le nom
  du fichier (sa légende) entre crochets, devant le repère, dit lequel (sinon : le dernier joint).

La colonne se reconnaît sans tenir compte des majuscules ; la valeur doit être exacte (espaces autour
ignorés), sinon elle est cherchée sans tenir compte des majuscules.
"""

import csv
import io
import re
from functools import lru_cache
from pathlib import Path

EXTENSIONS = {".csv": "text/csv", ".tsv": "text/tab-separated-values", ".tab": "text/tab-separated-values"}
LIGNE = re.compile(r"^\s*ligne\s+(\d+)\s*$", re.IGNORECASE)
CONDITION = re.compile(r"^\s*([^=;]+?)\s*=\s*(.*?)\s*$")
FICHIER = re.compile(r"^\s*\[([^\]]+)\]\s*(.*)$", re.DOTALL)


class ErreurTableau(Exception):
    pass


def est_tableau(nom: str) -> bool:
    return Path(nom or "").suffix.lower() in EXTENSIONS


def texte(contenu: bytes) -> str:
    """Le contenu en texte (UTF-8, avec ou sans BOM ; sinon Latin-1, courant dans les vieux jeux de données)."""
    if b"\x00" in contenu[:65536]:
        raise ErreurTableau("le fichier contient des octets nuls : ce n'est pas un tableau texte")
    try:
        return contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contenu.decode("latin-1")


def verifier(contenu: bytes, nom: str) -> None:
    """Refuse ce qui n'est pas un tableau texte lisible, avec un en-tête et au moins une colonne."""
    if not est_tableau(nom):
        raise ErreurTableau(f"« {nom} » n'est pas un tableau : formats acceptés "
                            f"{', '.join(e[1:] for e in EXTENSIONS)}")
    entete, _ = analyser(contenu, nom)
    if not entete or not any(c.strip() for c in entete):
        raise ErreurTableau(f"« {nom} » n'a pas de ligne d'en-tête")


def analyser(contenu: bytes, nom: str) -> tuple[list[str], list[list[str]]]:
    """(en-tête, lignes de données) ; séparateur : virgule pour .csv (point-virgule s'il domine), tabulation sinon."""
    t = texte(contenu)
    if Path(nom).suffix.lower() == ".csv":
        premiere = t.split("\n", 1)[0]
        sep = ";" if premiere.count(";") > premiere.count(",") else ","
    else:
        sep = "\t"
    lignes = [x for x in csv.reader(io.StringIO(t, newline=""), delimiter=sep) if x]
    if not lignes:
        raise ErreurTableau(f"« {nom} » est vide")
    return lignes[0], lignes[1:]


@lru_cache(maxsize=8)
def _lire(chemin: str, taille: int, modifie: float) -> tuple[list[str], list[list[str]]]:
    return analyser(Path(chemin).read_bytes(), chemin)


def lire(chemin: Path) -> tuple[list[str], list[list[str]]]:
    """Le fichier lu une seule fois tant qu'il ne change pas (il ne change jamais : son nom est son empreinte)."""
    s = Path(chemin).stat()
    return _lire(str(chemin), s.st_size, s.st_mtime)


def separer(repere: str | None) -> tuple[str | None, str]:
    """(fichier nommé entre crochets ou None, repère sans lui)."""
    m = FICHIER.match(repere or "")
    return (m.group(1).strip(), m.group(2).strip()) if m else (None, (repere or "").strip())


def est_repere(localisation: str | None) -> bool:
    """La localisation d'une citation désigne-t-elle une ligne (et non une page web) ?"""
    loc = separer(localisation)[1]
    if not loc or re.match(r"https?://", loc):
        return False
    return bool(LIGNE.match(loc)) or all(CONDITION.match(p) for p in loc.split(";") if p.strip())


def trouver(entete: list[str], lignes: list[list[str]], repere: str) -> list[int]:
    """Numéros (à partir de 1, en-tête non comptée) des lignes désignées par le repère."""
    repere = separer(repere)[1]
    m = LIGNE.match(repere or "")
    if m:
        n = int(m.group(1))
        if not 1 <= n <= len(lignes):
            raise ErreurTableau(f"pas de ligne {n} : le fichier en a {len(lignes)}")
        return [n]
    colonnes = {c.strip().lower(): i for i, c in reversed(list(enumerate(entete)))}
    conditions = []
    for partie in (repere or "").split(";"):
        if not partie.strip():
            continue
        c = CONDITION.match(partie)
        if not c:
            raise ErreurTableau(f"repère illisible : « {partie.strip()} » (attendu « colonne=valeur » ou « ligne N »)")
        if c.group(1).lower() not in colonnes:
            raise ErreurTableau(f"pas de colonne « {c.group(1)} » ; colonnes : {', '.join(entete)}")
        conditions.append((colonnes[c.group(1).lower()], c.group(2)))
    if not conditions:
        raise ErreurTableau("repère vide")

    def cellule(ligne: list[str], i: int) -> str:
        return ligne[i].strip() if i < len(ligne) else ""

    exactes = [n for n, x in enumerate(lignes, 1) if all(cellule(x, i) == v for i, v in conditions)]
    if exactes:
        return exactes
    return [n for n, x in enumerate(lignes, 1) if all(cellule(x, i).lower() == v.lower() for i, v in conditions)]


def extrait(chemin: Path, repere: str | None = None, debut: int | None = None, nombre: int = 100,
            autour: int = 10) -> dict:
    """Une partie du tableau à afficher : ``nombre`` lignes à partir de ``debut`` ; avec un repère et sans
    ``debut``, les lignes trouvées et ``autour`` lignes avant. ``erreur`` : le repère n'a pas pu être lu."""
    entete, lignes = lire(chemin)
    trouvees, erreur = [], None
    if repere and repere.strip():
        try:
            trouvees = trouver(entete, lignes, repere)
            if not trouvees:
                erreur = f"aucune ligne ne correspond à « {repere.strip()} »"
        except ErreurTableau as e:
            erreur = str(e)
    nombre = max(1, min(nombre, 1000))
    if debut is None:
        debut = max(1, trouvees[0] - autour) if trouvees else 1
    debut = max(1, min(debut, max(1, len(lignes) - nombre + 1)))
    if trouvees:  # toutes les lignes trouvées visibles, si elles tiennent dans la page
        nombre = max(nombre, min(trouvees[-1] - debut + 1 + autour, 1000))
    return {"entete": entete, "total": len(lignes), "debut": debut,
            "lignes": [[n, lignes[n - 1]] for n in range(debut, min(debut + nombre, len(lignes) + 1))],
            "trouvees": trouvees, "erreur": erreur}
