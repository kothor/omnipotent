"""Bouton « + Nouveau… » (Kothor, 16/12) : à gauche de la recherche, il suit le mode (fiche, modèle, tag, valeur) ;
plus rien ne se crée depuis la barre de gauche."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import familles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition import objets
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return b


def test_creer_un_tag_racine_sous_un_axe_ou_sous_un_tag(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    racine = e.creer_tag("Thème du récit")
    assert racine == "axe:theme-du-recit"
    sous_axe = e.creer_tag("Tragédie", racine, "Finit mal")
    assert sous_axe == "terme:theme-du-recit:Tragédie"
    sous_tag = e.creer_tag("Tragédie antique", sous_axe)
    t = objets.tag(cx, sous_tag)
    assert [c["libelle"] for c in t["chemin"]] == ["Thème du récit", "Tragédie"]
    assert objets.tag(cx, sous_axe)["definition"] == "Finit mal"
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.creer_tag("Thème du récit")
    with pytest.raises(ed.ErreurEdition, match="inconnu"):
        e.creer_tag("X", "terme:rien:Rien")


def test_api_creer_modele_tag_valeur(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles", json={"nom": "Navire", "famille": "Entité"})
    assert r.status_code == 200, r.text
    assert familles.famille(ouvrir(base), "type:Navire") == familles.ENTITE
    r = client.post("/api/tag/creer", json={"nom": "Marine", "sous": None})
    assert r.status_code == 200 and r.json()["id"] == "axe:marine"
    r = client.post("/api/valeur/creer", json={"libelle": "Tonnage", "nature": "nombre"})
    assert r.status_code == 200 and r.json()["type"] == "nombre"
    assert client.post("/api/valeur/creer", json={"libelle": "Tonnage", "nature": "texte"}).status_code == 400


def test_bouton_suit_le_mode_et_la_barre_ne_cree_plus():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    types = (SRC / "types.js").read_text(encoding="utf-8")
    barre = app[app.index('<header class="barre">'):]
    # à gauche de la recherche
    assert barre.index('class="bouton-nouveau"') < barre.index("<Recherche ")
    for texte in ("+ Nouvelle fiche", "+ Nouveau modèle", "+ Nouveau tag", "+ Nouvelle valeur"):
        assert texte in types
    nav = app[app.index("<nav>"):app.index("</nav>")]
    assert "+ Nouveau" not in nav and "+ Nouvelle" not in nav and "commencerCreation" not in app
    for page in ("nouveau-modele", "nouveau-tag", "nouvelle-valeur"):
        assert f'route.page === "{page}"' in app
