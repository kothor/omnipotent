"""``modele TYPE --remonter`` : ce que tous les sous-modèles directs déclarent pareil est déclaré une seule fois sur
le parent (Kothor, 21/12 : un modèle « Temps long » au-dessus de Période et d'Événement prolongé)."""

import json
import subprocess
import sys

import pytest

from omnipotent import edition as ed
from omnipotent import modeles, proprietes_calculees, tags
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer


@pytest.fixture
def cx():
    c = _preparer(ouvrir(":memory:"))
    e = ed.Edition(c, "Kothor")
    e.creer_modele("Durable", famille="Entité")
    for m in ("Ère", "Conflit long"):
        e.creer_modele(m, "Durable")
        e.creer_champ(m, "en cours", "booléen")
        e.regler_lien(m, "Histoire:Géographie", "facultatif")
        e.regler_encart(m, ["~Histoire:Géographie"])
        c.execute("INSERT INTO propriete_calculee (type_id, calcul, libelle) VALUES (?, 'duree', 'Durée')",
                  (modeles._type_id(c, m),))
    e.regler_lien("Ère", "Histoire:Factions (périodes)", "facultatif")  # seulement sur Ère : reste en bas
    return c


def _tid(cx, code):
    return modeles._type_id(cx, code)


def _declare(cx, code, champ):
    return cx.execute("SELECT 1 FROM champ WHERE type_id=? AND code=? AND objet_id IS NULL",
                      (_tid(cx, code), champ)).fetchone() is not None


def test_remonte_ce_qui_est_commun_avec_les_valeurs(cx):
    e = ed.Edition(cx, "Kothor")
    belle = e.creer("Ère", "Belle Époque test")
    e.modifier(belle, champs={"en cours": "oui"})
    b = e.remonter_proprietes("Durable", appliquer=True)
    assert b["champs"] == ["en cours"] and b["encart"] and b["calculs"] == ["Durée"] and b["fiches"] == 1
    # déclaré une fois sur le parent, plus sur les sous-modèles
    assert _declare(cx, "Durable", "en cours")
    assert not _declare(cx, "Ère", "en cours") and not _declare(cx, "Conflit long", "en cours")
    assert modeles.regles_propres(cx, _tid(cx, "Durable")).get("Histoire:Géographie") == "facultatif"
    assert "Histoire:Géographie" not in modeles.regles_propres(cx, _tid(cx, "Ère"))
    # la valeur de la fiche suit
    assert cx.execute("SELECT c.type_id FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = ?",
                      (belle,)).fetchone()[0] == _tid(cx, "Durable")
    # ce qui n'est que sur un sous-modèle reste chez lui
    assert modeles.regles_propres(cx, _tid(cx, "Ère")).get("Histoire:Factions (périodes)") == "facultatif"
    assert "Histoire:Factions (périodes)" not in modeles.regles_propres(cx, _tid(cx, "Durable"))
    # encart et calcul : sur le parent, hérités
    assert modeles.encart_propre(cx, _tid(cx, "Ère")) is None
    assert modeles.encart_effectif(cx, _tid(cx, "Ère"))[1] == _tid(cx, "Durable")
    assert "duree" in proprietes_calculees.propres(cx, _tid(cx, "Durable"))
    assert "duree" in proprietes_calculees.effectives(cx, _tid(cx, "Conflit long"))
    # historique : les modèles touchés, et la fiche (pour qu'elle parte au prochain envoi)
    assert ed.historique(cx, _tid(cx, "Durable")) and ed.historique(cx, belle)


def test_apercu_n_ecrit_rien(cx):
    avant = cx.execute("SELECT count(*) FROM historique").fetchone()[0]
    b = ed.Edition(cx, "Kothor").remonter_proprietes("Durable")
    assert b["champs"] == ["en cours"]
    assert not _declare(cx, "Durable", "en cours") and _declare(cx, "Ère", "en cours")
    assert cx.execute("SELECT count(*) FROM historique").fetchone()[0] == avant


def test_differents_ou_seul_sous_modele(cx):
    e = ed.Edition(cx, "Kothor")
    e.limiter("Ère", {"Histoire:Géographie": 1})  # nombre différent : la propriété reste sur chacun
    b = e.remonter_proprietes("Durable", appliquer=True)
    assert "Géographie" not in b["liens"]
    assert modeles.regles_propres(cx, _tid(cx, "Conflit long")).get("Histoire:Géographie") == "facultatif"
    e.creer_modele("Seul", "Personnage")
    with pytest.raises(ed.ErreurEdition, match="moins de deux sous-modèles"):
        e.remonter_proprietes("Seul")
    with pytest.raises(ed.ErreurEdition, match="rien de commun"):
        e.remonter_proprietes("Durable", appliquer=True)  # déjà fait


def test_modeles_vises_reunis(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_tags_de_modeles()
    tag = tags.tags_de_modeles(cx)
    faction, personnage = tag[_tid(cx, "Faction")], tag[_tid(cx, "Personnage")]
    for m, vise in (("Ère", faction), ("Conflit long", personnage)):
        cx.execute("INSERT INTO cible_lien (type_id, type_relation_id, sens, terme_id) SELECT ?, id, 'sortant', ? "
                   "FROM type_relation WHERE code = 'Histoire:Géographie'", (_tid(cx, m), vise))
    e.remonter_proprietes("Durable", appliquer=True)
    vises = lambda m: {t for (t,) in cx.execute("SELECT terme_id FROM cible_lien WHERE type_id=?", (_tid(cx, m),))}
    assert vises("Durable") == {faction, personnage}
    assert vises("Ère") == {faction}  # plus étroit : gardé


def test_ligne_de_commande(tmp_path):
    base = tmp_path / "o.db"
    c = _preparer(ouvrir(base))
    e = ed.Edition(c, "Kothor")
    e.creer_modele("Durable", famille="Entité")
    for m in ("Ère", "Conflit long"):
        e.creer_modele(m, "Durable")
        e.creer_champ(m, "en cours", "booléen")
    c.close()
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), *x],
                                       capture_output=True, text=True, check=False)
    r = lancer("modele", "Durable", "--remonter")
    assert r.returncode == 0 and "1 propriétés : en cours" in r.stdout and "Rien n'est écrit" in r.stdout
    r = lancer("modele", "Durable", "--remonter", "--appliquer", "--json")
    assert r.returncode == 0 and json.loads(r.stdout)["champs"] == ["en cours"]
