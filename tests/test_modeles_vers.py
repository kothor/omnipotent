"""Modèles des types : vers quelles fiches va chaque lien (colonne « Vers », demande de Kothor du 13/12).

Le type de lien n'est plus deviné par des statistiques : le modèle du type dit, pour chaque lien, vers quelles
fiches il va (un type, et au besoin une sorte : « Naissance » d'un personnage → Événement (Naissance)). En
mode Modifier, seuls les liens dont une cible correspond à la fiche choisie sont gardés, les plus précis
d'abord ; un seul : il est pris, plusieurs : on demande parmi eux. Les cibles de départ sont déduites des
fiches, puis Kothor les corrige dans la page Modèle."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees, modeles
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
NAISSANCE = "Personnages:Naissance"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _evenement(e: ed.Edition, nom: str, sorte: str | None = None, type_: str = "Événement ponctuel") -> str:
    return e.creer(type_, nom, classements=[f"sorte:{sorte}"] if sorte else [])


def test_cibles_de_depart_deduites_des_fiches(cx):
    proposees = modeles.deduire_vers(cx)
    perso = proposees["Personnage"]
    assert perso[NAISSANCE] == [{"type": "Événement", "sorte": "Naissance"}]
    assert perso["Personnages:Mort"] == [{"type": "Événement", "sorte": "Mort"}]
    assert perso["Personnages:Culture"] == [{"type": "Culture"}]
    assert "Personnages:Lieu de naissance" not in perso  # lien calculé : ne se saisit pas
    assert cx.execute("SELECT count(*) FROM vers_lien").fetchone()[0] == 0  # rien d'écrit sans « appliquer »
    ed.Edition(cx, "Claude").deduire_vers(appliquer=True)
    assert modeles.vers_propres(cx, modeles._type_id(cx, "Personnage"))[NAISSANCE] == perso[NAISSANCE]


def test_le_type_de_lien_vient_du_modele(cx):
    e = ed.Edition(cx, "Kothor")
    e.deduire_vers(appliquer=True)
    perso = ed.resoudre(cx, "Talike Panipo")
    # une naissance (même celle d'un autre) : Naissance, plus précis que « Événements » (tout événement)
    r = ed.type_lien(cx, perso, _evenement(e, "Naissance de quelqu'un d'autre", "Naissance"))
    assert r["relation"] == NAISSANCE and [p["code"] for p in r["possibles"]] == [NAISSANCE]
    assert ed.type_lien(cx, perso, _evenement(e, "Une mort", "Mort"))["relation"] == "Personnages:Mort"
    culture = cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id "
                         "WHERE t.code = 'Culture' LIMIT 1").fetchone()[0]
    assert ed.type_lien(cx, perso, culture)["relation"] == "Personnages:Culture"


def test_une_mort_n_est_pas_une_naissance_pour_un_evenement(cx):
    """Kothor : ajouter « Mort de X » à un événement ne doit jamais proposer Naissance."""
    e = ed.Edition(cx, "Kothor")
    e.deduire_vers(appliquer=True)
    evt = _evenement(e, "Un événement")
    r = ed.type_lien(cx, evt, _evenement(e, "Mort de quelqu'un", "Mort"))
    assert NAISSANCE not in [p["code"] for p in r["possibles"]]
    assert not any("Naissance" in p["libelle"] for p in r["possibles"])


def test_plusieurs_liens_possibles_on_demande(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Personnage", {}, {NAISSANCE: [{"type": "Événement"}], "Personnages:Mort": [{"type": "Événement"}]})
    r = ed.type_lien(cx, ed.resoudre(cx, "Talike Panipo"), _evenement(e, "Sans sorte"))
    assert r["relation"] == "" and {p["code"] for p in r["possibles"]} >= {NAISSANCE, "Personnages:Mort"}


def test_cibles_heritees_historisees_et_verifiees(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Lieu", {}, {"Géographie:Élément parent": [{"type": "Lieu"}]})
    m = modeles.modele(cx, "Région")  # un sous-type hérite des cibles de son type
    ligne = next(x for x in m["liens"] if x["lien"] == "Géographie:Élément parent")
    assert ligne["vers"] == [{"type": "Lieu"}] and ligne["vers_herite_de"] == "Lieu" and ligne["vers_propre"] is None
    h = ed.historique(cx, "type:Lieu")
    assert "« Élément parent » vers : Lieu" in h[0]["resume"]
    with pytest.raises(ed.ErreurEdition, match="type inconnu"):
        e.regler_liens("Lieu", {}, {"Géographie:Élément parent": [{"type": "Rien"}]})
    with pytest.raises(ed.ErreurEdition, match="sorte inconnue"):
        e.regler_liens("Lieu", {}, {"Géographie:Élément parent": [{"type": "Lieu", "sorte": "Rien"}]})


def test_cibles_gardees_par_les_fichiers(cx, tmp_path):
    ed.Edition(cx, "Kothor").regler_liens("Personnage", {}, {NAISSANCE: [{"type": "Événement", "sorte": "Naissance"}]})
    donnees.ecrire(cx, tmp_path)
    ligne = json.loads((tmp_path / "catalogues" / "vers_lien.jsonl").read_text(encoding="utf-8"))
    assert json.loads(ligne["vers"]) == [{"type": "Événement", "sorte": "Naissance"}]
    relue = donnees.lire(tmp_path, tmp_path / "relue.db")
    assert modeles.vers_propres(relue, modeles._type_id(relue, "Personnage"))[NAISSANCE][0]["sorte"] == "Naissance"


def test_api_et_page_modele(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Personnage/regles", json={"vers": {NAISSANCE: [{"type": "Événement", "sorte": "Naissance"}]}})
    assert r.status_code == 200, r.text
    assert next(x for x in r.json()["liens"] if x["lien"] == NAISSANCE)["vers"][0]["sorte"] == "Naissance"
    perso = client.get("/api/chercher", params={"q": "Talike Panipo"}).json()[0]["id"]
    naissance = client.get("/api/chercher", params={"q": "Naissance de Panipo"}).json()[0]["id"]
    assert client.get(f"/api/objets/{perso}/type-lien", params={"cible": naissance}).json()["relation"] == NAISSANCE
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert ">Vers</th>" in page and "api.reglerModele(type, changements, changementsVers)" in page
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "lienDevine(saisissables, cible, await api.typeLien(id, cible.id))" in fiche
