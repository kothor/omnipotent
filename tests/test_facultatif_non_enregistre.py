"""Une règle « facultatif » n'apprend rien (règle par défaut ; un sous-modèle ne peut pas assouplir son parent) :
on ne l'enregistre plus (Kothor, 17/12). La poser revient à retirer la règle du modèle ; fondre des modèles ne la
recopie pas et ne la compte pas comme perdue."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import masse, modeles
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
PARENT = "Géographie:Élément parent"


@pytest.fixture
def cx(tmp_path):
    c = ouvrir(tmp_path / "t.db")
    importer(c, Export(ICI / "echantillon"))
    return c


def _nombre(cx, table):
    return cx.execute(f"SELECT count(*) FROM {table} WHERE regle = 'facultatif'").fetchone()[0]


def test_poser_facultatif_n_enregistre_rien(cx):
    """Un classement facultatif ne s'écrit pas ; un lien « 0 ou plus » (facultatif) s'écrit depuis le 18/12 : c'est
    le déclarer sur le modèle (Kothor : ce qui n'est pas déclaré n'est pas prévu)."""
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Lieu", {PARENT: "facultatif", "axe:sorte": "facultatif"})
    assert _nombre(cx, "regle_lien") == 1 and _nombre(cx, "regle_propriete") == 0
    assert modeles.regle(cx, "Lieu", PARENT) == "facultatif"
    e.regler_lien("Lieu", PARENT, "interdit")
    e.regler_lien("Lieu", PARENT, None)  # plus déclaré : la règle est retirée
    assert not cx.execute("SELECT 1 FROM regle_lien").fetchone()
    assert modeles.regle(cx, "Région", PARENT) == "facultatif"


def test_fondre_ne_recopie_pas_facultatif(cx):
    for t in ("type:Région", "type:Macro-région"):
        cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES (?, 'axe', 'sorte', "
                   "'facultatif')", (t,))
    cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES ('type:Région', 'axe', "
               "'categories-notion', 'facultatif')")
    cx.commit()
    b = masse.fondre_modeles(ed.Edition(cx, "Claude"), ["Région", "Macro-région"], "Territoire", appliquer=True)
    assert b.compte > 0 and not any("perdues" in r for r in b.remarques)
    assert not cx.execute("SELECT 1 FROM regle_propriete WHERE type_id = (SELECT objet_id FROM type "
                          "WHERE code='Territoire')").fetchone()
