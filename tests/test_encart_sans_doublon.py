"""Ce que l'encart montre en entier n'est plus répété dans la page."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _caches(f):
    return [e["cache"] for e in f["encart"]]


def test_encart_dit_ce_qu_il_montre_en_entier(cx):
    caches = _caches(ed.fiche(cx, ed.resoudre(cx, "Talike Panipo")))
    assert {"lien": "Personnages:Naissance"} in caches and {"lien": "Personnages:Culture"} in caches


def test_liste_trop_longue_reste_dans_la_page(cx, monkeypatch):
    monkeypatch.setattr(ed.lecture, "ENCART_PLAFOND", 5)  # la constante vit dans edition/lecture.py
    e = ed.Edition(cx, "Claude")
    ev = e.creer("Événement ponctuel", "Grande réunion", champs={"début": "1920"})
    for i in range(7):
        e.lier(ev, "Histoire:Personnages", e.creer("Personnage", f"Participant {i}"))
    ligne = next(x for x in ed.fiche(cx, ev)["encart"] if x["libelle"] == "Personnages")
    assert ligne["reste"] == 2 and ligne["cache"] == {}  # au-delà du plafond : la liste complète reste en bas


def test_culture_dominante_entiere_dans_l_encart(cx):
    ligne = next(x for x in ed.fiche(cx, ed.resoudre(cx, "Zubene"))["encart"] if x["libelle"] == "Culture dominante")
    assert ligne["reste"] == 0 and ligne["cache"] == {"lien": "Factions:Culture dominante"}


def test_interface_masque_les_doublons():
    js = "".join(p.read_text(encoding="utf-8") for p in (ICI.parent / "omnipotent" / "statique" / "assets").glob("*.js"))
    assert "e.cache" in js or ".cache??" in js
    assert "has(`univers`)" in js
