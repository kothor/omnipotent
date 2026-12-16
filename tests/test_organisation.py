"""Univers et axes tirés de l'arbre des concepts ; naissance, mort… affichées par date et lieu."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import vues
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser

ICI = Path(__file__).parent


def _concepts(cx):
    """Petit arbre de catégories, comme à l'import : Univers > Univers réels > Thanarchy, Champ militaire, Foo."""
    cx.execute("INSERT OR IGNORE INTO axe (id, code, libelle) VALUES ('axe:categories-notion', 'categories-notion', "
               "'Catégories (Notion)')")
    cx.execute("INSERT OR IGNORE INTO type_relation (id, code, libelle) VALUES ('tr:parent', "
               "'Concepts:élément parent', 'élément parent')")
    concept = cx.execute("SELECT objet_id FROM type WHERE code='Concept'").fetchone()[0]
    for nom in ("Univers", "Univers réels", "Thanarchy", "Champ militaire", "Foo", "Sous-foo"):
        o = "c-" + nom
        cx.execute("INSERT INTO objet (id, type_id) VALUES (?,?)", (o, concept))
        cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, nom))
    for enfant, parent in (("Univers réels", "Univers"), ("Thanarchy", "Univers réels"), ("Sous-foo", "Foo")):
        cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id) VALUES ('tr:parent',?,?)",
                   ("c-" + enfant, "c-" + parent))
    # « Univers » n'est pas lui-même une catégorie utilisée : seuls ses descendants le sont
    for nom in ("Univers réels", "Thanarchy", "Champ militaire", "Sous-foo"):
        cx.execute("INSERT INTO terme (id, axe_id, libelle, objet_id) VALUES (?, 'axe:categories-notion', ?, ?)",
                   (f"terme:categories-notion:{nom}", nom, "c-" + nom))


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    _concepts(c)
    return c


def test_categories_rangees_par_axe_de_leur_racine(cx):
    r = organiser(cx, CONFIG)
    assert r["axes"] == {"univers": 2, "champ": 1, "foo": 1}
    axes = {t: a for t, a in cx.execute("SELECT t.libelle, a.code FROM terme t JOIN axe a ON a.id = t.axe_id")}
    assert axes["Thanarchy"] == "univers" and axes["Champ militaire"] == "champ" and axes["Sous-foo"] == "foo"
    parent = cx.execute("SELECT p.libelle FROM terme t JOIN terme p ON p.id = t.parent_id "
                        "WHERE t.libelle='Thanarchy'").fetchone()[0]
    assert parent == "Univers réels"
    assert not cx.execute("SELECT 1 FROM axe WHERE code='categories-notion'").fetchone()
    assert organiser(cx, CONFIG) == {"axes": {}, "roles": 0, "sans_reciproque": 0, "libelles": 0, "calculs": 0, "encarts": 0,
                                   "pastilles": 0}  # déjà rangé : rien ne change


def test_naissance_et_mort_par_date_et_lieu(cx):
    f = ed.fiche(cx, ed.resoudre(cx, "Talike Panipo"))
    naissance, mort = f["relations"]["Naissance"], f["relations"]["Mort"]
    assert naissance["role"] == "debut" and mort["role"] == "fin"
    assert naissance["objets"][0]["date"] == "1888-11-07"
    assert [x["nom"] for x in naissance["objets"][0]["lieux"]] == ["Peroro de l’est"]
    assert [x["nom"] for x in mort["objets"][0]["lieux"]] == ["Peroro de l’gukiv"]
    # le lieu de naissance n'est plus répété à part : il est avec la naissance
    assert "Lieu de naissance" not in f["relations"] and "Lieu de mort" not in f["relations"]
    assert f["periode"] == {"debut": "1888-11-07", "fin": "1934", "propre": False}


def test_dates_d_un_evenement_en_tete(cx):
    f = ed.fiche(cx, ed.resoudre(cx, "Mort de Talike Panipo"))
    assert f["periode"] == {"debut": "1934", "fin": None, "propre": True}


