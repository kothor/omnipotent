"""Propriétés spéciales (Kothor, 18-20/12) : liste fixée par l'appli (frise, carte, lignées), reconnues sur l'écran
d'un modèle, type et filtre verrouillés, ajoutées depuis « + Ajouter une propriété », mode de consultation."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles, speciales
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Claude").creer_tags_de_modeles()
    return c


def _visees(cx, modele, libelle):
    from omnipotent import cibles
    cle = _ligne(cx, modele, libelle)["lien"]
    return [t["modele"] for t in cibles.lignes(cx, modeles._type_id(cx, modele))[cle]["tags"]]


def _ligne(cx, modele, libelle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["libelle"] == libelle)


def test_la_liste_est_fixe():
    assert [s["libelle"] for s in speciales.SPECIALES] == [
        "Date", "Début", "Fin", "En cours", "Lieu", "Lieu du début", "Lieu de la fin", "Élément parent", "Précédent",
        "Interlude", "Période", "Étape", "Statut de"]
    # plusieurs « Précédent » sur un modèle (Hérite de, Scission de) ; Interlude et Période aussi (Kothor, 20/12)
    assert {s["code"] for s in speciales.SPECIALES if s.get("plusieurs")} == {
        "precedent", "interlude", "periode", "etape", "statut"}
    assert "parent" in ed.ROLES_TEMPS


def test_une_ligne_est_reconnue_speciale(cx):
    m = modeles.modele(cx, "Personnage")
    mort = next(x for x in m["liens"] if x["libelle"] == "Mort" and x["sens"] == "sortant")
    assert mort["speciale"]["code"] == "fin"
    assert _ligne(cx, "Personnage", "Lieu de naissance")["speciale"]["calculee"] is True
    assert _ligne(cx, "Événement", "début")["speciale"]["code"] == "date"
    assert not [x for x in m["liens"] if x["speciale"] and x["sens"] == "entrant"]  # « Mort de » : pas spéciale


def test_pas_d_ajout_a_la_main(cx):
    """Kothor, 20/12 : pas utile pour l'instant de donner une spéciale à un modèle à la main ; elles viennent des
    familles (modèles verrouillés). Le choix du type d'une nouvelle propriété ne les propose pas."""
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "optgroup" not in modele and "speciale:" not in (SRC / "modeles.js").read_text(encoding="utf-8")
    assert not hasattr(ed.Edition, "_declarer_speciale")


def test_mode_de_consultation_et_cadenas(cx):
    # seulement les racines qui l'imposent ; Début et Fin imposés par la famille Entité (Kothor, 20/12)
    assert speciales.imposees(cx) == {"Événement": ["Date"], "Faction": ["Début", "Fin"], "Lieu": ["Début", "Fin"],
                                      "Personnage": ["Début", "Fin"], "Espèce": ["Début", "Fin"]}
    liste = {s["code"]: s for s in speciales.liste(cx)}
    assert liste["date"]["imposee_par"] == ["Événement"] and "Personnage" in liste["debut"]["imposee_par"]
    assert {"modele": "Personnage", "nom": "Lieu de naissance", "fiches": 1} in liste["lieu-debut"]["modeles"]


def test_ecrans():
    choix = (SRC / "ChoixObjet.svelte").read_text(encoding="utf-8")
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert '["speciales", "Propriétés spéciales"]' in choix
    assert "<Speciales " in app and "speciales.imposent[t.code]" in app and 'class="cadenas-modele"' in app
    assert "p.speciale && (p.verrouillee || p.speciale_imposee) && p.nature !== \"speciale\" ? `spéciale « ${p.speciale.libelle} » · `" in modele  # seulement verrouillée
