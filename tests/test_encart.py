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
    lignes = _lignes(ed.fiche(cx, ed.resoudre(cx, "Talike Panipo")))
    assert lignes["Naissance"] == ["Naissance de Panipo"]  # la propriété telle quelle : la fiche liée
    assert lignes["Mort"] == ["Mort de Talike Panipo"]
    assert lignes["Âge à la mort"] == ["45 ou 46 ans"]  # mort connue à l'année seulement
    assert "Redopulil" in lignes["Culture"] and lignes["Espèce"] == ["Kogika"]


def test_encart_evenement_herite_du_type_racine(cx):
    """« Événement ponctuel » n'a pas d'encart à lui : il prend celui d'« Événement »."""
    f = ed.fiche(cx, ed.resoudre(cx, "Guerre dozoni rosum"))
    lignes = _lignes(f)
    assert lignes["Date"][0].startswith("1917-11-07")
    assert "Territoire rosum perafuca" in lignes["Lieu"]


def test_encart_compte_et_reste(cx):
    f = ed.fiche(cx, ed.resoudre(cx, "Redopulil"))
    lignes = _lignes(f)
    assert lignes["Factions liées"][0].isdigit() or lignes["Factions liées"][0].replace("\\u202f", "").isdigit()
    faction = next(e for e in ed.fiche(cx, ed.resoudre(cx, "Zubene"))["encart"] if e["libelle"] == "Culture dominante")
    assert len(faction["valeurs"]) <= 4


def test_fiche_sans_encart_et_historique_sans_encart(cx):
    cx.execute("UPDATE type SET encart = NULL")
    assert ed.fiche(cx, ed.resoudre(cx, "Talike Panipo"))["encart"] == []


def test_interface_encart():
    js = "".join(p.read_text(encoding="utf-8") for p in (ICI.parent / "omnipotent" / "statique" / "assets").glob("*.js"))
    assert "encart-titre" in js


@pytest.mark.parametrize("debut, fin, attendu", [
    ("1888-11-07", "1934-07-25", "45 ans"),  # Makhno : anniversaire pas encore passé
    ("1888-11-07", "1934-11-07", "46 ans"),  # le jour de l'anniversaire
    ("1888-11-07", "1934-12", "46 ans"),  # mois connu, différent : tranché
    ("1888-11-07", "1934-11", "45 ou 46 ans"),  # même mois, jour inconnu
    ("1888", "1934-07-25", "45 ou 46 ans"),
    ("-100-07-12", "-44-03-15", "55 ans"),  # avant notre ère
    ("2000-05-01", "2000-08-01", "moins d'un an"),
])
def test_age_tient_compte_du_mois_et_du_jour(debut, fin, attendu):
    assert ed.texte_duree(ed.duree_en_annees(debut, fin)) == attendu


def test_age_dates_inversees_ou_absentes():
    assert ed.duree_en_annees("1934", "1888") is None
    assert ed.duree_en_annees(None, "1934") is None


def test_encart_age_a_la_mort_date_complete(cx):
    o = ed.resoudre(cx, "Talike Panipo")
    mort = next(r for r in ed.fiche(cx, o)["relations"]["Mort"]["objets"])
    ed.Edition(cx, "test").modifier(mort["id"], champs={"début": "1934-07-25"})
    assert _lignes(ed.fiche(cx, o))["Âge à la mort"] == ["45 ans"]
