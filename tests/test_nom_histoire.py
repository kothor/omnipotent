"""La liste « Événement » s'affiche « Histoire », comme la base Notion ; le nom reste modifiable."""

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


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def test_evenement_s_affiche_histoire(cx):
    types = {t["code"]: t for t in ed.lister_types(cx)}
    assert types["Événement"]["libelle"] == "Histoire"
    assert types["Personnage"]["libelle"] == "Personnage"
    assert types["Événement ponctuel"]["libelle"] == "Événement ponctuel"  # les sous-types gardent leur nom
    assert vues.tableau(cx, "Événement", limite=1)["libelle"] == "Histoire"
    ev = cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id "
                    "WHERE t.code = 'Événement' LIMIT 1").fetchone()
    if ev:
        assert ed.fiche(cx, ev[0])["type_libelle"] == "Histoire"
    libelles = [t["libelle"] for t in ed.lister_types(cx)]
    assert libelles == sorted(libelles, key=str.casefold)  # rangés par nom affiché


def test_le_nom_de_la_fiche_du_type_l_emporte(cx):
    ed.Edition(cx, "Kothor").modifier("type:Événement", nom="Chroniques")
    assert {t["code"]: t["libelle"] for t in ed.lister_types(cx)}["Événement"] == "Chroniques"


def test_api_types_avec_libelle(tmp_path):
    base = tmp_path / "o.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    c.close()
    client = TestClient(creer_app(base, None, "Kothor"))
    assert {t["code"]: t["libelle"] for t in client.get("/api/types").json()}["Événement"] == "Histoire"
    assert client.post("/api/tableau", json={"type": "Événement", "limite": 1}).json()["libelle"] == "Histoire"


def test_badge_de_la_fiche_avec_la_famille(cx):
    e = ed.Edition(cx, "Kothor")
    assert ed.fiche(cx, e.creer("Événement ponctuel", "Essai ponctuel"))["type_libelle"] == "Histoire · ponctuel"
    assert ed.fiche(cx, e.creer("Événement", "Essai simple"))["type_libelle"] == "Histoire"
    assert ed.fiche(cx, e.creer("Personnage", "Essai perso"))["type_libelle"] == "Personnage"
