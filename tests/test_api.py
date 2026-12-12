"""API locale : chaque point d'accès répond comme prévu (sur l'échantillon)."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import envoyer

ICI = Path(__file__).parent


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    return TestClient(creer_app(base, auteur="Kothor"))


def test_lecture(client):
    assert client.get("/api/etat").json()["auteur"] == "Kothor"
    assert any(t["code"] == "Personnage" for t in client.get("/api/types").json())
    r = client.get("/api/chercher", params={"q": "makhno"}).json()
    assert r[0]["nom"] == "Nestor Makhno"
    page = client.get("/api/objets", params={"type": "Événement", "limite": 5}).json()
    assert page["total"] > 5 and len(page["objets"]) == 5
    f = client.get(f"/api/objets/{r[0]['id']}").json()
    assert f["type"] == "Personnage" and "Naissance" in f["relations"]
    assert client.get("/api/objets/Nestor Makhno").json()["id"] == r[0]["id"]  # par le nom
    assert any(t["code"] == "Personnages:Culture" for t in client.get(f"/api/objets/{r[0]['id']}/types-relation").json())
    assert "Guerre" in client.get("/api/axes/sorte/termes").json()
    assert [c["code"] for c in client.get("/api/types/Événement ponctuel/champs").json()] == ["début", "fin"]


def test_edition_et_historique(client):
    o = client.post("/api/objets", json={"type": "Personnage", "nom": "Jean Test", "note": "Note.",
                                         "sources": ["https://exemple.org/jean"]}).json()["id"]
    assert client.patch(f"/api/objets/{o}", json={"alias": ["J. T."], "classer": ["sorte:Guerre"]}).status_code == 200
    ukr = client.get("/api/chercher", params={"q": "Ukrainien"}).json()[0]["id"]
    assert client.post(f"/api/objets/{o}/liens", json={"relation": "Culture", "cible": ukr}).status_code == 200
    f = client.get(f"/api/objets/{o}").json()
    assert [n["texte"] for n in f["noms"]] == ["Jean Test", "J. T."]
    assert f["relations"]["Culture"]["objets"][0]["id"] == ukr
    assert client.post(f"/api/objets/{o}/liens/retirer", json={"relation": "Culture", "cible": ukr}).status_code == 200
    h = client.get(f"/api/objets/{o}/historique").json()
    assert [x["auteur"] for x in h] == ["Kothor"] * 4 and h[-1]["action"] == "création"


def test_erreurs_lisibles(client):
    r = client.get("/api/objets/Personne qui n'existe pas")
    assert r.status_code == 400 and "aucun objet" in r.json()["detail"]
    r = client.post("/api/objets", json={"type": "Type inventé", "nom": "x"})
    assert r.status_code == 400 and "type inconnu" in r.json()["detail"]
    o = client.get("/api/chercher", params={"q": "Guerre civile russe"}).json()[0]["id"]
    r = client.patch(f"/api/objets/{o}", json={"champs": {"début": "novembre 1917"}})
    assert r.status_code == 400 and "date illisible" in r.json()["detail"]


def test_synchro_par_l_api(tmp_path):
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git")], check=True)
    for poste in ("pc", "cloud"):
        subprocess.run(["git", "clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste)], check=True,
                       capture_output=True)
    importer(ouvrir(tmp_path / "cloud.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "cloud", tmp_path / "cloud.db", "Import initial")
    arrets = []
    # comme au lancement par omnipotent.bat : la récupération démarre avec le serveur
    client = TestClient(creer_app(tmp_path / "pc.db", tmp_path / "pc", recuperer_au_demarrage=True,
                                  arreter=lambda: arrets.append(1)))
    etat = _attendre(client)
    assert etat["travail"]["resultat"] is True and not etat["travail"]["erreur"]
    assert etat["base_presente"] and etat["a_envoyer"] is False
    o = client.get("/api/objets/Nestor Makhno").json()["id"]
    client.patch(f"/api/objets/{o}", json={"nom": "Nestor Makhno (pc)"})
    assert client.get("/api/etat").json()["a_envoyer"] is True
    assert client.post("/api/synchro/envoyer", json={"message": "  "}).status_code == 400
    assert client.post("/api/synchro/envoyer", json={"message": "Titre précisé"}).json() == {"envoye": True}
    assert client.get("/api/etat").json()["a_envoyer"] is False
    assert client.post("/api/synchro/recuperer").json() == {"lance": True}
    assert _attendre(client)["travail"]["resultat"] is False  # déjà à jour
    # bouton « Synchroniser » : message écrit à partir des fiches changées
    client.patch(f"/api/objets/{o}", json={"nom": "Nestor Makhno (pc, 2)"})
    assert client.post("/api/synchro").json() == {"lance": True}
    etat = _attendre(client)
    assert etat["travail"]["resultat"] == {"recupere": False, "envoye": True, "message": "1 fiche : Nestor Makhno (pc, 2)"}
    assert etat["a_envoyer"] is False and etat["travail"]["fini_le"]
    assert client.post("/api/arreter").json() == {"arrete": True}
    _attendre_que(lambda: arrets == [1])  # le ménage de fin se fait juste après la réponse


def _attendre_que(condition):
    import time
    for _ in range(300):
        if condition():
            return
        time.sleep(0.1)
    raise AssertionError("condition jamais remplie")


def _attendre(client):
    import time
    for _ in range(300):
        etat = client.get("/api/etat").json()
        if not etat["travail"]["en_cours"]:
            return etat
        time.sleep(0.1)
    raise AssertionError("la récupération ne se termine pas")


def test_quitter_sans_fonction_d_arret(client):
    assert client.post("/api/arreter").status_code == 400


def test_interface_servie(client):
    r = client.get("/")
    assert r.status_code == 200 and "omnipotent" in r.text
    assert client.get("/type/Faction").status_code == 200  # toute adresse renvoie l'interface
    assert client.get("/api/inexistant").status_code == 404
    logo = client.get("/logo.svg")  # les fichiers de l'interface sont servis tels quels
    assert logo.status_code == 200 and "<svg" in logo.text
    assert client.get("/../pyproject.toml").text == r.text  # rien hors de l'interface


def test_version_du_code(client):
    from omnipotent.api import version_code
    v = client.get("/api/etat").json()["version"]
    assert v == version_code() and len(v) == 12


def test_ancienne_version_arretee_au_lancement(tmp_path, monkeypatch):
    """Un serveur lancé avant une mise à jour est arrêté par le lanceur, qui prend sa place."""
    import socket
    import threading

    import uvicorn

    from omnipotent import __main__ as principal
    from omnipotent import api

    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    serveur = None

    def arreter():
        serveur.should_exit = True

    monkeypatch.setattr(api, "version_code", lambda: "ancienne")
    app = creer_app(base, auteur="Kothor", arreter=arreter)
    monkeypatch.undo()
    serveur = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    fil = threading.Thread(target=serveur.run, daemon=True)
    fil.start()
    for _ in range(100):
        if principal._serveur_lance(url):
            break
        threading.Event().wait(0.1)
    etat = principal._serveur_lance(url)
    assert etat["version"] == "ancienne" != api.version_code()
    assert principal._arreter_ancien(url)
    fil.join(10)
    assert not fil.is_alive() and principal._serveur_lance(url) is None


def test_sauvegarde_automatique(tmp_path):
    import time
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git")], check=True)
    subprocess.run(["git", "clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / "pc")], check=True,
                   capture_output=True)
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")
    client = TestClient(creer_app(tmp_path / "pc.db", tmp_path / "pc", sauvegarde_auto=0.2))
    client.post("/api/objets", json={"type": "Personnage", "nom": "Sauvegardé tout seul"})
    for _ in range(100):
        time.sleep(0.1)
        etat = client.get("/api/etat").json()
        if not etat["travail"]["en_cours"] and not etat["a_envoyer"]:
            break
    assert etat["travail"]["auto"] is True and etat["travail"]["resultat"]["envoye"] is True
    log = subprocess.run(["git", "-C", str(tmp_path / "depot.git"), "log", "-1", "--format=%s"], check=True,
                         capture_output=True, text=True).stdout.strip()
    assert log == "1 fiche : Sauvegardé tout seul"


def test_corbeille_par_l_api(client):
    o = client.get("/api/objets/Nestor Makhno").json()["id"]
    assert client.post(f"/api/objets/{o}/supprimer").status_code == 200
    assert [r["id"] for r in client.get("/api/corbeille").json()] == [o]
    assert client.get(f"/api/objets/{o}").json()["supprime_le"]
    assert all(r["id"] != o for r in client.get("/api/chercher", params={"q": "makhno"}).json())
    assert client.post(f"/api/objets/{o}/restaurer").status_code == 200
    assert client.get("/api/corbeille").json() == []


def test_vues_et_tableau(client):
    cols = client.get("/api/types/Événement/colonnes").json()
    assert {"sorte": "etat", "libelle": "État"} in cols and any(c["sorte"] == "lien" for c in cols)
    page = client.post("/api/tableau", json={"type": "Événement", "limite": 5}).json()
    assert page["total"] > 5 and len(page["lignes"]) == 5 and page["colonnes"]
    lien = next(c for c in cols if c["sorte"] == "lien" and c["sens"] == "sortant")
    colonnes = [{"sorte": "champ", "code": "début"}, {"sorte": lien["sorte"], "code": lien["code"]},
                {"sorte": "axe", "code": "sorte"}]
    page = client.post("/api/tableau", json={
        "type": "Événement", "colonnes": colonnes, "tri": {"colonne": colonnes[0], "sens": "asc"},
        "filtres": [{"sorte": "champ", "code": "début", "op": "apres", "valeur": "1917"}]}).json()
    debuts = [ligne["valeurs"][0] for ligne in page["lignes"]]
    assert debuts and all(d >= "1917" for d in debuts) and debuts == sorted(debuts)
    page = client.post("/api/tableau", json={"type": "Événement", "filtres": [
        {"sorte": "axe", "code": "sorte", "op": "a", "valeur": "Guerre"}]}).json()
    assert any(ligne["nom"] == "Guerre civile russe" for ligne in page["lignes"])
    # une vue enregistrée (fiche de type Vue), modifiable, puis à la corbeille
    assert client.get("/api/vues", params={"type": "Événement"}).json() == []
    v = client.post("/api/vues", json={"type": "Événement", "nom": "Guerres", "definition": {"colonnes": colonnes}}).json()["id"]
    client.patch(f"/api/vues/{v}", json={"nom": "Guerres et traités", "definition": {"colonnes": colonnes[:1]}})
    assert client.patch(f"/api/vues/{v}", json={"nom": "Guerres et traités"}).status_code == 200  # rien à changer
    liste = client.get("/api/vues", params={"type": "Événement"}).json()
    assert liste == [{"id": v, "nom": "Guerres et traités", "definition": {"colonnes": colonnes[:1]}}]
    assert client.get("/api/vues", params={"type": "Personnage"}).json() == []
    client.post(f"/api/objets/{v}/supprimer")
    assert client.get("/api/vues", params={"type": "Événement"}).json() == []
