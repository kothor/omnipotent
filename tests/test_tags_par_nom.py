"""Un tag se désigne par son nom seul dans les commandes (Kothor, 18/12 : plus de racines) : « --classe Guerre »,
« --classer Marine », « modele M --tag Marine=obligatoire », « terme Guerre --definition … », « terme Marine
--creer » (tag à plat). « axe:terme » marche toujours ; un univers se désigne par son nom ou « univers:Nom »."""

import pytest

from omnipotent import edition as ed
from omnipotent import masse
from tests.test_catalogue_commandes import _cli, chemin  # noqa: F401  (fixture)

GUERRE = "cb1431a6-2462-50f7-b58b-b46e9651aec4"  # « Guerre dozoni rosum », Sorte : Guerre
PANIPO = "9615309b-bd73-5e21-ba81-f7e88e2d148d"  # « Talike Panipo »


def _ids(e, classes=(), sauf=()):
    f = masse.Filtre(classes=list(classes), sauf_classes=list(sauf))
    sql, p = f.condition(e.cx, e)
    return {r[0] for r in e.cx.execute(f"SELECT o.id FROM objet o WHERE {sql}", p)}


@pytest.fixture
def e(chemin):  # noqa: F811
    from omnipotent.base import ouvrir
    return ed.Edition(ouvrir(chemin), "Claude")


def test_filtre_par_nom_seul(e):
    assert GUERRE in _ids(e, ["Guerre"]) == _ids(e, ["sorte:Guerre"])
    assert _ids(e, ["guerre"]) == _ids(e, ["Guerre"])  # majuscules ignorées
    assert GUERRE not in _ids(e, sauf=["Guerre"])
    with pytest.raises(ed.ErreurEdition, match="tag inconnu"):
        _ids(e, ["Pas un tag"])


def test_creer_poser_retirer_par_nom(chemin):  # noqa: F811
    assert "Tag créé" in _cli(chemin, "terme", "Marine", "--creer", "--definition", "Flottes et ports")
    from omnipotent.base import ouvrir

    def a_marine():
        cx = ouvrir(chemin)
        try:
            return cx.execute("SELECT 1 FROM classement c JOIN terme t ON t.id = c.terme_id WHERE c.objet_id = ? "
                              "AND t.libelle = 'Marine'", (PANIPO,)).fetchone() is not None
        finally:
            cx.close()
    _cli(chemin, "modifier", PANIPO, "--classer", "Marine")
    assert a_marine()
    _cli(chemin, "modifier", PANIPO, "--declasser", "marine")
    assert not a_marine()
    assert "tag inconnu" in _cli(chemin, "terme", "Inconnu", "--definition", "x", ok=False)


def test_terme_et_modele_par_nom(chemin):  # noqa: F811
    from omnipotent.base import ouvrir
    assert "terme:sorte:Guerre" in _cli(chemin, "terme", "Guerre", "--definition", "Conflit armé")
    cx = ouvrir(chemin)
    assert cx.execute("SELECT definition FROM terme WHERE id = 'terme:sorte:Guerre'").fetchone()[0] == "Conflit armé"
    cx.close()
    _cli(chemin, "terme", "sorte", "Guerre", "--definition", "Conflit armé entre États")  # l'ancienne forme marche
    _cli(chemin, "terme", "Marine", "--creer")
    _cli(chemin, "terme", "Marine", "--avec", "Guerre=obligatoire")
    type_code = "Ticket"
    _cli(chemin, "modele", type_code, "--tag", "Marine=obligatoire")
    assert "Marine" in _cli(chemin, "modele", type_code)
