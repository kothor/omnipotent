"""Une racine qui ne fait que regrouper (« Entité », au-dessus de Faction, Personnage…) : elle porte la famille
mais ne dit pas ce qu'est une fiche. Le nom affiché, la recherche, les liens proposés et les champs créés à la
volée suivent la branche (Faction, Personnage), comme avant le rangement sous Entité."""

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.edition import chercher, libelle_famille
from omnipotent.edition.catalogue import lister_types_relation
from tests.test_divergence import _preparer


@pytest.fixture
def cx():
    c = _preparer(ouvrir(":memory:"))
    e = ed.Edition(c, "Kothor")
    e.creer_modele("Entité", famille="Entité")
    e.regler_regroupe("Entité", True)
    for m in ("Faction", "Personnage", "Période"):
        e.deplacer_modele(m, "Entité", famille="Entité")
    return c


def test_branche_sous_une_racine_qui_regroupe(cx):
    from omnipotent.edition.commun import branche, regroupe
    assert regroupe(cx, "type:Entité") and not regroupe(cx, "type:Événement") and not regroupe(cx, "type:Lieu")
    assert branche(cx, "type:Faction") == "type:Faction"
    assert branche(cx, "type:Événement ponctuel") == "type:Événement"
    assert libelle_famille(cx, "type:Faction") == "Faction"
    assert libelle_famille(cx, "type:Personnage") == "Personnage"


def test_recherche_et_liens_proposes_par_branche(cx):
    talike = next(r for r in chercher(cx, "Talike Panipo") if r["nom"] == "Talike Panipo")
    assert talike["racine"] == "Personnage"
    cibles = {c["type"] for t in lister_types_relation(cx, pour="Talike Panipo") for c in t["cibles"]}
    assert cibles and "Entité" not in cibles


def test_champ_cree_a_la_volee_sur_la_branche(cx):
    e = ed.Edition(cx, "Kothor")
    e.modifier("Faction sans date", champs={"devise": "Ni dieu ni maître"}, creer_champ=True)
    assert cx.execute("SELECT type_id FROM champ WHERE code = 'devise'").fetchone()[0] == "type:Faction"


def test_regroupe_seulement_une_racine_sans_fiche(cx, tmp_path):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="sous-modèle"):
        e.regler_regroupe("Faction", True)
    with pytest.raises(ed.ErreurEdition, match="fiche"):
        e.regler_regroupe("Événement", True)
    from omnipotent.edition.changements import historique
    assert "regrouper" in historique(cx, "type:Entité")[0]["resume"]


def test_commande_regroupe(tmp_path):
    from omnipotent.__main__ import main
    base = str(tmp_path / "o.db")
    _preparer(ouvrir(base)).close()
    assert main(["--base", base, "modele", "--nouveau", "Entité", "--famille", "Entité", "--regroupe", "oui"]) == 0
    assert main(["--base", base, "modele", "Faction", "--deplacer", "Entité"]) == 0
    cx = ouvrir(base)
    assert cx.execute("SELECT regroupe FROM type WHERE code = 'Entité'").fetchone()[0] == 1
    assert libelle_famille(cx, "type:Faction") == "Faction"
