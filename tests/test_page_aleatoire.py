"""Bouton « Page aléatoire » (en haut à gauche) : ouvre une fiche du monde tirée au hasard, hors corbeille et
hors brouillons, sans les éléments spéciaux ni les modèles cachés (listes de la configuration, rien en dur)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition import recherche
from omnipotent.edition.commun import _code_racine
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _toutes_les_tirables(cx, monkeypatch, univers=None) -> set[str]:
    """Chaque fiche que le tirage peut donner : on force le hasard sur chaque rang, l'un après l'autre."""
    total = []
    monkeypatch.setattr(recherche.random, "randrange", lambda n: total.append(n) or 0)
    recherche.fiche_au_hasard(cx, univers)
    ids = set()
    for i in range(total[0]):
        monkeypatch.setattr(recherche.random, "randrange", lambda n, i=i: i)
        ids.add(recherche.fiche_au_hasard(cx, univers)["id"])
    return ids


def test_tirage_hors_corbeille_brouillons_et_elements_speciaux(cx, monkeypatch):
    e = ed.Edition(cx, "Kothor")
    brouillon = e.creer("Personnage", "Brouillon imaginaire", etat="brouillon")
    jetee = e.creer("Personnage", "Fiche jetée imaginaire")
    gardee = e.creer("Personnage", "Fiche gardée imaginaire")
    e.supprimer(jetee)
    ids = _toutes_les_tirables(cx, monkeypatch)
    assert gardee in ids and brouillon not in ids and jetee not in ids
    exclus = set(CONFIG["types_speciaux"]) | set(CONFIG["types_caches"])
    racines = {_code_racine(cx, ed.type_de(cx, o)) for o in ids}
    assert racines and not racines & exclus
    # toutes les autres fiches ordinaires peuvent sortir (pas de modèle oublié)
    ordinaires = {r[0] for r in cx.execute("SELECT id FROM objet WHERE supprime_le IS NULL "
                                           "AND etat_redaction != 'brouillon'")
                  if _code_racine(cx, ed.type_de(cx, r[0])) not in exclus}
    assert ids == ordinaires


def test_tirage_dans_un_univers(cx, monkeypatch):
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("univers", "Univers imaginaire", nouvel_axe="Univers")
    heros = e.creer("Personnage", "Héros imaginaire", classements=["univers:Univers imaginaire"])
    assert _toutes_les_tirables(cx, monkeypatch, "Univers imaginaire") == {heros}
    assert heros in _toutes_les_tirables(cx, monkeypatch)


def test_api_au_hasard(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    f = client.get("/api/au-hasard").json()
    assert f["id"] and f["nom"] and f["type"]
    assert client.get(f"/api/objets/{f['id']}").json()["id"] == f["id"]


def test_bouton_page_aleatoire_en_haut_a_gauche():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    logo = app.index('class="logo"')
    bouton = app.index('class="au-hasard"')
    assert logo < bouton < app.index("<nav>")  # sous le logo, avant l'arbre des modèles
    assert "Page aléatoire" in app and "api.auHasard(univers.choix)" in app
    assert "auHasard:" in (SRC / "api.js").read_text(encoding="utf-8")
