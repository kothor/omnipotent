"""Remplace le contenu d'un échantillon d'export Notion par du texte inventé, en gardant sa structure.

Le dépôt de code est public : l'échantillon de test ne doit pas contenir les vraies fiches de la base.
Ce script transforme un échantillon extrait par ``extraire_echantillon.py`` :

- chaque mot (titres, notes, libellés de liens, noms de fichiers) devient un mot inventé, toujours le
  même pour un même mot : les liens, les doublons de noms et les paires de fiches restent cohérents ;
- les mots-outils, les mots courts, les nombres, les dates et les identifiants Notion sont gardés ;
- les noms de colonnes, les valeurs de choix (Type, Sorte, Vérification…) et les catégories (concepts)
  sont gardés : ce sont eux que l'importeur lit pour classer ;
- les adresses web extérieures deviennent des adresses inventées (une même adresse donne toujours la même).

Usage : ``python -I outils/anonymiser_echantillon.py <échantillon réel> <dossier de sortie>``
Puis régénérer l'instantané : ``MAJ_INSTANTANE=1 pytest tests/test_import.py``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote, unquote

# Mots gardés tels quels : mots-outils, vocabulaire générique, mots lus par l'importeur.
_GARDES = """
les des une dans par pour sur avec sans sous entre est sont qui que quoi dont aux ses son leur leurs
puis mais plus pas non ont fait cette ces cet comme après avant depuis jusqu vers chez aussi même
tout tous toute toutes autre autres été être avoir très peu fin début elle elles ils lui eux
sources source wikidata citation traduction pertinence levé vérifié coupe ancienne ancien note notes
revoir histoire relations population références sans titre naissance mort apparition disparition
utilisées utilisée utilisés utilisé utilisee utilisees
république royaume empire parti armée gouvernement fédération confédération union guerre révolution
fondation territoire culture état colonne légion mandat transition internationale régional régionale
provisoire populaire général générale front ligue conseil congrès commandement forces armées
"""
GARDES = set(_GARDES.split())

VOYELLES, CONSONNES = "aeiou", "bcdfgklmnprstvz"
MOT = re.compile(r"[^\W\d_]+")
URL_EXTERNE = re.compile(r"https?://[^\s)\]>\"]+")
NOTION_P = re.compile(r"(https?://app\.notion\.com/p/)([^?\s)]*?)-?([0-9a-f]{32})")
# chemin relatif encodé (sans espace) ; peut contenir des parenthèses, même non fermées (titres tronqués)
CHEMIN = re.compile(r"\]\(((?!https?:)\S*?\.(?:md|csv))\)|\((\.\./\S*?\.(?:md|csv))\)|\(([^()\s/]+/\S*?\.csv)\)")
WIKIDATA_Q = re.compile(r"\bQ(\d+)\b")
LIEN_OU_CHEMIN = re.compile(f"{URL_EXTERNE.pattern}|{CHEMIN.pattern}")
CONCEPTS = "Concepts/"
# colonnes dont les valeurs sont gardées (choix, formules, catégories)
COLONNES_GARDEES = {"Catégories", "Type", "Sorte", "Biologie", "Vérification", "Vérif univers", "En cours",
                    "ID", "Année", "Population"}


def _graine(texte: str) -> int:
    return int(hashlib.sha256(texte.encode("utf-8")).hexdigest(), 16)


def mot_invente(mot: str) -> str:
    bas = mot.lower()
    if len(mot) <= 2 or bas in GARDES:
        return mot
    g, sortie = _graine(bas), []
    for i in range(max(3, min(len(mot), 9))):
        alphabet = CONSONNES if i % 2 == 0 else VOYELLES
        g, r = divmod(g, len(alphabet))
        sortie.append(alphabet[r])
    nouveau = "".join(sortie)
    if mot.isupper():
        return nouveau.upper()
    if mot[0].isupper():
        return nouveau.capitalize()
    return nouveau


def mots(texte: str) -> str:
    """Remplace chaque mot ; un mot collé à un chiffre (Q123, 2e, 1er) est gardé."""
    def un(m: re.Match) -> str:
        avant = texte[m.start() - 1] if m.start() else ""
        apres = texte[m.end()] if m.end() < len(texte) else ""
        if avant.isdigit() or apres.isdigit():
            return m.group(0)
        return mot_invente(m.group(0))
    return MOT.sub(un, texte)


def url_inventee(url: str) -> str:
    m = re.match(r"https?://(?:www\.)?wikidata\.org/wiki/Q(\d+)", url)
    if m:
        return f"https://www.wikidata.org/wiki/Q{_graine(m.group(1)) % 10**7}"
    hote = re.match(r"https?://([^/]+)", url).group(1)
    return f"https://{mot_invente(hote.split('.')[-2] if '.' in hote else hote).lower()}.exemple.org/" \
           f"{hashlib.sha256(url.encode()).hexdigest()[:10]}"


def _slug(texte: str) -> str:
    sans = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", sans).strip("-")


def chemin_invente(chemin: str) -> str:
    if CONCEPTS in chemin:
        return chemin
    parties = unquote(chemin).split("/")
    # les dossiers de base (Factions, Histoire…) et « .. » restent ; les noms de pages changent
    sortie = [p if p in ("..", ".") or i < len(parties) - 1 and _est_base(p) else mots(p)
              for i, p in enumerate(parties)]
    return "/".join(quote(p, safe="()'!*,-._~") for p in sortie)


BASES: set[str] = set()


def _est_base(nom: str) -> bool:
    return nom in BASES or nom in ("Concepts", "Worldbuilding")


def texte_invente(texte: str) -> str:
    """Texte libre : les liens sont reconstruits, le reste passe par ``mots``."""
    morceaux, fin = [], 0
    for m in LIEN_OU_CHEMIN.finditer(texte):
        morceaux.append(_hors_liens(texte[fin:m.start()]))
        brut = m.group(0)
        if brut.startswith("http"):
            n = NOTION_P.match(brut)
            if n:
                morceaux.append(f"{n.group(1)}{_slug(mots(n.group(2).replace('-', ' ')))}-{n.group(3)}"
                                + brut[n.end():])
            elif re.match(r"https?://app\.notion\.com/", brut):
                morceaux.append(brut)
            else:
                morceaux.append(url_inventee(brut))
        else:
            chemin = next(g for g in m.groups() if g)
            debut = brut.index(chemin)
            morceaux.append(brut[:debut] + chemin_invente(chemin) + brut[debut + len(chemin):])
        fin = m.end()
    morceaux.append(_hors_liens(texte[fin:]))
    return "".join(morceaux)


def _hors_liens(texte: str) -> str:
    return WIKIDATA_Q.sub(lambda m: f"Q{_graine(m.group(1)) % 10**7}", mots(texte))


def valeur_inventee(colonne: str, valeur: str) -> str:
    if colonne in COLONNES_GARDEES or "(date)" in colonne or re.match(r"(Année|Mois|Jour)\b", colonne):
        return valeur
    return texte_invente(valeur)


def page_inventee(texte: str, colonnes: list[str]) -> str:
    lignes, sortie, dans_proprietes = texte.split("\n"), [], True
    for i, ligne in enumerate(lignes):
        if i == 0 and ligne.startswith("# "):
            sortie.append("# " + texte_invente(ligne[2:]))
            continue
        cle, sep, valeur = ligne.partition(": ")
        if dans_proprietes and sep and cle in colonnes:
            sortie.append(f"{cle}: {valeur_inventee(cle, valeur)}")
            continue
        if ligne.startswith("#"):
            dans_proprietes = False
        sortie.append(texte_invente(ligne))
    return "\n".join(sortie)


def csv_invente(texte: str) -> str:
    lignes = list(csv.reader(io.StringIO(texte)))
    entete = lignes[0]
    sortie = io.StringIO()
    w = csv.writer(sortie, lineterminator="\n")
    w.writerow(entete)
    for ligne in lignes[1:]:
        w.writerow([valeur_inventee(c, v) for c, v in zip(entete, ligne)])
    return sortie.getvalue()


def main(source: Path, cible: Path) -> None:
    racine = next(source.rglob("*_all.csv")).parent
    BASES.update(p.name for p in racine.iterdir() if p.is_dir())
    colonnes = {}
    for f in racine.glob("*_all.csv"):
        base = re.sub(r" [0-9a-f]{32}_all\.csv$", "", f.name)
        colonnes[base] = next(csv.reader(io.StringIO(f.read_text(encoding="utf-8-sig"))))
    for f in sorted(source.rglob("*")):
        if f.is_dir():
            continue
        relatif = f.relative_to(source)
        if f.suffix == ".csv":
            contenu, nom = csv_invente(f.read_text(encoding="utf-8-sig")), relatif
        elif f.suffix == ".md" and f.parent.name in colonnes:
            contenu = page_inventee(f.read_text(encoding="utf-8"), colonnes[f.parent.name])
            m = re.match(r"(.*?) ?([0-9a-f]{32}\.md)$", f.name)
            nom = relatif.with_name(f"{mots(m.group(1))} {m.group(2)}")
        else:
            contenu, nom = f.read_text(encoding="utf-8"), relatif
        (cible / nom).parent.mkdir(parents=True, exist_ok=True)
        (cible / nom).write_text(contenu, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
