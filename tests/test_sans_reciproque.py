"""« Membres » ne va que dans un sens : l'OTAN a pour membres les États-Unis, jamais l'inverse en même temps."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import donnees
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser

ICI = Path(__file__).parent
# dans l'échantillon (noms inventés), la première a la seconde dans « Membres »
ALLIANCE = "Fédération zerugevit"
MEMBRE = "Internationale tude-cemopigac"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _membres(cx, ref):
    return sorted(ed.nom_principal(cx, r[0]) for r in cx.execute(
        "SELECT cible_id FROM relation WHERE type_relation_id='rel:Factions:Membres' AND source_id=?",
        (ed.resoudre(cx, ref),)))


def test_membres_declare_sans_reciproque(cx):
    assert cx.execute("SELECT sans_reciproque FROM type_relation WHERE code='Factions:Membres'").fetchone()[0] == 1
    assert cx.execute("SELECT count(*) FROM type_relation WHERE sans_reciproque").fetchone()[0] == 1
    # orienté : « Membres » côté organisation, « Membre de » côté membre
    assert tuple(cx.execute("SELECT libelle, libelle_inverse, symetrique FROM type_relation "
                            "WHERE code='Factions:Membres'").fetchone()) == ("Membres", "Membre de", 0)
    assert CONFIG["liens_sans_reciproque"] == ["Factions:Membres"]


def test_lien_dans_l_autre_sens_refuse(cx):
    e = ed.Edition(cx, "Kothor")
    assert MEMBRE in _membres(cx, ALLIANCE)
    with pytest.raises(ed.ErreurEdition, match="ne va que dans un sens"):
        e.lier(MEMBRE, "Factions:Membres", ALLIANCE)  # l'autre sens
    with pytest.raises(ed.ErreurEdition, match="ne va que dans un sens"):
        e.lier(ALLIANCE, "Membre de", MEMBRE)  # le même, par le libellé inverse
    with pytest.raises(ed.ErreurEdition, match="ne va que dans un sens"):
        e.lier(ALLIANCE, "~Factions:Membres", MEMBRE)
    with pytest.raises(ed.ErreurEdition, match="elle-même"):
        e.lier(ALLIANCE, "Factions:Membres", ALLIANCE)
    assert _membres(cx, MEMBRE) == []


def test_inverser_en_un_enregistrement(cx):
    """Retirer l'ancien sens et poser le nouveau dans le même « Enregistrer » est permis."""
    e = ed.Edition(cx, "Kothor")
    e.enregistrer(MEMBRE, delier=[{"relation": "Membre de", "cible": ALLIANCE}],
                  lier=[{"relation": "Factions:Membres", "cible": ALLIANCE}])
    assert _membres(cx, MEMBRE) == [ALLIANCE]
    assert MEMBRE not in _membres(cx, ALLIANCE)


def test_les_autres_liens_restent_libres(cx):
    e = ed.Edition(cx, "Kothor")
    e.lier(MEMBRE, "Factions:élément parent", ALLIANCE)
    e.lier(ALLIANCE, "Factions:élément parent", MEMBRE)  # absurde, mais pas déclaré sans réciproque


def test_reciproques_liste_les_paires_existantes(cx):
    assert ed.reciproques(cx) == []
    a, m = ed.resoudre(cx, ALLIANCE), ed.resoudre(cx, MEMBRE)
    cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id) VALUES ('rel:Factions:Membres', ?, ?)",
               (m, a))  # comme les paires importées de Notion
    paires = ed.reciproques(cx)
    assert [(p["lien"], sorted([p["a"]["nom"], p["b"]["nom"]])) for p in paires] == \
        [("Factions:Membres", sorted([ALLIANCE, MEMBRE]))]


def test_organiser_pose_la_regle_sur_une_base_lue_d_avant(cx, tmp_path):
    """Des données écrites avant ce changement (catalogue sans la colonne) : « organiser » pose la règle, puis
    elle survit à l'écriture et à la relecture des fichiers."""
    cx.execute("UPDATE type_relation SET sans_reciproque=0")
    assert organiser(cx, CONFIG)["sans_reciproque"] == 1
    donnees.ecrire(cx, tmp_path / "d")
    base = tmp_path / "b.sqlite"
    donnees.lire(tmp_path / "d", base)
    cx2 = ouvrir(base)
    assert cx2.execute("SELECT sans_reciproque FROM type_relation WHERE code='Factions:Membres'").fetchone()[0] == 1


def test_commande_reciproques(cx, tmp_path):
    base = tmp_path / "b.sqlite"
    donnees.ecrire(cx, tmp_path / "d")
    donnees.lire(tmp_path / "d", base)
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--donnees", str(tmp_path / "d"), "--base", str(base),
                        "reciproques"], capture_output=True, check=False, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert "Aucune paire à corriger." in r.stdout
