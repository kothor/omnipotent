"""Historique : un résumé de chaque changement au lieu du seul « modification »."""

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


def _dernier(cx, o):
    return ed.historique(cx, o, 1)[0]["resume"]


def test_resume_de_chaque_sorte_de_changement(cx):
    e = ed.Edition(cx, "Claude")
    o = ed.resoudre(cx, "Nestor Makhno")
    e.modifier(o, note="Nouvelle note")
    assert _dernier(cx, o) == "note modifiée"
    e.lier(o, "Personnages:Culture", "Chiite")
    assert _dernier(cx, o) == "lien ajouté : Culture → Chiite"
    e.delier(o, "Personnages:Culture", "Chiite")
    assert _dernier(cx, o) == "lien retiré : Culture → Chiite"
    e.modifier(o, alias=["Batko"], etat="à relire")
    assert _dernier(cx, o) == "autre nom ajouté : Batko ; état : validée → à relire"
    e.modifier(o, nom="Nestor Ivanovitch Makhno")
    assert _dernier(cx, o).startswith("nom : Nestor Makhno → Nestor Ivanovitch Makhno")
    e.supprimer(o)
    assert _dernier(cx, o) == "mise à la corbeille"
    e.restaurer(o)
    assert _dernier(cx, o) == "sortie de la corbeille"


def test_resume_champs_et_creation(cx):
    e = ed.Edition(cx, "Claude")
    o = e.creer("Événement ponctuel", "Essai", champs={"début": "1917"})
    assert _dernier(cx, o) == "fiche créée"
    e.modifier(o, champs={"début": "1918-03"})
    assert _dernier(cx, o) == "début : 1917 → 1918-03"


def test_libelle_renomme_pas_pris_pour_un_lien_change(cx):
    avant = {"relations": {"Personnages": ["x"]}, "note": "a"}
    apres = {"relations": {"Événements": ["x"]}, "note": "a"}
    assert ed.resumer_changement(cx, "modification", avant, apres, "Claude") == "modification (sans changement visible)"


def test_resume_dans_la_fiche_et_l_interface(cx):
    o = ed.resoudre(cx, "Nestor Makhno")
    ed.Edition(cx, "Claude").modifier(o, note="Autre")
    assert ed.fiche(cx, o)["historique"][0]["resume"] == "note modifiée"
    js = "".join(p.read_text(encoding="utf-8") for p in (ICI.parent / "omnipotent" / "statique" / "assets").glob("*.js"))
    assert ".resume??" in js  # le résumé, sinon l’action
