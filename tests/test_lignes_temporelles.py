"""Lignes temporelles : filtre par univers avec l'héritage d'avant la divergence, lignes à part."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees
from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser

ICI = Path(__file__).parent


def _univers(cx):
    """Univers > Univers réels > (Thanarchy, Terres) ; comme les concepts importés de Notion."""
    cx.execute("INSERT OR IGNORE INTO axe (id, code, libelle) VALUES ('axe:categories-notion', 'categories-notion', "
               "'Catégories (Notion)')")
    cx.execute("INSERT OR IGNORE INTO type_relation (id, code, libelle) VALUES ('tr:parent', "
               "'Concepts:élément parent', 'élément parent')")
    concept = cx.execute("SELECT objet_id FROM type WHERE code='Concept'").fetchone()[0]
    for nom in ("Univers", "Univers réels", "Thanarchy", "Terres"):
        cx.execute("INSERT INTO objet (id, type_id) VALUES (?,?)", ("c-" + nom, concept))
        cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", ("c-" + nom, nom))
    for enfant, parent in (("Univers réels", "Univers"), ("Thanarchy", "Univers réels"), ("Terres", "Univers réels")):
        cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id) VALUES ('tr:parent',?,?)",
                   ("c-" + enfant, "c-" + parent))
    for nom in ("Univers réels", "Thanarchy", "Terres"):
        cx.execute("INSERT INTO terme (id, axe_id, libelle, objet_id) VALUES (?, 'axe:categories-notion', ?, ?)",
                   (f"terme:categories-notion:{nom}", nom, "c-" + nom))
    organiser(cx, CONFIG)


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    _univers(c)
    e = ed.Edition(c, "Test")
    # une fiche propre à Thanarchy, un événement réel après la divergence, une fiche des Terres
    e.creer("Événement", "Mort de Poutou", champs={"début": "2022-04-01"}, classements=["univers:Thanarchy"])
    e.creer("Événement", "Séisme de 2023", champs={"début": "2023-02-06"}, classements=["univers:Univers réels"])
    e.creer("Événement", "Séisme de 1990", champs={"début": "1990-07-16"}, classements=["univers:Univers réels"])
    e.creer("Culture", "Culture réelle sans date", classements=["univers:Univers réels"])
    e.creer("Culture", "Culture des Terres", classements=["univers:Terres"])
    for nom in ("Talike Panipo", "Mort de Talike Panipo"):
        e.modifier(nom, classer=["univers:Univers réels"])
    return c


def _noms(cx, univers, type_code="Événement"):
    cond, p = ed.condition_univers(cx, univers)
    types = ed._sous_types(cx, ed.resoudre_type(cx, type_code))
    sql = (f"SELECT o.id FROM objet o WHERE o.supprime_le IS NULL AND o.type_id IN ({','.join('?' * len(types))}) "
           f"AND {cond}")
    return {ed.nom_principal(cx, r[0]) for r in cx.execute(sql, (*types, *p))}


def test_heritage_avant_la_divergence(cx):
    ed.Edition(cx, "Test").declarer_ligne("Thanarchy", "Univers réels", "2015-01-11")
    thanarchy = _noms(cx, "Thanarchy")
    assert "Mort de Poutou" in thanarchy  # ses propres fiches
    assert "Séisme de 1990" in thanarchy  # hérité : réel, avant la divergence
    assert "Séisme de 2023" not in thanarchy  # réel mais après : pas hérité
    assert "Mort de Talike Panipo" in thanarchy  # 1934
    # un personnage hérite par la date de son événement de début (naissance 1888)
    assert "Talike Panipo" in _noms(cx, "Thanarchy", "Personnage")
    # sans date : hérité (un lieu, une culture existent des deux côtés)
    assert "Culture réelle sans date" in _noms(cx, "Thanarchy", "Culture")
    # la ligne ne remonte pas dans sa parente
    reel = _noms(cx, "Univers réels")
    assert "Mort de Poutou" not in reel and "Séisme de 2023" in reel


def test_marque_herite_dans_la_recherche(cx):
    ed.Edition(cx, "Test").declarer_ligne("Thanarchy", "Univers réels", "2015-01-11")
    assert ed.chercher(cx, "Poutou", univers="Thanarchy")[0].get("herite") is None
    assert ed.chercher(cx, "Séisme", univers="Thanarchy")[0]["herite"] == "Univers réels"
    assert not ed.chercher(cx, "Poutou", univers="Univers réels")


def test_sans_ligne_le_filtre_ne_change_pas(cx):
    """Tant qu'aucune ligne n'est déclarée, un univers montre ses fiches et celles de ses sous-univers."""
    assert "Mort de Poutou" in _noms(cx, "Univers réels")
    assert "Séisme de 1990" not in _noms(cx, "Thanarchy")


def test_ligne_a_part(cx):
    e = ed.Edition(cx, "Test")
    e.declarer_ligne("Thanarchy", "Univers réels", "2015-01-11")
    e.declarer_ligne("Terres", None, a_part=True)
    assert _noms(cx, "Terres", "Culture") == {"Culture des Terres"}
    assert "Culture des Terres" not in _noms(cx, "Univers réels", "Culture")  # pas mélangée
    assert "Culture des Terres" not in _noms(cx, "Thanarchy", "Culture")  # pas héritée
    arbre = {u["libelle"]: u for u in ed.lister_univers(cx)}
    assert arbre["Terres"].get("a_part") and not arbre["Univers réels"].get("a_part")
    assert (arbre["Thanarchy"]["parente"], arbre["Thanarchy"]["divergence"]) == ("Univers réels", "2015-01-11")
    # redevenir un simple univers
    e.declarer_ligne("Terres", None)
    assert "Culture des Terres" in _noms(cx, "Univers réels", "Culture")


def test_declaration_historisee_et_verifiee(cx):
    e = ed.Edition(cx, "Kothor")
    o = e.declarer_ligne("Thanarchy", "Univers réels", "2015-01-11")
    f = ed.fiche(cx, o)
    assert f["ligne"]["parente"] == "Univers réels" and f["ligne"]["divergence"] == "2015-01-11"
    assert "part de Univers réels le 2015-01-11" in ed.fiche_en_texte(f)
    assert ed.historique(cx, o, 1)[0]["resume"] == "ligne temporelle : part de Univers réels le 2015-01-11"
    assert ed.lignes_declarees(cx)[0] == {"univers": "Thanarchy", "parente": "Univers réels",
                                           "divergence": "2015-01-11"}
    with pytest.raises(ed.ErreurEdition, match="boucle"):
        e.declarer_ligne("Univers réels", "Thanarchy")
    with pytest.raises(ed.ErreurEdition, match="lui-même"):
        e.declarer_ligne("Thanarchy", "Thanarchy")
    with pytest.raises(ed.ErreurEdition, match="illisible"):
        e.declarer_ligne("Thanarchy", "Univers réels", "le 11 janvier")
    with pytest.raises(ed.ErreurEdition, match="univers inconnu"):
        e.declarer_ligne("Narnia", "Univers réels")


def test_ligne_synchronisee_par_les_fichiers(cx, tmp_path):
    ed.Edition(cx, "Test").declarer_ligne("Thanarchy", "Univers réels", "2015-01-11")
    donnees.ecrire(cx, tmp_path)
    relu = donnees.lire(tmp_path)
    assert ed.lignes_declarees(relu) == ed.lignes_declarees(cx)
    assert "Séisme de 1990" in _noms(relu, "Thanarchy")


def test_filtre_rapide_sur_un_petit_univers(cx):
    """La condition se calcule une fois (sous-requête non corrélée), pas fiche par fiche."""
    cond, _ = ed.condition_univers(cx, "Thanarchy")
    assert "o.id IN (SELECT c.objet_id FROM classement c" in cond


def test_api_et_ligne_de_commande(tmp_path, capsys):
    base = tmp_path / "test.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    _univers(c)
    ed.Edition(c, "Test").creer("Événement", "Séisme de 1990", champs={"début": "1990"},
                                 classements=["univers:Univers réels"])
    c.close()
    assert main(["--base", str(base), "ligne", "Thanarchy", "--parente", "Univers réels",
                 "--divergence", "2015-01-11"]) == 0
    assert main(["--base", str(base), "lignes"]) == 0
    assert "Thanarchy : part de Univers réels le 2015-01-11" in capsys.readouterr().out
    assert main(["--base", str(base), "chercher", "Séisme", "--univers", "Thanarchy"]) == 0
    assert "(hérité de Univers réels)" in capsys.readouterr().out
    client = TestClient(creer_app(base, auteur="Kothor"))
    arbre = {u["libelle"]: u for u in client.get("/api/univers").json()}
    assert arbre["Thanarchy"]["parente"] == "Univers réels"
    r = client.get("/api/chercher", params={"q": "Séisme", "univers": "Thanarchy"}).json()
    assert r[0]["herite"] == "Univers réels"


def test_selecteur_par_ligne_temporelle(cx):
    """Dès qu'une ligne est déclarée, le sélecteur ne propose que les lignes, sous leur ligne parente."""
    avant = [u["libelle"] for u in ed.lister_univers(cx)]
    assert avant == ["Univers réels", "Terres", "Thanarchy"]  # tout l'arbre des univers
    e = ed.Edition(cx, "Test")
    e.declarer_ligne("Thanarchy", "Univers réels", "2015-01-11")
    e.declarer_ligne("Terres", None, a_part=True)
    assert [(u["libelle"], u["profondeur"]) for u in ed.lister_univers(cx)] == [
        ("Terres", 0), ("Univers réels", 0), ("Thanarchy", 1)]


