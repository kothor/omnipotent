"""Colonnes obligatoires dans les listes (demandé par Kothor) : la vue « Toutes » d'un type (Faction, Espèce…)
a une colonne pour chaque propriété obligatoire de son modèle (héritage compris), marquée « obligatoire » ;
une case vide y dit « à remplir »."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles, vues
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def test_sans_regle_colonnes_inchangees(cx):
    assert not any(c.get("obligatoire") for c in vues.colonnes_disponibles(cx, "Personnage"))
    assert all(c["sorte"] != "lien" for c in vues.colonnes_par_defaut(cx, "Personnage"))


def test_une_colonne_par_propriete_obligatoire(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("univers", "Thanarchy", nouvel_axe="Univers")
    e.regler_liens("Personnage", {
        "Personnages:Culture": "obligatoire", "axe:sorte": "obligatoire", "~Histoire:Personnages": "obligatoire",
        "axe:univers": "obligatoire", "Personnages:Espèce": "facultatif"})
    assert modeles.obligatoires_type(cx, ed.resoudre_type(cx, "Personnage")) == [
        "Personnages:Culture", "axe:sorte", "axe:univers", "~Histoire:Personnages"]
    # univers : déjà en pastille au début de chaque ligne, pas de colonne en plus
    assert vues.colonnes_par_defaut(cx, "Personnage") == [
        {"sorte": "lien", "code": "Personnages:Culture", "sens": "sortant"},
        {"sorte": "axe", "code": "sorte"},
        {"sorte": "lien", "code": "Histoire:Personnages", "sens": "entrant"},
    ]
    t = vues.tableau(cx, "Personnage")
    assert [c.get("obligatoire") for c in t["colonnes"]] == [True, True, True]
    # proposées dans « Colonnes » même si aucune fiche ne les a (le classement « Sorte » ici), et marquées
    dispo = {(c["sorte"], c.get("code")): c for c in vues.colonnes_disponibles(cx, "Personnage")}
    assert dispo[("axe", "sorte")]["libelle"] == "Sorte" and dispo[("axe", "sorte")]["obligatoire"]
    assert dispo[("lien", "Personnages:Culture")]["obligatoire"]
    assert not dispo[("lien", "Personnages:Espèce")].get("obligatoire")


def test_regle_heritee_et_champ(cx):
    # une règle posée sur Événement (affiché « Histoire ») vaut pour la liste de ses sous-modèles ; la date
    # (champ « début ») est obligatoire par la famille Événement
    ed.Edition(cx, "Kothor").regler_liens("Événement", {"Histoire:Personnages": "obligatoire"})
    colonnes = vues.colonnes_par_defaut(cx, "Événement")
    assert colonnes.count({"sorte": "champ", "code": "début"}) == 1  # déjà là (date) : pas en double
    sous = next(r[0] for r in cx.execute("SELECT code FROM type WHERE code LIKE 'Événement %'"))
    assert {"sorte": "lien", "code": "Histoire:Personnages", "sens": "sortant"} in vues.colonnes_par_defaut(cx, sous)
    assert [c.get("obligatoire") for c in vues.tableau(cx, sous)["colonnes"] if c["sorte"] == "champ"
            and c["code"] == "début"] == [True]


def test_vue_enregistree_marquee_mais_pas_modifiee(cx):
    ed.Edition(cx, "Kothor").regler_liens("Personnage", {"axe:sorte": "obligatoire"})
    # une vue à soi garde ses colonnes ; un ancien marquage « obligatoire » qui ne vaut plus est retiré
    t = vues.tableau(cx, "Personnage", colonnes=[{"sorte": "etat", "obligatoire": True}, {"sorte": "axe", "code": "sorte"}])
    assert t["colonnes"] == [{"sorte": "etat"}, {"sorte": "axe", "code": "sorte", "obligatoire": True}]


def test_la_liste_montre_les_colonnes_obligatoires():
    page = (SRC / "Liste.svelte").read_text(encoding="utf-8")
    assert "c.obligatoire" in page and "à remplir" in page and "marque-obligatoire" in page
    css = (SRC / "style.css").read_text(encoding="utf-8")
    suite = css.split("table.liste th.obligatoire", 1)[1]
    assert "#fff" not in suite.lower()  # thème sombre/beige : pas de blanc
