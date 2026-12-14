"""Univers et lignes temporelles réglés sans SQL : renommer ou déplacer un terme (« Univers réels » devient
« Ligne principale » sous « Univers réel »), régler la parente et la date de divergence d'une ligne (Eternal
Crisis part en 1750), et faire passer la divergence aux faits géophysiques et aux échéances fixées."""

import json

import pytest

from omnipotent import divergence as dv
from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _fiches(cx, univers):
    cond, p = ed.condition_univers(cx, univers)
    return {r[0] for r in cx.execute(f"SELECT o.id FROM objet o WHERE o.supprime_le IS NULL AND {cond}", p)}


def _terme(cx, libelle):
    return cx.execute("SELECT t.id, p.libelle FROM terme t LEFT JOIN terme p ON p.id = t.parent_id "
                      "JOIN axe a ON a.id = t.axe_id WHERE a.code = 'univers' AND t.libelle = ?", (libelle,)).fetchone()


def test_renommer_un_terme_garde_ses_fiches(cx):
    e = ed.Edition(cx, "Claude")
    avant = _fiches(cx, "Univers réels")
    tid = _terme(cx, "Univers réels")[0]
    assert e.modifier_terme("univers", "Univers réels", nouveau_libelle="Ligne principale") == tid
    assert _terme(cx, "Univers réels") is None
    assert _fiches(cx, "Ligne principale") == avant
    assert ed.resoudre(cx, "Élection de 1981") in _fiches(cx, "Ligne principale")
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.modifier_terme("univers", "Ligne principale", nouveau_libelle="thanarchy")
    with pytest.raises(ed.ErreurEdition, match="terme inconnu"):
        e.modifier_terme("univers", "Univers réels", nouveau_libelle="X")


def test_nouvel_arbre_univers_lignes(cx):
    """Univers réel > Ligne principale, Thanarchy : la ligne principale ne montre plus les fiches propres à
    Thanarchy ; Thanarchy reçoit toujours ce qui existait le 11/01/2015 ; l'univers montre tout."""
    e = ed.Edition(cx, "Claude")
    propre = e.creer("Faction", "Faction propre à Thanarchy", classements=["univers:Thanarchy"])
    assert propre in _fiches(cx, "Univers réels")  # aujourd'hui : le parent montre aussi la fiction de Thanarchy
    e.creer_terme("univers", "Univers réel")
    e.modifier_terme("univers", "Univers réels", nouveau_libelle="Ligne principale", parent="Univers réel")
    e.modifier_terme("univers", "Thanarchy", parent="Univers réel")
    assert _terme(cx, "Thanarchy")[1] == "Univers réel"
    assert _terme(cx, "Ligne principale")[1] == "Univers réel"
    assert propre not in _fiches(cx, "Ligne principale")
    toujours_la = ed.resoudre(cx, "Faction toujours là")
    assert {propre, toujours_la} <= _fiches(cx, "Thanarchy")
    assert ed.resoudre(cx, "Élection de 1981") not in _fiches(cx, "Thanarchy")
    assert {propre, toujours_la} <= _fiches(cx, "Univers réel")
    assert [li["parente"] for li in dv.lignes(cx)] == ["Ligne principale"]


def test_ranger_a_la_racine_et_pas_de_boucle(cx):
    e = ed.Edition(cx, "Claude")
    e.modifier_terme("univers", "Thanarchy", parent="racine")
    assert _terme(cx, "Thanarchy")[1] is None
    e.modifier_terme("univers", "Thanarchy", parent="Univers réels")
    with pytest.raises(ed.ErreurEdition, match="sous lui-même"):
        e.modifier_terme("univers", "Univers réels", parent="Thanarchy")
    e.modifier_terme("univers", "Thanarchy", definition="divergence du XXIe siècle")
    assert cx.execute("SELECT definition FROM terme WHERE libelle='Thanarchy'").fetchone()[0] \
        == "divergence du XXIe siècle"


