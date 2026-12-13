"""Le sélecteur d'univers de la barre de gauche est retiré (choix de Kothor, 13/12) : on filtre par les
colonnes. Un ancien choix gardé dans le navigateur est oublié, pour ne pas filtrer sans qu'on le voie."""

from pathlib import Path

SRC = Path(__file__).parent.parent / "interface" / "src"


def test_plus_de_selecteur_d_univers_a_gauche():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "choix-univers" not in app and "Tous les univers" not in app


def test_ancien_choix_d_univers_oublie():
    js = (SRC / "univers.svelte.js").read_text(encoding="utf-8")
    assert 'localStorage.removeItem("omnipotent:univers")' in js
    assert "localStorage.setItem" not in js and "localStorage.getItem" not in js


# -- les univers dans la barre de gauche, comme les types --------------------------------------------------

import pytest

from omnipotent import edition as ed
from omnipotent import vues
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser

ICI = Path(__file__).parent


@pytest.fixture
def cx():
    """Univers réels > Thanarchy ; une faction réelle, un événement et un personnage de Thanarchy."""
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    c.execute("INSERT OR IGNORE INTO axe (id, code, libelle) VALUES ('axe:categories-notion', 'categories-notion', "
              "'Catégories (Notion)')")
    c.execute("INSERT OR IGNORE INTO type_relation (id, code, libelle) VALUES ('tr:parent', "
              "'Concepts:élément parent', 'élément parent')")
    concept = c.execute("SELECT objet_id FROM type WHERE code='Concept'").fetchone()[0]
    for nom in ("Univers", "Univers réels", "Thanarchy"):
        c.execute("INSERT INTO objet (id, type_id) VALUES (?,?)", ("c-" + nom, concept))
        c.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", ("c-" + nom, nom))
    for enfant, parent in (("Univers réels", "Univers"), ("Thanarchy", "Univers réels")):
        c.execute("INSERT INTO relation (type_relation_id, source_id, cible_id) VALUES ('tr:parent',?,?)",
                  ("c-" + enfant, "c-" + parent))
    for nom in ("Univers réels", "Thanarchy"):
        c.execute("INSERT INTO terme (id, axe_id, libelle, objet_id) VALUES (?, 'axe:categories-notion', ?, ?)",
                  (f"terme:categories-notion:{nom}", nom, "c-" + nom))
    organiser(c, CONFIG)
    e = ed.Edition(c, "Test")
    e.creer("Faction", "Faction réelle", classements=["univers:Univers réels"])
    e.creer("Événement", "Mort de Poutou", champs={"début": "2022-04-01"}, classements=["univers:Thanarchy"])
    e.creer("Personnage", "Héros de Thanarchy", classements=["univers:Thanarchy", "univers:Univers réels"])
    return c


def test_univers_dans_la_barre_de_gauche():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "#/univers/" in app and 'route.page === "univers"' in app


def test_nombre_de_fiches_par_univers_sous_univers_compris(cx):
    u = {x["libelle"]: x for x in ed.lister_univers(cx)}
    assert u["Thanarchy"]["total"] == 2
    assert u["Univers réels"]["total"] == 3  # le personnage classé dans les deux ne compte qu'une fois


def test_liste_d_un_univers_tous_types(cx):
    page = vues.tableau(cx, vues.TOUS, None, None, [], None, 0, 100, "Thanarchy")
    assert page["libelle"] == "Thanarchy"
    assert sorted(ligne["nom"] for ligne in page["lignes"]) == ["Héros de Thanarchy", "Mort de Poutou"]
    assert {"sorte": "type", "libelle": "Type"} in vues.colonnes_disponibles(cx, vues.TOUS)
    reel = vues.tableau(cx, vues.TOUS, None, None, [], None, 0, 100, "Univers réels")
    assert reel["total"] == 3  # sous-univers compris
