"""`delier --englobes` (Kothor, 15 et 22/12) : retirer les régions recopiées à côté d'un lieu plus précis (Paris +
Territoire français + Europe de l'ouest → Paris), puisque les régions au-dessus se calculent. Tout passe par le rôle
« parent » des types de lien : aucun nom de lien ni de modèle dans le code."""

import subprocess
import sys

import pytest

from omnipotent import edition as ed
from omnipotent import masse
from omnipotent.base import ouvrir
from tests.test_recettes_calculs import _preparer

GEO = "Histoire:Géographie"
PARENT = "Géographie:Élément parent"
GUERRE = "Guerre dozoni rosum"
# dans l'échantillon (noms inventés), la guerre est déjà posée sur deux territoires ET sur leurs régions
TERRITOIRE, REGION = "Territoire rosum perafuca", "Peroro de l’est"
TERRITOIRE2, REGION2 = "Territoire rosum gatakoreg", "Siku du lipa"
HAUT, AUTRE = "Siku dafoleka", "Fezal-Zufamo"
RESTENT = sorted([TERRITOIRE, TERRITOIRE2, AUTRE])


def _id(cx, nom):
    return cx.execute("SELECT objet_id FROM nom WHERE texte = ?", (nom,)).fetchone()[0]


def _geo(cx, nom):
    return sorted(r[0] for r in cx.execute(
        "SELECT n.texte FROM relation r JOIN type_relation t ON t.id = r.type_relation_id JOIN nom n "
        "ON n.objet_id = r.cible_id AND n.sorte = 'principal' WHERE t.code = ? AND r.source_id = ?", (GEO, _id(cx, nom))))


def _base(cx, role=True):
    """La guerre recopie la région de chacun de ses deux territoires, et (deux niveaux) la région au-dessus de
    l'une d'elles ; une autre région, sans rapport, reste."""
    e = ed.Edition(cx, "Claude")
    if role:
        e.role_type_relation(PARENT, "parent")
    e.lier(REGION, PARENT, HAUT)  # Territoire rosum perafuca → Peroro de l'est → Siku dafoleka
    return e


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def test_retire_les_regions_au_dessus_a_tous_les_niveaux_apres_apercu(cx):
    e = _base(cx)
    avant = _geo(cx, GUERRE)
    assert avant == sorted(RESTENT + [REGION, REGION2, HAUT])
    b = masse.retirer_englobes(e, GEO)
    assert b.compte == 3 and _geo(cx, GUERRE) == avant  # aperçu : rien n'est écrit
    b = masse.retirer_englobes(e, GEO, appliquer=True)
    assert b.compte == 3
    assert _geo(cx, GUERRE) == RESTENT  # les lieux les plus précis et la région sans rapport restent
    assert cx.execute("SELECT count(*) FROM historique WHERE ligne_id = ? AND auteur = 'Claude' "
                      "AND action = 'modification'", (_id(cx, GUERRE),)).fetchone()[0] >= 1
    assert masse.retirer_englobes(e, GEO).compte == 0


def test_garde_un_lien_source_et_le_compte_dans_les_sautes(cx):
    e = _base(cx)
    rid = cx.execute("SELECT r.id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id WHERE t.code = ? "
                     "AND r.source_id = ? AND r.cible_id = ?", (GEO, _id(cx, GUERRE), _id(cx, REGION))).fetchone()[0]
    cx.execute("INSERT INTO citation (source_id, cible_table, cible_id) VALUES (?, 'relation', ?)",
               (_id(cx, AUTRE), str(rid)))
    b = masse.retirer_englobes(e, GEO, appliquer=True)
    assert b.compte == 2 and len(b.refus) == 1
    assert REGION in _geo(cx, GUERRE) and HAUT not in _geo(cx, GUERRE)


def test_rien_sans_le_role_parent_aucun_nom_en_dur(cx):
    e = _base(cx, role=False)
    cx.execute("UPDATE type_relation SET role_temps = NULL WHERE role_temps = 'parent'")
    assert masse.retirer_englobes(e, GEO).compte == 0


def test_tous_les_types_et_filtre(cx):
    e = _base(cx)
    assert masse.retirer_englobes(e, filtre=masse.Filtre(nom="zzz-aucune")).compte == 0
    assert masse.retirer_englobes(e).compte >= 3


def test_commande(cx, tmp_path):
    base = tmp_path / "t.db"
    disque = ouvrir(base)
    cx.backup(disque)
    disque.close()

    def cli(*args):
        return subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees",
                               str(tmp_path / "sans-donnees"), "delier", *args, "--journal", "-"],
                              capture_output=True, text=True, encoding="utf-8", check=False)

    _base(ouvrir(base)).cx.commit()
    r = cli(GEO, "--englobes")
    assert r.returncode == 0, r.stderr
    assert "3 changement(s)" in r.stdout and "aperçu" in r.stdout
    r = cli(GEO, "--englobes", "--doublons")
    assert r.returncode != 0 and "un seul à la fois" in (r.stdout + r.stderr)
    r = cli(GEO, "--englobes", "--appliquer")
    assert r.returncode == 0, r.stderr
    assert _geo(ouvrir(base), GUERRE) == RESTENT
