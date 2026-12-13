"""Une longue liste de l'encart est donnée en entier et défile, au lieu d'être coupée."""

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


def _reunion(cx, n):
    e = ed.Edition(cx, "Claude")
    ev = e.creer("Événement ponctuel", "Grande réunion", champs={"début": "1920"})
    for i in range(n):
        e.lier(ev, "Histoire:Personnages", e.creer("Personnage", f"Participant {i}"))
    return next(x for x in ed.fiche(cx, ev)["encart"] if x["libelle"] == "Personnages")


def test_longue_liste_entiere(cx):
    ligne = _reunion(cx, 12)
    assert len(ligne["valeurs"]) == 12 and ligne["reste"] == 0


def test_hauteur_visible_donnee(cx):
    ligne = _reunion(cx, 12)
    assert ligne["max"] == 5  # 5 lignes visibles, le reste en défilant


def test_liste_entiere_plus_repetee_dans_la_page(cx):
    assert _reunion(cx, 12)["cache"] == {"lien": "Histoire:Personnages"}


def test_interface_fait_defiler():
    src = ICI.parent / "interface" / "src"
    fiche = (src / "Fiche.svelte").read_text(encoding="utf-8")
    css = (src / "style.css").read_text(encoding="utf-8")
    assert "faire défiler" in fiche and "e.max" in fiche and ".defile" in css
    assert "LIGNES_DEFILE = 10" in fiche  # au moins 10 lignes visibles à la fois (demandé par Kothor)
