"""Longues listes de fiches liées en petit tableau : date, nom, champs communs."""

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


def _culture_avec_personnages(cx, n=7):
    e = ed.Edition(cx, "Claude")
    for i in range(n):
        p = e.creer("Personnage", f"Classe {i} imaginaire (~2020)", champs={"Effectif": str(1000 * (i + 1))},
                    creer_champ=True)
        e.lier(p, "Personnages:Culture", "Chiite")
    return ed.fiche(cx, ed.resoudre(cx, "Chiite"))


def test_longue_liste_en_tableau_avec_date_du_nom_et_champs(cx):
    f = _culture_avec_personnages(cx)
    g = next(g for g in f["relations_entrantes"].values() if g["type_relation"] == "Personnages:Culture")
    assert g["tableau"] and g["colonnes"] == ["Effectif"]
    o = g["objets"][0]
    assert o["date_nom"] == "vers 2020" and o["nom_court"] == "Classe 0 imaginaire"
    assert o["champs"]["Effectif"] == "1000"


def test_courte_liste_sans_tableau(cx):
    f = _culture_avec_personnages(cx, n=3)
    g = next(g for g in f["relations_entrantes"].values() if g["type_relation"] == "Personnages:Culture")
    assert "tableau" not in g


def test_factions_datees_par_leur_apparition_et_dans_l_ordre(cx):
    e = ed.Edition(cx, "Claude")
    annees = [1950, 1920, 1990, 1905, 1970, 1935]
    culture = e.creer("Culture", "Culture imaginaire")
    for i, an in enumerate(annees):
        fa = e.creer("Faction", f"Faction {i}")
        ev = e.creer("Événement ponctuel", f"Apparition {i}", champs={"début": str(an)})
        e.lier(fa, "Factions:Apparition", ev)
        e.lier(fa, "Factions:Culture dominante", culture)
    e.lier(e.creer("Faction", "Faction sans date"), "Factions:Culture dominante", culture)
    f = ed.fiche(cx, culture)
    g = f["relations_entrantes"]["Factions"]
    assert g["tableau"]
    assert [x.get("debut") for x in g["objets"]] == [*sorted(str(a) for a in annees), None]  # sans date : à la fin


def test_interface_tableau():
    js = "".join(p.read_text(encoding="utf-8") for p in (ICI.parent / "omnipotent" / "statique" / "assets").glob("*.js"))
    assert "tableau-liens" in js
