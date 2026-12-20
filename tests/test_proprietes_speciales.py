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
        "Interlude", "Période"]
    # plusieurs « Précédent » sur un modèle (Hérite de, Scission de) ; Interlude et Période aussi (Kothor, 20/12)
    assert {s["code"] for s in speciales.SPECIALES if s.get("plusieurs")} == {"precedent", "interlude", "periode"}
    assert "parent" in ed.ROLES_TEMPS


def test_une_ligne_est_reconnue_speciale(cx):
    m = modeles.modele(cx, "Personnage")
    mort = next(x for x in m["liens"] if x["libelle"] == "Mort" and x["sens"] == "sortant")
    assert mort["speciale"]["code"] == "fin"
    assert _ligne(cx, "Personnage", "Lieu de naissance")["speciale"]["calculee"] is True
    assert _ligne(cx, "Événement", "début")["speciale"]["code"] == "date"
    assert not [x for x in m["liens"] if x["speciale"] and x["sens"] == "entrant"]  # « Mort de » : pas spéciale


def test_ajouter_une_speciale(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Siège", "speciale": "lieu"}])
    siege = _ligne(cx, "Faction", "Siège")
    assert siege["speciale"]["code"] == "lieu" and siege["maximum"] == 1
    assert _visees(cx, "Faction", "Siège") == ["Lieu"]  # le filtre vient de la liste
    with pytest.raises(ed.ErreurEdition, match="déjà la propriété spéciale « Lieu »"):
        e.enregistrer_modele("Faction", proprietes=[{"nom": "Lieu", "speciale": "lieu"}])
    with pytest.raises(ed.ErreurEdition, match="déjà la propriété spéciale « Début »"):  # Apparition, des fiches l'ont
        e.enregistrer_modele("Faction", proprietes=[{"speciale": "debut"}])
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Succède à", "speciale": "precedent"}])
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Issue de", "speciale": "precedent"}])  # plusieurs
    assert _ligne(cx, "Faction", "Issue de")["speciale"]["code"] == "precedent"
    with pytest.raises(ed.ErreurEdition, match="se calcule"):
        e.enregistrer_modele("Faction", proprietes=[{"speciale": "lieu-debut"}])
    with pytest.raises(ed.ErreurEdition, match="inconnue"):
        e.enregistrer_modele("Faction", proprietes=[{"speciale": "planète"}])
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Organisation mère", "speciale": "parent"}])
    assert _visees(cx, "Faction", "Organisation mère") == ["Faction"]


def test_type_et_filtre_verrouilles(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Siège", "speciale": "lieu"}])
    cle = _ligne(cx, "Faction", "Siège")["lien"]
    with pytest.raises(ed.ErreurEdition, match="propriété spéciale « Lieu » : son type"):
        e.enregistrer_modele("Faction", cibles={cle: ["modele:Faction"]})
    with pytest.raises(ed.ErreurEdition, match="propriété spéciale « Lieu » : son type"):
        e.enregistrer_modele("Faction", valeurs={cle: "date"})
    e.enregistrer_modele("Faction", noms={cle: "Siège social"}, limites={cle: None})  # nom et nombre : libres
    assert _ligne(cx, "Faction", "Siège social")["speciale"]["code"] == "lieu"


def test_mode_de_consultation_et_cadenas(cx):
    assert speciales.imposees(cx) == {"Événement": ["Date"]}  # seulement la racine qui l'impose
    liste = {s["code"]: s for s in speciales.liste(cx)}
    assert liste["date"]["imposee_par"] == ["Événement"] and liste["debut"]["imposee_par"] == []
    assert {"modele": "Personnage", "nom": "Lieu de naissance", "fiches": 1} in liste["lieu-debut"]["modeles"]


def test_ecrans():
    choix = (SRC / "ChoixObjet.svelte").read_text(encoding="utf-8")
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert '["speciales", "Propriétés spéciales"]' in choix
    assert "<Speciales " in app and "speciales.imposent[t.code]" in app and 'class="cadenas-modele"' in app
    assert '<optgroup label="Propriétés spéciales' in modele and "specialeImpossible(sp, vue?.liens, m.famille)" in modele
    assert "{#if p.speciale && p.nature === \"lien\" && !p.nouvelle}" in modele
