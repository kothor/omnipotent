"""Créer un type de lien (« Métropole » / « Possessions coloniales ») et y convertir des liens existants."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import donnees
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
# dans l'échantillon (noms inventés), la première a la seconde dans « Membres »
EMPIRE = "Fédération zerugevit"
PAYS = "Internationale tude-cemopigac"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _liens(cx, code):
    return sorted((ed.nom_principal(cx, r[0]), ed.nom_principal(cx, r[1])) for r in cx.execute(
        "SELECT r.source_id, r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
        "WHERE t.code=?", (code,)))


def test_creer_un_type_de_lien(cx):
    e = ed.Edition(cx, "Claude")
    assert e.creer_type_relation("Métropole", "Métropole", "Possessions coloniales", sans_reciproque=True) \
        == "rel:Métropole"
    t = {x["code"]: x for x in ed.lister_types_relation(cx)}["Métropole"]
    assert (t["libelle"], t["libelle_inverse"], t["symetrique"], t["usages"]) == \
        ("Métropole", "Possessions coloniales", False, 0)
    assert cx.execute("SELECT sans_reciproque FROM type_relation WHERE code='Métropole'").fetchone()[0] == 1


def test_noms_deja_pris_refuses(cx):
    e = ed.Edition(cx, "Claude")
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.creer_type_relation("Factions:Membres", "Autre")
    with pytest.raises(ed.ErreurEdition, match="nomme déjà"):
        e.creer_type_relation("Nouveau", "Membre de")  # libellé inverse de « Membres »
    with pytest.raises(ed.ErreurEdition, match="symétrique"):
        e.creer_type_relation("Nouveau", "Alliés", "Alliés de", symetrique=True)


def test_retyper_en_retournant_le_lien(cx):
    """« Le pays est membre de l'empire » devient « l'empire a pour métropole le pays », sources gardées."""
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Métropole", "Métropole", "Possessions coloniales", sans_reciproque=True)
    source = e.creer("Source", "https://exemple.org/empire")
    rid = cx.execute("SELECT r.id FROM relation r WHERE r.type_relation_id='rel:Factions:Membres' AND "
                     "r.source_id=? AND r.cible_id=?", (ed.resoudre(cx, EMPIRE), ed.resoudre(cx, PAYS))).fetchone()[0]
    cx.execute("INSERT INTO citation (source_id, cible_table, cible_id, localisation) VALUES (?, 'relation', ?, 'p. 3')",
               (source, str(rid)))
    # saisi depuis le pays : « Membre de » l'empire → « Possessions coloniales » : l'empire
    touchees = e.retyper(PAYS, "Membre de", EMPIRE, "Possessions coloniales")
    assert _liens(cx, "Métropole") == [(EMPIRE, PAYS)]
    assert (EMPIRE, PAYS) not in _liens(cx, "Factions:Membres")
    assert cx.execute("SELECT count(*) FROM citation WHERE cible_table='relation' AND cible_id=?",
                      (str(rid),)).fetchone()[0] == 1
    assert touchees == [ed.resoudre(cx, EMPIRE)]
    assert ed.historique(cx, touchees[0], 1)[0]["auteur"] == "Claude"
    with pytest.raises(ed.ErreurEdition, match="ne va que dans un sens"):
        e.lier(PAYS, "Métropole", EMPIRE)


def test_retyper_change_la_source(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Métropole", "Métropole", "Possessions coloniales")
    touchees = e.retyper(EMPIRE, "Factions:Membres", PAYS, "~Métropole")  # le pays devient la source
    assert _liens(cx, "Métropole") == [(PAYS, EMPIRE)]
    assert sorted(touchees) == sorted([ed.resoudre(cx, EMPIRE), ed.resoudre(cx, PAYS)])
    with pytest.raises(ed.ErreurEdition, match="n'existe pas"):
        e.retyper(EMPIRE, "Factions:Membres", PAYS, "Métropole")


def test_commandes(cx, tmp_path):
    d, base = tmp_path / "d", tmp_path / "b.sqlite"
    donnees.ecrire(cx, d)
    donnees.lire(d, base)
    om = [sys.executable, "-m", "omnipotent", "--donnees", str(d), "--base", str(base)]
    r = subprocess.run(om + ["type-lien", "Métropole", "--creer", "Métropole", "--inverse", "Possessions coloniales",
                             "--sans-reciproque"], capture_output=True, text=True, encoding="utf-8", check=False)
    assert r.returncode == 0, r.stderr
    r = subprocess.run(om + ["retyper", PAYS, "Membre de", EMPIRE, "Possessions coloniales"],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert r.returncode == 0, r.stderr
    assert _liens(ouvrir(base), "Métropole") == [(EMPIRE, PAYS)]
