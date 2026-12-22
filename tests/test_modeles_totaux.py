"""Écran des modèles : l'arbre compte les fiches d'un modèle et de ses sous-modèles (comme la barre de gauche),
et l'adresse d'un modèle accepte son nom affiché (« #/modele/Histoire » pour Événement)."""

from pathlib import Path

from fastapi.testclient import TestClient

from omnipotent import modeles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


def test_le_nom_affiche_ouvre_le_modele(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    cx = ouvrir(base)
    assert modeles._type_id(cx, "Histoire") == modeles._type_id(cx, "Événement")
    client = TestClient(creer_app(base, auteur="Kothor"))
    m = client.get("/api/modeles/Histoire").json()
    assert m["type"] == "Événement" and m["libelle"] == "Histoire"
    r = client.post("/api/modeles/Histoire/regles", json={"regles": {"Histoire:Personnages": "obligatoire"}})
    assert r.status_code == 200 and modeles.regle(cx, "Événement prolongé", "Histoire:Personnages") == "obligatoire"


def test_l_arbre_compte_les_sous_modeles():
    page = (SRC / "App.svelte").read_text(encoding="utf-8")  # barre de gauche, mode « Modèles »
    assert "{nombre(t.total)}" in page and "directement dans ce modèle" in page
    assert "codeModele(types, route.param)" in page  # adresse avec le nom affiché
