"""Mode Modifier : les types de lien proposés suivent le modèle du type de la fiche (voir omnipotent/modeles.py).

- un lien interdit par le modèle n'est plus proposé (plus d'« Apparition » sur une culture) ;
- un lien que le modèle autorise expressément est proposé même si aucune fiche du type ne l'a encore ;
- l'édition refuse un lien interdit, d'un côté comme de l'autre ;
- un type sans modèle garde l'ancien comportement."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "test.db"
    importer(ouvrir(b), Export(ICI / "echantillon"))
    return b


def _id(client, q):
    return client.get("/api/chercher", params={"q": q}).json()[0]["id"]


def _codes(client, fiche):
    return {t["code"] for t in client.get(f"/api/objets/{fiche}/types-relation").json()}


def test_lien_interdit_plus_propose(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    perso = _id(client, "Talike Panipo")
    assert "Personnages:Culture" in _codes(client, perso)
    client.post("/api/modeles/Personnage/regles", json={"regles": {"Personnages:Culture": "interdit"}})
    codes = _codes(client, perso)
    assert "Personnages:Culture" not in codes and "Personnages:Naissance" in codes


def test_lien_entrant_interdit_plus_propose(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    perso = _id(client, "Talike Panipo")
    entrants = {c for c in _codes(client, perso) if c.startswith("~")}
    assert entrants
    interdit = sorted(entrants)[0]
    client.post("/api/modeles/Personnage/regles", json={"regles": {interdit: "interdit"}})
    assert interdit not in _codes(client, perso)


def test_lien_permis_par_le_modele_propose_meme_jamais_utilise(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    perso = _id(client, "Talike Panipo")
    assert "~Factions:Membres" not in _codes(client, perso)
    client.post("/api/modeles/Personnage/regles", json={"regles": {"~Factions:Membres": "obligatoire"}})
    t = {x["code"]: x for x in client.get(f"/api/objets/{perso}/types-relation").json()}
    assert t["~Factions:Membres"]["usages"] == 0 and t["~Factions:Membres"]["obligatoire"]
    assert t["~Factions:Membres"]["libelle"] == "Membre de"  # libellé inverse : vu depuis le personnage


def test_sous_type_herite_du_filtre(base):
    cx = ouvrir(base)
    region = ed.chercher(cx, "Territoire mevafek")[0]["id"]
    codes = {t["code"] for t in ed.types_relation_proposes(cx, region)}
    assert "Géographie:Élément parent" in codes
    ed.Edition(cx, "Kothor").regler_lien("Lieu", "Géographie:Élément parent", "interdit")
    assert "Géographie:Élément parent" not in {t["code"] for t in ed.types_relation_proposes(cx, region)}


def test_edition_refuse_un_lien_interdit_des_deux_cotes(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    perso = ed.chercher(cx, "Talike Panipo")[0]["id"]
    culture = ed.chercher(cx, "Zotim")[0]["id"]
    region = ed.chercher(cx, "Territoire mevafek")[0]["id"]
    faction = ed.chercher(cx, "Zubene")[0]["id"]
    e.regler_lien("Personnage", "Personnages:Culture", "interdit")
    with pytest.raises(ed.ErreurEdition, match="interdit pour les fiches de type Personnage"):
        e.lier(perso, "Personnages:Culture", culture)
    # côté cible : une région n'accepte plus de factions (lien posé par la faction)
    e.regler_lien("Lieu", "~Factions:Géographie", "interdit")
    with pytest.raises(ed.ErreurEdition, match="interdit pour les fiches de type Région"):
        e.lier(faction, "Factions:Géographie", region)
    with pytest.raises(ed.ErreurEdition, match="interdit"):  # même chose saisi depuis la région
        e.lier(region, "~Factions:Géographie", faction)
    e.regler_lien("Lieu", "~Factions:Géographie", "facultatif")
    e.lier(faction, "Factions:Géographie", region)  # de nouveau permis


def test_sans_modele_rien_ne_change(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    perso = _id(client, "Talike Panipo")
    liste = client.get(f"/api/objets/{perso}/types-relation").json()
    assert liste and all(t["usages"] for t in liste)
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.lier(perso, "Personnages:Culture", ed.chercher(cx, "Zotim")[0]["id"])


def test_interface_ne_propose_plus_tous_les_types_quand_la_liste_est_vide():
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "tousTypesRelation()" not in fiche
