"""Plus de racines (Kothor, 18/12, solution A) : chaque racine devient un tag ordinaire du même nom, entraîné par ses
tags (arbre mis à plat) ; « Champ » (``sans_tag``) ne devient pas un tag ; une racine vide disparaît ; un tag qui
ne classe plus que des fiches de la corbeille disparaît ; aperçu par défaut."""

import pytest

from omnipotent import edition as ed
from omnipotent import tags, vues
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

GUERRE = "cb1431a6-2462-50f7-b58b-b46e9651aec4"  # « Guerre dozoni rosum », classée Sorte : Guerre
PANIPO = "9615309b-bd73-5e21-ba81-f7e88e2d148d"  # « Talike Panipo », classé Cadre : Récit


@pytest.fixture
def e(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return ed.Edition(ouvrir(b), "Kothor")


def _id(e, axe, libelle):
    return e.cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code=? AND t.libelle=?",
                        (axe, libelle)).fetchone()[0]


def _regle(e, de, vers):
    r = e.cx.execute("SELECT regle FROM tag_regle WHERE terme_id=? AND autre_id=?", (de, vers)).fetchone()
    return r and r[0]


def test_une_racine_devient_un_tag_entraine_par_ses_tags(e):
    b = e.racines_en_tags(["Champ"], appliquer=True)
    assert {"Sorte", "Cadre", "Foo"} <= set(b["tags_crees"])
    sorte = "terme:tags:Sorte"
    assert e.cx.execute("SELECT libelle FROM terme WHERE id=?", (sorte,)).fetchone()[0] == "Sorte"
    assert _regle(e, _id(e, "sorte", "Guerre"), sorte) == "obligatoire"
    # la fiche classée Guerre a désormais aussi le tag Sorte
    sql, p = tags.sql_a_le_tag(e.cx, "o", sorte)
    assert e.cx.execute(f"SELECT 1 FROM objet o WHERE o.id=? AND {sql}", (GUERRE, *p)).fetchone()
    # un modèle qui a Histoire obligatoire a aussi Cadre (Événement)
    ev = e.cx.execute("SELECT objet_id FROM type WHERE code='Événement'").fetchone()[0]
    assert "terme:tags:Cadre" in tags.obligatoires(e.cx, ev)
    # les fiches gardent leurs classements, les lignes d'encart « Sorte » lisent toujours l'axe
    assert e.cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id=?",
                        (GUERRE, _id(e, "sorte", "Guerre"))).fetchone()
    assert e.cx.execute("SELECT libelle FROM axe WHERE code='sorte'").fetchone()[0] == "Sorte"


def test_un_sous_tag_entraine_son_parent_et_l_arbre_est_a_plat(e):
    e.creer_terme("foo", "Sous-sous", "Sous-foo")
    e.modifier(PANIPO, classer=["foo:Sous-sous"])
    e.racines_en_tags(appliquer=True)
    assert _regle(e, _id(e, "foo", "Sous-sous"), _id(e, "foo", "Sous-foo")) == "obligatoire"
    assert _regle(e, _id(e, "foo", "Sous-foo"), "terme:tags:Foo") == "obligatoire"
    assert not e.cx.execute("SELECT 1 FROM terme WHERE parent_id IS NOT NULL AND axe_id='axe:foo'").fetchone()
    # la liste filtrée sur Sous-foo garde la fiche classée Sous-sous (par entraînement)
    cond, p = vues._condition(e.cx, [], {"sorte": "axe", "code": "foo", "op": "a", "valeur": "Sous-foo"})
    assert e.cx.execute(f"SELECT 1 FROM objet o WHERE o.id=? AND {cond}", (PANIPO, *p)).fetchone()


def test_sans_tag_la_racine_ne_devient_pas_un_tag(e):
    b = e.racines_en_tags(["Champ"], appliquer=True)
    assert b["a_plat"] == ["Champ"] and "Champ" not in b["tags_crees"]
    assert not e.cx.execute("SELECT 1 FROM terme WHERE id='terme:tags:Champ'").fetchone()
    assert not e.cx.execute("SELECT 1 FROM tag_regle WHERE terme_id=?",
                               (_id(e, "champ", "Champ militaire"),)).fetchone()


def test_une_racine_vide_disparait(e):
    e.cx.execute("INSERT INTO axe (id, code, libelle) VALUES ('axe:vide', 'vide', 'Racine vide')")
    b = e.racines_en_tags(appliquer=True)
    assert "Racine vide" in b["racines_supprimees"]
    assert not e.cx.execute("SELECT 1 FROM axe WHERE libelle='Racine vide'").fetchone()


def test_un_tag_qui_ne_classe_que_la_corbeille_disparait(e):
    oublie = e.creer_terme("cadre", "Oublié")
    e.modifier(GUERRE, classer=["cadre:Oublié"])
    e.supprimer(GUERRE)
    b = e.racines_en_tags(appliquer=True)
    assert "Oublié" in b["tags_supprimes"]
    assert not e.cx.execute("SELECT 1 FROM terme WHERE id=?", (oublie,)).fetchone()
    assert not e.cx.execute("SELECT 1 FROM classement WHERE terme_id=?", (oublie,)).fetchone()


def test_un_nom_deja_pris_est_saute(e):
    e.creer_terme("sorte", "Cadre", nom_unique=False)
    b = e.racines_en_tags(appliquer=True)
    assert "Cadre" not in b["tags_crees"] and any(s.startswith("Cadre") for s in b["sautees"])


def test_apres_coup_le_nom_de_la_racine_est_celui_du_tag(e):
    e.racines_en_tags(appliquer=True)
    with pytest.raises(ed.ErreurEdition, match="« Sorte » existe déjà"):
        e.creer_terme("cadre", "sorte")
    assert tags.nom_pris(e.cx, "Sorte", sauf="terme:tags:Sorte") is None  # l'axe ne compte plus à part


def test_l_apercu_n_ecrit_rien(e):
    avant = e.cx.execute("SELECT count(*) FROM terme").fetchone()[0], \
        e.cx.execute("SELECT count(*) FROM tag_regle").fetchone()[0]
    b = e.racines_en_tags(["Champ"])
    assert b["tags_crees"] and b["entrainements"]
    assert (e.cx.execute("SELECT count(*) FROM terme").fetchone()[0],
            e.cx.execute("SELECT count(*) FROM tag_regle").fetchone()[0]) == avant
