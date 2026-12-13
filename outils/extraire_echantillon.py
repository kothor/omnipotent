"""Extrait de l'export Notion un petit échantillon cohérent pour les tests (TNR).

Usage : python -I outils/extraire_echantillon.py <export.zip> <dossier_sortie> <id1,id2,...> [max_pages_par_depart]

Part d'une ou plusieurs fiches, suit ses liens sur un niveau (puis un second tant que le plafond
n'est pas atteint), et recopie pour chaque page retenue son fichier .md et sa ligne
dans le CSV « _all » de sa base, en gardant l'arborescence de l'export.

Le résultat contient de vraies fiches : ne jamais le committer tel quel (le dépôt est public). Le passer
d'abord dans outils/anonymiser_echantillon.py (voir tests/echantillon/LISEZMOI.md).
"""

import csv
import io
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from omnipotent.notion.liens import extraire_ids

csv.field_size_limit(10**9)
ID_FICHIER = re.compile(r"([0-9a-f]{32})\.md$")


def lire_export(chemin):
    fichiers = {}

    def parcourir(z):
        for info in z.infolist():
            if info.filename.lower().endswith(".zip"):
                parcourir(zipfile.ZipFile(io.BytesIO(z.read(info))))
            elif not info.is_dir():
                fichiers[info.filename] = (z, info)

    parcourir(zipfile.ZipFile(chemin))
    return fichiers


def main(export, sortie, departs, plafond=30):
    fichiers = lire_export(export)
    pages = {m.group(1): nom for nom in fichiers if (m := ID_FICHIER.search(nom))
             and nom.startswith("Worldbuilding/") and nom.count("/") == 2}
    bases = {nom: fichiers[nom] for nom in fichiers
             if nom.startswith("Worldbuilding/") and nom.endswith("_all.csv") and nom.count("/") == 1}

    def texte(nom):
        z, info = fichiers[nom]
        return z.read(info).decode("utf-8")

    retenues = []
    for depart in departs.split(","):
        limite = len(retenues) + plafond
        if depart not in retenues:
            retenues.append(depart)
        frontiere = [depart]
        while frontiere and len(retenues) < limite:
            suivante = []
            for pid in frontiere:
                for cible in extraire_ids(texte(pages[pid])):
                    if cible in pages and cible not in retenues and len(retenues) < limite:
                        retenues.append(cible)
                        suivante.append(cible)
            frontiere = suivante

    sortie = Path(sortie)
    for pid in retenues:
        dest = sortie / pages[pid]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(texte(pages[pid]), encoding="utf-8")
    for nom_csv in bases:
        prefixe = nom_csv.rsplit(" ", 1)[0] + "/"
        titres = {Path(pages[p]).name for p in retenues if pages[p].startswith(prefixe)}
        if not titres:
            continue
        lignes = list(csv.reader(io.StringIO(texte(nom_csv).lstrip("﻿"))))
        # une ligne par page retenue : par l'ID quand la base en a un, sinon par le titre (autant de lignes que
        # de pages retenues de ce titre : une autre fiche du même nom n'a pas sa page dans l'échantillon)
        ids = {re.search(r"([0-9a-f]{32})\.md$", t).group(1) for t in titres}
        restants = Counter(re.sub(r" [0-9a-f]{32}\.md$", "", t) for t in titres)
        col_id = lignes[0].index("ID") if "ID" in lignes[0] else None
        gardees = [lignes[0]]
        for ligne in lignes[1:]:
            if not ligne:
                continue
            if col_id is not None:
                if ligne[col_id] in ids:
                    gardees.append(ligne)
            elif restants[ligne[0]] > 0:
                restants[ligne[0]] -= 1
                gardees.append(ligne)
        dest = sortie / nom_csv
        with dest.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(gardees)
    print(f"{len(retenues)} pages extraites vers {sortie}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 30)