def test_regler_la_date_de_divergence(cx):
    e = ed.Edition(cx, "Claude")
    assert dv.ligne(cx, "Thanarchy")["date"] == "2015-01-11"
    o = e.regler_ligne("Thanarchy", divergence="1750")
    assert dv.ligne(cx, "Thanarchy")["date"] == "1750"
    # en 1750, aucune fiche de l'échantillon n'existait encore : l'élection de 1981 n'est pas reçue
    assert ed.resoudre(cx, "Faction toujours là") not in _fiches(cx, "Thanarchy")
    h = json.loads(cx.execute("SELECT apres FROM historique WHERE ligne_id=? ORDER BY id DESC", (o,)).fetchone()[0])
    assert h["ligne"] == {"parente": "c-Univers réels", "divergence": "1750"}
    with pytest.raises(ed.ErreurEdition, match="date illisible"):
        e.regler_ligne("Thanarchy", divergence="vers 1750")
    e.regler_ligne("Thanarchy", aucune=True)
    assert [li["libelle"] for li in dv.lignes(cx)] == []
    with pytest.raises(ed.ErreurEdition, match="ligne parente"):
        e.regler_ligne("Thanarchy", divergence="1750")
    e.regler_ligne("Thanarchy", parente="Univers réels", divergence="2015-01-11")
    assert dv.ligne(cx, "Thanarchy")["date"] == "2015-01-11"


def test_ligne_refusee_sans_fiche_ou_en_boucle(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_terme("univers", "Altercracy")  # terme sans fiche
    with pytest.raises(ed.ErreurEdition, match="n'a pas de fiche"):
        e.regler_ligne("Altercracy", parente="Univers réels", divergence="2020")
    with pytest.raises(ed.ErreurEdition, match="boucle"):
        e.regler_ligne("Univers réels", parente="Thanarchy")
    with pytest.raises(ed.ErreurEdition, match="elle-même"):
        e.regler_ligne("Thanarchy", parente="Thanarchy")


def test_faits_geophysiques_et_echeances_passent_la_divergence(cx):
    e = ed.Edition(cx, "Claude")
    reel = ["univers:Univers réels"]
    seisme = e.creer("Événement ponctuel", "Séisme test de 2023", champs={"début": "2023-02-06"}, classements=reel)
    jo = e.creer("Événement ponctuel", "Jeux test de 2016", champs={"début": "2016-08-05"}, classements=reel)
    mort = e.creer("Événement ponctuel", "Mort naturelle test 2016", champs={"début": "2016-11-25"},
                   classements=reel)
    assert not {seisme, jo, mort} & _fiches(cx, "Thanarchy")
    e.creer_terme(dv.AXE_PASSE, "Fait géophysique", nouvel_axe="Passe la divergence")
    e.creer_terme(dv.AXE_PASSE, "Échéance fixée")
    e.modifier(seisme, classer=[f"{dv.AXE_PASSE}:Fait géophysique"])
    e.modifier(jo, classer=[f"{dv.AXE_PASSE}:Échéance fixée"])
    recues = _fiches(cx, "Thanarchy")
    assert {seisme, jo} <= recues
    assert mort not in recues  # une mort naturelle peut changer : elle ne passe pas
    # une fiche propre à une autre ligne, même classée, n'est pas reçue
    autre = e.creer("Événement ponctuel", "Séisme hors ligne principale", champs={"début": "2023"},
                    classements=[f"{dv.AXE_PASSE}:Fait géophysique"])
    assert autre not in _fiches(cx, "Thanarchy")


def test_commandes_terme_et_ligne(tmp_path, capsys):
    base = tmp_path / "b.db"
    _preparer(ouvrir(base)).close()
    args = ["--base", str(base), "--donnees", str(tmp_path / "d")]
    assert main([*args, "terme", "univers", "Univers réels", "--renommer", "Ligne principale"]) == 0
    assert "Terme modifié" in capsys.readouterr().out
    assert main([*args, "ligne", "Thanarchy", "--divergence", "2015-01-12"]) == 0
    assert "Ligne temporelle réglée" in capsys.readouterr().out
    c = ouvrir(base)
    assert dv.ligne(c, "Thanarchy")["date"] == "2015-01-12"
    assert dv.ligne(c, "Thanarchy")["parente"] == "Ligne principale"
    c.close()
    assert main([*args, "terme", "univers", "Thanarchy"]) == 1
    assert "rien à changer" in capsys.readouterr().err
