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
    assert '+ Créer le tag' in fiche and '"nouveau:" + r.nomTag' in fiche
    assert '<optgroup label="Classements">' not in fiche


# --- fiche, retours de Kothor (21/12) : tags en haut avec « + Créer le tag », lien = nom + fiches ---

def _liens_sortants(e, o, libelle):
    return {c for (c,) in e.cx.execute(
        "SELECT r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
        "WHERE r.source_id = ? AND t.libelle = ?", (o, libelle))}


def test_propriete_fiches_de_la_fiche_cree_le_lien(e):
    e.enregistrer(PANIPO, None, lier=[{"relation": "nouveau:Inspirée  par", "cible": GUERRE}])
    assert _liens_sortants(e, PANIPO, "Inspirée par") == {GUERRE}
    # même nom une autre fois : le même type de lien est repris, pas un second
    autre = e.cx.execute("SELECT id FROM objet WHERE id NOT IN (?, ?) AND supprime_le IS NULL LIMIT 1",
                         (PANIPO, GUERRE)).fetchone()[0]
    e.enregistrer(PANIPO, None, lier=[{"relation": "nouveau:inspirée par", "cible": autre}])
    assert _liens_sortants(e, PANIPO, "Inspirée par") == {GUERRE, autre}
    assert e.cx.execute("SELECT count(*) FROM type_relation WHERE libelle = 'Inspirée par' COLLATE NOCASE"
                        ).fetchone()[0] == 1


def test_propriete_fiches_refusee_si_le_modele_l_a(e):
    type_code = e.cx.execute("SELECT t.code FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE o.id = ?",
                             (PANIPO,)).fetchone()[0]
    e.creer_champ(type_code, "Surnom")
    with pytest.raises(ed.ErreurEdition, match="le modèle a déjà la propriété"):
        e.enregistrer(PANIPO, None, lier=[{"relation": "nouveau:surnom", "cible": GUERRE}])


def test_fiche_tags_en_haut_et_type_fiches():
    s = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    forme = s[s.index('<form id="form-edition"'):s.index("</form>")]
    assert forme.index("<legend>Tags</legend>") < forme.index("Propriétés du modèle")
    assert "+ Créer le tag" in s
    assert "nouveau:" in s and 'x.type === "fiches"' in s
    assert '<option value="tags">Tags</option>' not in s


def test_fiche_sans_zone_autres_liens():
    """Kothor (21/12) : plus de zone « Autres liens » ; les liens que le modèle ne déclare pas sont des propriétés
    de la fiche (lecture et modification), l'univers (un ou plusieurs) a son bloc sous les tags."""
    s = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    forme = s[s.index('<form id="form-edition"'):s.index("</form>")]
    assert forme.index("<legend>Tags</legend>") < forme.index("<legend>Univers</legend>") < forme.index(
        "Propriétés du modèle") < forme.index("{@render saisieAutreLien(libelle, g, \"\")}")
    assert "Propriétés de la fiche</h3>" in s and "{#each sortantesPage as [libelle, g]}" in s
    assert "<h2>Autres liens" not in s


def test_valeur_d_une_nouvelle_propriete_se_voit():
    """Kothor (21/12) : la case du milieu (texte, nombre) ne disait pas qu'on y écrit la valeur."""
    s = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert '"Valeur (un nombre)" : "Valeur de la propriété"' in s
