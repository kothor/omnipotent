"""Un onglet par état de rédaction dans les listes (Kothor, 21/12) : Validées, À relire, Brouillons, chacun
avec son nombre de fiches, à la place de « Toutes » et « Mes brouillons »."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import vues
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _noms(t):
    return [ligne["nom"] for ligne in t["lignes"]]


def test_un_onglet_par_etat(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer("Personnage", "Brouillon imaginaire", etat="brouillon")
    e.creer("Personnage", "Relecture imaginaire", etat="à relire")
    tout = vues.tableau(cx, "Personnage")
    etats = tout["etats"]
    assert etats["brouillon"] == 1 and etats["à relire"] >= 1 and etats["validée"] >= 1
    assert sum(etats.values()) == tout["total"] + tout["brouillons"]
    relire = vues.tableau(cx, "Personnage", etat="à relire")
    assert "Relecture imaginaire" in _noms(relire) and relire["total"] == etats["à relire"]
    assert _noms(vues.tableau(cx, "Personnage", etat="brouillon")) == ["Brouillon imaginaire"]
    validees = vues.tableau(cx, "Personnage", etat="validée")
    assert validees["total"] == etats["validée"] and "Relecture imaginaire" not in _noms(validees)


def test_api(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/tableau", json={"type": "Personnage", "etat": "validée"}).json()
    assert r["total"] == r["etats"]["validée"]


def test_onglets_dans_la_liste():
    page = (SRC / "Liste.svelte").read_text(encoding="utf-8")
    assert '["validée", "Validées"], ["à relire", "À relire"], ["brouillon", "Brouillons"]' in page
    assert ">Toutes<" not in page and "Mes brouillons (" not in page
