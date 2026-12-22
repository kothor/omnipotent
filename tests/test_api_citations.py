"""Panneau « Citer » de la fiche (maquette acceptée par Kothor le 22/12) : l'API cite un passage, une propriété,
change, retire et retient une citation."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "test.db"
    cx = ouvrir(base)
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    e.creer("Événement", "Traité d'essai", champs={"début": "1802"}, note="Un traité signé à Bassein.")
    cx.commit()
    return TestClient(creer_app(base, auteur="Kothor"))


def _id(client):
    return client.get("/api/chercher", params={"q": "Traité d'essai"}).json()[0]["id"]


def test_citer_un_passage_puis_le_retirer(client):
    o = _id(client)
    r = client.post(f"/api/objets/{o}/citations", json={"source": "https://exemple.org/a", "passage": "signé à Bassein",
                                                         "extrait": "« signed »", "traduction": "« signé »"})
    assert r.status_code == 200, r.text
    f = client.get(f"/api/objets/{o}").json()
    assert f["note"] == "Un traité signé à Bassein[^1]."
    c = f["citations"][0]
    assert (c["numero"], c["passage"], c["traduction"]) == (1, True, "« signé »")
    assert client.post(f"/api/objets/{o}/citations/1", json={"retirer": True}).status_code == 200
    assert client.get(f"/api/objets/{o}").json()["note"] == "Un traité signé à Bassein."


def test_citer_une_propriete_changer_et_retenir(client):
    o = _id(client)
    assert client.get(f"/api/objets/{o}/citables").json() == [{"nom": "début", "valeur": "1802", "lien": False}]
    client.post(f"/api/objets/{o}/citations", json={"source": "https://exemple.org/a", "sur": "début"})
    r = client.post(f"/api/objets/{o}/citations", json={"source": "https://exemple.org/b", "sur": "début",
                                                         "valeur": "1803", "identifiant": "p. 2"})
    assert r.status_code == 200, r.text
    f = client.get(f"/api/objets/{o}").json()
    assert f["desaccords"][0]["autres"][0]["valeur"] == "1803"
    client.post(f"/api/objets/{o}/citations/2", json={"sur": "début=1802", "commentaire": "à vérifier"})
    assert client.get(f"/api/objets/{o}").json()["citations_proprietes"][1]["commentaire"] == "à vérifier"
    assert client.post(f"/api/objets/{o}/citations/2", json={"sur": "début", "retenir": True}).status_code == 200
    f = client.get(f"/api/objets/{o}").json()
    assert [c["valeur"] for c in f["champs"] if c["champ"] == "début"] == ["1803"]


def test_passage_introuvable_message_lisible(client):
    o = _id(client)
    r = client.post(f"/api/objets/{o}/citations", json={"source": "https://exemple.org/a", "passage": "Madras"})
    assert r.status_code == 400 and "introuvable" in r.json()["detail"]


def test_fiabilite_suit_la_liste_du_modele_meme_renommee(tmp_path):
    """Rien en dur (Kothor, 22/12) : les niveaux et leur ordre sont ceux de la liste du modèle Source ; renommer la
    propriété dans l'appli ne casse rien (son code reste)."""
    cx = ouvrir(tmp_path / "b.db")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    e.enregistrer_modele("Source", proprietes=[{"nom": "Fiabilité", "type": "choix", "nombre": "0-1",
                                                "options": ["Archives", "Témoignage"]}])
    e.creer("Événement", "Traité d'essai", champs={"début": "1802"})
    e.citer("Traité d'essai", ["https://exemple.org/a"], sur="début")
    s = ed.fiche(cx, ed.resoudre(cx, "Traité d'essai"))["citations_proprietes"][0]["source_id"]
    e.modifier(s, champs={"Fiabilité": "Témoignage"})
    e.renommer_champ("Source", "Fiabilité", "Confiance")
    e.citer("Traité d'essai", ["https://exemple.org/b"], sur="début", valeur="1803")
    s2 = ed.fiche(cx, ed.resoudre(cx, "Traité d'essai"))["citations_proprietes"][1]["source_id"]
    e.modifier(s2, champs={"Confiance": "Archives"})
    from omnipotent.edition import citations
    assert citations.fiabilite(cx, s) == (1, "Témoignage") and citations.fiabilite(cx, s2) == (0, "Archives")


def test_sources_cherchees_et_source_fichier_par_le_serveur(client):
    """Rien en dur dans l'interface (Kothor, 22/12) : le serveur seul connaît le modèle des sources."""
    o = _id(client)
    client.post(f"/api/objets/{o}/citations", json={"source": "https://exemple.org/archives-bassein"})
    trouvees = client.get("/api/sources", params={"q": "archives bassein"}).json()
    assert trouvees and {r["type"] for r in trouvees} == {"Page web"}
    r = client.post("/api/sources/fichier", params={"nom": "traite.csv"}, content=b"article;texte\n1;cession\n")
    assert r.status_code == 200, r.text
    f = client.get(f"/api/objets/{r.json()['id']}").json()
    assert f["type"] == "Source" and f["noms"][0]["texte"] == "traite.csv" and f["fichiers"]
