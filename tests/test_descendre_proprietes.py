"""``modele TYPE --descendre PROPRIETE --vers SOUS-MODELE`` : une propriété déclarée trop haut n'est plus déclarée que
sur le sous-modèle qui s'en sert (Kothor, 28/12 : Mana et Rareté sur tous les tickets)."""

import json
import subprocess
import sys

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer


@pytest.fixture
def cx():
    c = _preparer(ouvrir(":memory:"))
    e = ed.Edition(c, "Kothor")
    e.creer_modele("Billet", famille="Article")
    for m in ("Carte", "Mémo"):
        e.creer_modele(m, "Billet")
    e.creer_modele("Carte rare", "Carte")
    e.creer_champ("Billet", "mana", "nombre")
    e.creer_champ("Billet", "rareté", "texte")
    return c


def _tid(cx, code):
    return modeles._type_id(cx, code)


def _declarent(cx, champ):
    return [c for (c,) in cx.execute("SELECT t.code FROM champ ch JOIN type t ON t.objet_id = ch.type_id "
                                     "WHERE ch.code = ? AND ch.objet_id IS NULL", (champ,))]


def _defauts(cx, fiche):
    return str(modeles.defauts_fiche(cx, fiche))


def test_descend_avec_les_valeurs_et_libere_les_autres(cx):
    e = ed.Edition(cx, "Kothor")
    carte, rare, memo = e.creer("Carte", "Empus"), e.creer("Carte rare", "Roi"), e.creer("Mémo", "Gauchers")
    e.modifier(carte, champs={"mana": "8"})
    e.modifier(rare, champs={"mana": "3"})
    assert "mana" in _defauts(cx, memo)
    b = e.descendre_proprietes("Billet", ["mana", "rareté"], "Carte", appliquer=True)
    assert b["champs"] == ["mana", "rareté"] and b["fiches"] == 2
    assert _declarent(cx, "mana") == ["Carte"] and _declarent(cx, "rareté") == ["Carte"]
    assert "mana" not in _defauts(cx, memo) and "rareté" not in _defauts(cx, memo)
    assert "mana" not in _defauts(cx, carte) and "rareté" in _defauts(cx, carte)
    for fiche, n in ((carte, 8), (rare, 3)):  # le sous-modèle du sous-modèle en hérite encore
        lignes = cx.execute("SELECT v.nombre, c.type_id FROM valeur v JOIN champ c ON c.id = v.champ_id "
                            "WHERE v.objet_id = ?", (fiche,))
        assert [tuple(x) for x in lignes] == [(n, _tid(cx, "Carte"))]
    e.modifier(rare, champs={"mana": "4"})
    with pytest.raises(ed.ErreurEdition):
        e.modifier(memo, champs={"mana": "1"})


def test_apercu_n_ecrit_rien(cx):
    b = ed.Edition(cx, "Kothor").descendre_proprietes("Billet", ["mana"], "Carte")
    assert b["champs"] == ["mana"] and _declarent(cx, "mana") == ["Billet"]


def test_regle_facultative_suit(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_lien("Billet", "champ:mana", "facultatif")
    e.descendre_proprietes("Billet", ["mana"], "Carte", appliquer=True)
    assert "mana" not in _defauts(cx, e.creer("Carte", "Vide"))
    assert [t for (t,) in cx.execute("SELECT type_id FROM regle_propriete WHERE code = 'mana'")] == [_tid(cx, "Carte")]


@pytest.mark.parametrize("corbeille", [False, True])
def test_refuse_si_une_autre_fiche_a_une_valeur(cx, corbeille):
    e = ed.Edition(cx, "Kothor")
    memo = e.creer("Mémo", "Gauchers")
    e.modifier(memo, champs={"rareté": "Rare"})
    if corbeille:
        e.supprimer(memo)
    with pytest.raises(ed.ErreurEdition, match="hors de « Carte »"):
        e.descendre_proprietes("Billet", ["mana", "rareté"], "Carte", appliquer=True)
    assert _declarent(cx, "mana") == ["Billet"] and _declarent(cx, "rareté") == ["Billet"]  # tout ou rien


def test_refuse_vers_un_autre_modele_ou_une_propriete_inconnue(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="pas un sous-modèle"):
        e.descendre_proprietes("Carte", ["mana"], "Mémo")
    with pytest.raises(ed.ErreurEdition, match="ne déclare pas"):
        e.descendre_proprietes("Billet", ["inconnue"], "Carte")


def test_ligne_de_commande(tmp_path):
    base = tmp_path / "o.db"
    c = _preparer(ouvrir(base))
    e = ed.Edition(c, "Kothor")
    e.creer_modele("Billet", famille="Article")
    e.creer_modele("Carte", "Billet")
    e.creer_champ("Billet", "mana", "nombre")
    c.close()
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), *x],
                                       capture_output=True, text=True, check=False)
    r = lancer("modele", "Billet", "--descendre", "mana", "--vers", "Carte")
    assert r.returncode == 0 and "1 propriétés passent de Billet à Carte : mana" in r.stdout
    assert "Rien n'est écrit" in r.stdout
    r = lancer("modele", "Billet", "--descendre", "mana")
    assert r.returncode != 0 and "vont ensemble" in r.stdout + r.stderr
    r = lancer("modele", "Billet", "--descendre", "mana", "--vers", "Carte", "--appliquer", "--json")
    assert r.returncode == 0 and json.loads(r.stdout)["champs"] == ["mana"]
