"""Mode Modifier : tout (nom, note, champs, classements, autres noms ET liens) attend « Enregistrer ».

L'interface garde les changements de liens et de classements dans le formulaire et les envoie d'un bloc
avec le reste (/api/objets/{ref}/enregistrer) : tout passe, ou rien ; une seule ligne d'historique."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    return TestClient(creer_app(base, auteur="Kothor"))


def _id(client, q):
    return client.get("/api/chercher", params={"q": q}).json()[0]["id"]


def test_un_seul_enregistrement_pour_tout(client):
    o = client.post("/api/objets", json={"type": "Personnage", "nom": "Jean Test", "note": "Note."}).json()["id"]
    culture = _id(client, "Memicakem")
    assert client.post(f"/api/objets/{o}/liens", json={"relation": "Culture", "cible": culture}).status_code == 200
    autre = _id(client, "Talike Panipo")
    lignes_avant = len(client.get(f"/api/objets/{o}/historique").json())
    r = client.post(f"/api/objets/{o}/enregistrer", json={
        "note": "Nouvelle note.", "classer": ["sorte:Guerre"],
        "delier": [{"relation": "Culture", "cible": culture}],
        "lier": [{"relation": "Culture", "cible": autre}]})
    assert r.status_code == 200, r.text
    f = client.get(f"/api/objets/{o}").json()
    assert f["note"] == "Nouvelle note."
    assert [x["id"] for x in f["relations"]["Culture"]["objets"]] == [autre]
    assert "Guerre" in [c["terme"] for c in f["classements_detail"]]
    h = client.get(f"/api/objets/{o}/historique").json()
    assert len(h) == lignes_avant + 1  # un seul « Enregistrer » = une seule ligne d'historique
    assert h[0]["auteur"] == "Kothor" and "note" in h[0]["resume"] and "lien" in h[0]["resume"]


def test_rien_n_est_garde_si_une_partie_echoue(client):
    o = client.post("/api/objets", json={"type": "Personnage", "nom": "Jean Test", "note": "Note."}).json()["id"]
    r = client.post(f"/api/objets/{o}/enregistrer", json={
        "note": "Changée.", "lier": [{"relation": "Culture", "cible": "Fiche qui n'existe pas"}]})
    assert r.status_code == 400 and "aucun objet" in r.json()["detail"]
    f = client.get(f"/api/objets/{o}").json()
    assert f["note"] == "Note." and "Culture" not in f["relations"]
    assert len(client.get(f"/api/objets/{o}/historique").json()) == 1  # la création seulement


def test_liens_seuls_et_rien_a_modifier(client):
    o = client.post("/api/objets", json={"type": "Personnage", "nom": "Jean Test"}).json()["id"]
    culture = _id(client, "Memicakem")
    r = client.post(f"/api/objets/{o}/enregistrer", json={"lier": [{"relation": "Culture", "cible": culture}]})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/objets/{o}").json()["relations"]["Culture"]["objets"][0]["id"] == culture
    r = client.post(f"/api/objets/{o}/enregistrer", json={})
    assert r.status_code == 400 and "rien à modifier" in r.json()["detail"]


def test_l_interface_n_ecrit_plus_rien_avant_enregistrer():
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    # plus aucun appel direct pour un lien, un classement ou un autre nom en mode Modifier
    assert "api.lier(" not in fiche and "api.delier(" not in fiche
    assert "classer: [`" not in fiche and "retirer_alias: [t]" not in fiche
    assert "api.enregistrer(id, d)" in fiche and "d.lier" in fiche and "d.delier" in fiche
    # ce qui attend « Enregistrer » se voit : élément barré, liste « À ajouter », barre du bas
    assert "a-retirer" in fiche and "À ajouter" in fiche and "barre-edition" in fiche
    assert "enregistrer:" in (SRC / "api.js").read_text(encoding="utf-8")