def test_divergence_sans_date(cx):
    """Date de divergence pas encore fixée (Eternal Crisis) : seules les fiches sans date sont héritées."""
    ed.Edition(cx, "Test").declarer_ligne("Thanarchy", "Univers réels")
    assert "Séisme de 1990" not in _noms(cx, "Thanarchy")
    assert "Culture réelle sans date" in _noms(cx, "Thanarchy", "Culture")
    assert "Mort de Poutou" in _noms(cx, "Thanarchy")
    assert {u["libelle"]: u for u in ed.lister_univers(cx)}["Thanarchy"]["divergence"] is None


def test_filtre_de_colonne_univers_avec_heritage(cx):
    """Sans sélecteur à gauche : le filtre de colonne « Univers a : Thanarchy » garde l'héritage."""
    from omnipotent import vues

    ed.Edition(cx, "Test").declarer_ligne("Thanarchy", "Univers réels", "2015-01-11")
    filtre = [{"sorte": "axe", "code": "univers", "op": "a", "valeur": "Thanarchy"}]
    noms = {x["nom"] for x in vues.tableau(cx, "Événement", filtres=filtre)["lignes"]}
    assert {"Mort de Poutou", "Séisme de 1990"} <= noms and "Séisme de 2023" not in noms
    sauf = [{**filtre[0], "op": "na_pas"}]
    noms = {x["nom"] for x in vues.tableau(cx, "Événement", filtres=sauf)["lignes"]}
    assert "Séisme de 2023" in noms and "Séisme de 1990" not in noms
