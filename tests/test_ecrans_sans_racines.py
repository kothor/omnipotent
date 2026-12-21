"""Écrans sans racines (Kothor, 21/12) : la liste a une colonne « Tags » et un filtre « Tag » (entraînements et
modèle compris) au lieu d'une colonne et d'un filtre par racine ; sur la fiche, la recherche propose tous les tags
(sans univers ni tags de modèle) et un nom inconnu crée le tag ; « + Nouveau tag » crée un tag à plat."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import vues
from omnipotent.base import ouvrir
from omnipotent.edition import recherche
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).resolve().parents[1] / "interface" / "src"
GUERRE = "cb1431a6-2462-50f7-b58b-b46e9651aec4"  # « Guerre dozoni rosum », Sorte : Guerre
PANIPO = "9615309b-bd73-5e21-ba81-f7e88e2d148d"  # « Talike Panipo », Cadre : Récit


@pytest.fixture
def e(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return ed.Edition(ouvrir(b), "Kothor")


def _ids(e, type_code, filtres):
    return {r["id"] for r in vues.tableau(e.cx, type_code, colonnes=[], filtres=filtres, limite=1000)["lignes"]}


def test_une_seule_colonne_tags(e):
    dispo = vues.colonnes_disponibles(e.cx, "Événement")
    assert {"sorte": "tags", "libelle": "Tags"} in dispo
    assert not [c for c in dispo if c["sorte"] == "axe"]
    t = vues.tableau(e.cx, "Événement", colonnes=[{"sorte": "tags"}], limite=1000)
    valeurs = {r["id"]: r["valeurs"][0] for r in t["lignes"]}
    assert valeurs[GUERRE] == ["Guerre"]


def test_filtre_tag_compte_les_entrainements(e):
    e.racines_en_tags(appliquer=True)  # « Guerre » entraîne désormais « Sorte »
    a = _ids(e, "Événement", [{"sorte": "tags", "op": "a", "valeur": "sorte"}])
    assert GUERRE in a
    sans = _ids(e, "Événement", [{"sorte": "tags", "op": "na_pas", "valeur": "Sorte"}])
    assert GUERRE not in sans and not (a & sans)
    with pytest.raises(ed.ErreurEdition, match="tag inconnu"):
        _ids(e, "Événement", [{"sorte": "tags", "op": "a", "valeur": "Rien du tout"}])


def test_la_recherche_de_la_fiche_propose_les_tags_sans_univers_ni_modele(e):
    chercher_termes, TOUS_LES_TAGS = recherche.chercher_termes, recherche.TOUS_LES_TAGS
    e.creer_tags_de_modeles()  # tag « Faction » (modèle) : jamais posé à la main
    assert "Faction" not in [t["terme"] for t in chercher_termes(e.cx, "Faction")]  # pas de tag de modèle
    assert "Faction" not in [t["terme"] for t in chercher_termes(e.cx, "Faction", TOUS_LES_TAGS)]
    assert not chercher_termes(e.cx, "Thanarchy", TOUS_LES_TAGS)  # pas d'univers
    assert [t["terme"] for t in chercher_termes(e.cx, "guerre", TOUS_LES_TAGS)] == ["Guerre"]


def test_un_nom_tape_sur_la_fiche_cree_le_tag_ou_reprend_le_tag_existant(e):
    e.modifier(PANIPO, classer=["nouveau:Héros tragique", "nouveau:guerre"])
    tags_ = {r[0] for r in e.cx.execute("SELECT t.id FROM classement c JOIN terme t ON t.id = c.terme_id "
                                        "WHERE c.objet_id = ?", (PANIPO,))}
    assert "terme:tags:Héros tragique" in tags_  # créé à plat
    assert any(t.endswith(":Guerre") and not t.startswith("terme:tags:") for t in tags_)  # le tag existant


def test_ecrans():
    liste = (SRC / "Liste.svelte").read_text(encoding="utf-8")
    assert 'tags: [["a", "a le tag"], ["na_pas", "n\'a pas le tag"]]' in liste
    assert '["tags", "Tags"]' in liste and '["axe", "Classements"]' not in liste
    nouvel = (SRC / "NouvelObjet.svelte").read_text(encoding="utf-8")
    assert "Sous le tag" not in nouvel
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert '<option value="tags">Tags</option>' in fiche and '"nouveau:" + texte' in fiche
    assert '<optgroup label="Classements">' not in fiche