def test_filtre_par_univers(cx):
    organiser(cx, CONFIG)
    perso, faction = ed.resoudre(cx, "Talike Panipo"), ed.resoudre(cx, "Lidipage")
    cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?, 'terme:categories-notion:Thanarchy')", (perso,))
    cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?, 'terme:categories-notion:Univers réels')",
               (perso,))
    cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?, 'terme:categories-notion:Univers réels')",
               (faction,))
    # la fiche montre l'univers le plus précis
    assert ed.fiche(cx, perso)["univers"] == ["Thanarchy"]
    # « Univers réels » comprend ses sous-univers ; « Thanarchy » seulement les siennes
    comptes = {t["code"]: t["objets"] for t in ed.lister_types(cx, "Univers réels")}
    assert comptes["Personnage"] == 1 and comptes["Faction"] == 1
    assert {t["code"]: t["objets"] for t in ed.lister_types(cx, "Thanarchy")}.get("Faction", 0) == 0
    assert [x["nom"] for x in vues.tableau(cx, "Personnage", univers="Thanarchy")["lignes"]] == ["Talike Panipo"]
    assert ed.chercher(cx, "Panipo", univers="Thanarchy")[0]["nom"] == "Talike Panipo"
    assert not [r for r in ed.chercher(cx, "Lidipage", univers="Thanarchy")]
    assert vues.tableau(cx, "Personnage", univers=ed.SANS_UNIVERS)["total"] == 0
    assert vues.tableau(cx, "Événement", univers=ed.SANS_UNIVERS)["total"] == vues.tableau(cx, "Événement")["total"]
    # filtre de vue « a le terme » : sous-termes compris
    filtre = [{"sorte": "axe", "code": "univers", "op": "a", "valeur": "Univers réels"}]
    assert vues.tableau(cx, "Personnage", filtres=filtre)["total"] == 1
    with pytest.raises(ed.ErreurEdition):
        ed.lister_types(cx, "Univers inexistant")


def test_api_univers(tmp_path):
    base = tmp_path / "test.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    _concepts(c)
    organiser(c, CONFIG)
    client = TestClient(creer_app(base, auteur="Kothor"))
    arbre = client.get("/api/univers").json()
    assert [(u["libelle"], u["profondeur"]) for u in arbre] == [("Univers réels", 0), ("Thanarchy", 1)]
    assert client.get("/api/types", params={"univers": "Thanarchy"}).status_code == 200
    r = client.post("/api/tableau", json={"type": "Personnage", "univers": "Thanarchy"})
    assert r.status_code == 200 and r.json()["total"] == 0
    assert client.get("/api/types", params={"univers": "Inconnu"}).status_code == 400


def test_fiches_liees_en_chronologie(cx):
    """Les fiches liées datées viennent dans l'ordre chronologique, avec leur date."""
    f = ed.fiche(cx, ed.resoudre(cx, "Territoire rosum perafuca"))
    g = f["relations_entrantes"]["Événements"]
    dates = [x.get("date") for x in g["objets"]]
    assert dates[:4] == ["1917-11-07", "1918-01-09", "1918-05-14", "1918-06-08"]
    assert g["objets"][0]["nom"] == "Guerre dozoni rosum"


def test_lien_deja_affiche_pas_repete_en_entrant(cx):
    """Panipo → Mort → « Mort de Talike Panipo », qui le lie en retour (Personnages) : affiché une seule fois."""
    f = ed.fiche(cx, ed.resoudre(cx, "Talike Panipo"))
    sortants = {x["id"] for g in f["relations"].values() for x in g["objets"]}
    entrants = {x["id"] for g in f["relations_entrantes"].values() for x in g["objets"]}
    assert not sortants & entrants
    assert "Événements" not in f["relations_entrantes"]  # plus rien d'autre dedans
    assert all(g["total"] == len(g["objets"]) for g in f["relations_entrantes"].values())


def test_evenement_date_ne_prend_pas_la_date_d_une_periode_liee(cx):
    """Un événement qui a sa propre date et qui clôt une période (lien de rôle « fin ») : la date de la
    période ne s'ajoute pas comme sa date de fin (Révolution bolchevique · 1867)."""
    e = ed.Edition(cx, "Test")
    e.deplacer_modele("Période", None, famille="Entité")  # une période est datée par ses événements
    periode = e.creer("Période", "Domination coloniale")
    revolution = e.creer("Événement", "Révolution", champs={"début": "1917-11-07"})
    tr = cx.execute("SELECT code FROM type_relation WHERE role_temps = 'fin' ORDER BY code").fetchone()[0]
    e.lier(periode, tr, revolution)
    assert ed.fiche(cx, revolution)["periode"] == {"debut": "1917-11-07", "fin": None, "propre": True}
