"""Un tag sur un modèle est seulement obligatoire (Kothor, 16/12) : ni interdit ni facultatif, par l'édition comme
par la commande et la page Tag."""
import pytest

from omnipotent import edition as ed
from omnipotent import tags
from tests.test_tags import cx  # noqa: F401  (fixture)


@pytest.mark.parametrize("regle", ["interdit", "facultatif"])
def test_interdit_et_facultatif_refuses(cx, regle):  # noqa: F811
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="seulement obligatoire"):
        e.regler_tags_modele("Faction", {"cadre:Récit": regle})
    assert tags.du_modele(cx, "type:Faction") == {}


def test_obligatoire_puis_retire(cx):  # noqa: F811
    e = ed.Edition(cx, "Kothor")
    e.regler_tags_modele("Faction", {"cadre:Récit": "obligatoire"})
    assert tags.du_modele(cx, "type:Faction")[tags.tag_id(cx, "cadre:Récit")][0] == "obligatoire"
    e.regler_tags_modele("Faction", {"cadre:Récit": "herite"})
    assert tags.du_modele(cx, "type:Faction") == {}


def test_page_tag_refuse_un_modele_interdit(cx):  # noqa: F811
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="seulement obligatoire"):
        e.enregistrer_tag(tags.tag_id(cx, "cadre:Récit"), modeles_={"Faction": "interdit"})
