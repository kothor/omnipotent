"""Encart de la fiche, comme l'infobox de Wikipédia : défini par type dans le catalogue."""

import json
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser

ICI = Path(__file__).parent


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _lignes(f):
    return {e["libelle"]: [" · ".join(s["texte"] for s in v) for v in e["valeurs"]] for e in f["encart"]}


def test_encart_dans_le_catalogue_des_types(cx):
    definition = json.loads(cx.execute("SELECT encart FROM type WHERE code='Personnage'").fetchone()[0])
    assert definition[0] == {"lien": "Personnages:Naissance", "libelle": "Naissance"}
    assert organiser(cx, CONFIG)["encarts"] == 0  # l'import l'a déjà posé


def test_encart_personnage(cx):
    lignes = _lignes(ed.fiche(cx, ed.resoudre(cx, "Nestor Makhno")))
    assert lignes["Naissance"][0].startswith("1888-11-07")
    assert lignes["Mort"][0].startswith("1934")
    assert lignes["Âge à la mort"] == ["46 ans"]
    assert "Anarchisme" in lignes["Culture"] and lignes["Espèce"] == ["Humain"]


def test_encart_evenement_herite_du_type_racine(cx):
    """« Événement ponctuel » n'a pas d'encart à lui : il prend celui d'« Événement »."""
    f = ed.fiche(cx, ed.resoudre(cx, "Guerre civile russe"))
    lignes = _lignes(f)
    assert lignes["Date"][0].startswith("1917-11-07")
    assert "Territoire russe européen" in lignes["Lieu"]


def test_encart_compte_et_reste(cx):
    f = ed.fiche(cx, ed.resoudre(cx, "Anarchisme"))
    lignes = _lignes(f)
    assert lignes["Factions liées"][0].isdigit() or lignes["Factions liées"][0].replace("\\u202f", "").isdigit()
    faction = next(e for e in ed.fiche(cx, ed.resoudre(cx, "Egypte"))["encart"] if e["libelle"] == "Culture dominante")
    assert len(faction["valeurs"]) <= 4


def test_fiche_sans_encart_et_historique_sans_encart(cx):
    cx.execute("UPDATE type SET encart = NULL")
    assert ed.fiche(cx, ed.resoudre(cx, "Nestor Makhno"))["encart"] == []


def test_interface_encart():
    js = "".join(p.read_text(encoding="utf-8") for p in (ICI.parent / "omnipotent" / "statique" / "assets").glob("*.js"))
    assert "encart-titre" in js
