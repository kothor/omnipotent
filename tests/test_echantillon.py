import csv
import re
from pathlib import Path

from omnipotent.notion.liens import extraire_ids

ECHANTILLON = Path(__file__).parent / "echantillon"
ID_FICHIER = re.compile(r"([0-9a-f]{32})\.md$")


def pages():
    return {ID_FICHIER.search(p.name).group(1): p
            for p in ECHANTILLON.rglob("*.md") if ID_FICHIER.search(p.name)}


def test_taille_et_bases():
    p = pages()
    assert len(p) == 100
    bases = {chemin.parent.name for chemin in p.values()}
    assert {"Factions", "Histoire", "Cultures", "Personnages", "Géographie"} <= bases


def test_chaque_page_a_un_titre():
    for chemin in pages().values():
        assert chemin.read_text(encoding="utf-8").startswith("# ")


def test_des_liens_internes_existent():
    p = pages()
    internes = sum(1 for chemin in p.values()
                   for cible in extraire_ids(chemin.read_text(encoding="utf-8")) if cible in p)
    assert internes > 100


def test_csv_lisibles():
    for chemin in ECHANTILLON.rglob("*_all.csv"):
        with chemin.open(encoding="utf-8", newline="") as f:
            lignes = list(csv.reader(f))
        assert lignes[0][0] == "Nom" and len(lignes) > 1
