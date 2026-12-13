"""« Parallèles » de Géographie (un lieu et son équivalent dans un autre univers) vaut dans les deux sens, mais
l'import l'avait rangé à sens unique, avec des paires en double (A → B et B → A) : « symetriser » le déclare
symétrique et ne garde qu'un lien par paire, avec historique. Un réimport le range directement ainsi."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer

ICI = Path(__file__).parent
CODE = "Géographie:Parallèles"


def _base(chemin):
    cx = ouvrir(chemin)
    importer(cx, Export(ICI / "echantillon"))
    # le lien tel que l'import l'a rangé sur la vraie base : à sens unique, inverse homonyme
    cx.execute("INSERT INTO type_relation (id, code, libelle, libelle_inverse, symetrique) "
               "VALUES ('rel:Géographie:Parallèles', ?, 'Parallèles', 'Parallèles', 0)", (CODE,))
    cx.commit()
    return cx


@pytest.fixture
def cx(tmp_path):
    return _base(tmp_path / "t.db")


def _regions(cx):
    return sorted(r[0] for r in cx.execute(
        "SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE t.code = 'Région'"))


def _liens(cx):
    return sorted(tuple(x) for x in cx.execute("SELECT r.source_id, r.cible_id FROM relation r JOIN type_relation t "
                             "ON t.id = r.type_relation_id WHERE t.code = ?", (CODE,)).fetchall())


def test_paires_fusionnees_et_liens_ranges(cx):
    a, b, c, d = _regions(cx)
    e = ed.Edition(cx, "import")
    e.lier(a, CODE, b)
    e.lier(b, CODE, a)  # la même paire, dans l'autre sens
    e.lier(d, CODE, c)  # rangé « à l'envers »
    cx.execute("INSERT INTO citation (source_id, cible_table, cible_id) SELECT ?, 'relation', CAST(r.id AS TEXT) "
               "FROM relation r WHERE r.source_id=? AND r.cible_id=?", (c, b, a))  # citation sur le doublon
    apercu = ed.Edition(cx, "Claude").symetriser(CODE)
    assert (apercu["doublons_retires"], apercu["liens_retournes"]) == (1, 1)
    assert len(_liens(cx)) == 3  # aperçu : rien n'a changé
    ed.Edition(cx, "Claude").symetriser(CODE, appliquer=True)
    assert _liens(cx) == [(a, b), (c, d)]
    t = cx.execute("SELECT symetrique, libelle_inverse FROM type_relation WHERE code=?", (CODE,)).fetchone()
    assert tuple(t) == (1, None)
    # la citation du doublon a suivi le lien gardé
    rid = cx.execute("SELECT id FROM relation WHERE source_id=? AND cible_id=?", (a, b)).fetchone()[0]
    assert cx.execute("SELECT count(*) FROM citation WHERE cible_table='relation' AND cible_id=?",
                      (str(rid),)).fetchone()[0] == 1
    # recommencer ne change plus rien
    assert ed.Edition(cx, "Claude").symetriser(CODE)["fiches"] == 0


def test_historique_des_fiches_changees(cx):
    a, b, *_ = _regions(cx)
    ed.Edition(cx, "import").lier(b, CODE, a)
    ed.Edition(cx, "Claude").symetriser(CODE, appliquer=True)
    assert ed.historique(cx, b)[0]["auteur"] == "Claude"
    assert "lien retiré" in ed.historique(cx, b)[0]["resume"]
    assert "lien ajouté" in ed.historique(cx, a)[0]["resume"]


def test_une_fois_symetrique_un_seul_lien_par_paire(cx):
    a, b, *_ = _regions(cx)
    ed.Edition(cx, "Claude").symetriser(CODE, appliquer=True)
    e = ed.Edition(cx, "Kothor")
    e.lier(b, CODE, a)
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.lier(a, CODE, b)
    assert _liens(cx) == [(a, b)]


def test_regle_du_sens_entrant_reprise(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Lieu", {"~" + CODE: "obligatoire"})
    ed.Edition(cx, "Claude").symetriser(CODE, appliquer=True)
    assert modeles.regle(cx, "Région", CODE) == "obligatoire"
    assert cx.execute("SELECT count(*) FROM regle_lien WHERE sens='entrant'").fetchone()[0] == 0
    assert [x["lien"] for x in modeles.modele(cx, "Lieu")["liens"]].count(CODE) == 1
    assert "~" + CODE not in [x["lien"] for x in modeles.modele(cx, "Lieu")["liens"]]


def test_reimport_le_range_symetrique():
    assert CODE in CONFIG["liens_symetriques"]


def test_ligne_de_commande(tmp_path):
    chemin = tmp_path / "t.db"
    cx = _base(chemin)
    a, b, *_ = _regions(cx)
    ed.Edition(cx, "import").lier(b, CODE, a)
    cx.close()
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(chemin), *x],
                                       capture_output=True, text=True, check=True).stdout
    assert "relancer avec --appliquer" in lancer("symetriser", CODE)
    assert "1 retournés" in lancer("symetriser", CODE, "--appliquer")
