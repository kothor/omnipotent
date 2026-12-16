"""Règles verrouillées par la famille d'un modèle (voir ``modeles.regles_de_famille``) : un événement a une
date obligatoire, ni date de fin ni événement de début ou de fin ; une entité n'a pas de date (elle est datée par
ses événements) ; un article n'a rien d'imposé. Elles ne sont pas écrites dans les données, l'emportent sur
toute règle écrite et ne se changent pas."""

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_evenements_prolonges import _cadre, _guerre


@pytest.fixture
def cx():
    c = _preparer(ouvrir(":memory:"))
    _cadre(c)
    return c


def _prop(cx, modele, cle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle)


def test_un_evenement_a_une_date_obligatoire_verrouillee(cx):
    for modele in ("Événement", "Événement ponctuel"):  # sur la racine et dans tout l'arbre
        debut = _prop(cx, modele, "champ:début")
        assert (debut["regle"], debut["verrouillee"], debut["propre"]) == ("obligatoire", "Événement", None)
        assert debut["imposee"] == "obligatoire"  # l'écran ne la laisse pas glisser ailleurs
        assert (_prop(cx, modele, "champ:fin")["regle"], _prop(cx, modele, "Histoire:Début")["regle"]) == (
            "interdit", "interdit")
    assert _prop(cx, "Événement", "axe:sorte")["verrouillee"] is None
    sans_date = ed.Edition(cx, "Kothor").creer("Événement ponctuel", "Élection sans date")
    d = [x for x in modeles.defauts_fiche(cx, sans_date) if x["propriete"] == "champ:début"]
    assert len(d) == 1 and d[0]["regle"] == "obligatoire" and d[0]["modele"] == "Événement"


def test_on_ne_peut_pas_changer_une_regle_de_famille(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="famille Événement : règle verrouillée"):
        e.regler_liens("Événement", {"champ:début": "facultatif"})
    with pytest.raises(ed.ErreurEdition, match="verrouillée"):
        e.regler_liens("Événement ponctuel", {"Histoire:Fin": "facultatif"})
    with pytest.raises(ed.ErreurEdition, match="verrouillée"):
        e.limiter("Événement", minimums={"champ:début": 0})
    e.regler_liens("Événement", {"champ:début": "obligatoire"})  # la même règle : rien ne change
    with pytest.raises(ed.ErreurEdition, match="verrouillée"):
        e.regler_liens("Événement prolongé", {"champ:début": "facultatif"})  # famille Entité : pas de date


def test_une_regle_ecrite_contraire_est_ignoree(cx):
    """Une règle écrite avant (données d'avant, autre famille…) ne l'emporte pas sur celle de la famille."""
    cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES ('type:Événement ponctuel', "
               "'champ', 'début', 'facultatif')")
    assert modeles.regle(cx, "Événement ponctuel", "champ:début") == "obligatoire"
    assert modeles.regles_propres(cx, "type:Événement ponctuel") == {"champ:début": "facultatif"}  # historique


def test_refus_a_la_saisie(cx):
    e = ed.Edition(cx, "Kothor")
    ev = e.creer("Événement ponctuel", "Siège bref", champs={"début": "1848-03-15"})
    with pytest.raises(ed.ErreurEdition, match="interdit"):  # un événement n'a pas d'événement de fin
        e.lier(ev, "Histoire:Fin", e.creer("Événement ponctuel", "Fin du siège", champs={"début": "1848-03-20"}))
    with pytest.raises(modeles.ErreurModele, match="champ « fin » interdit"):
        e.modifier(ev, champs={"fin": "1848-03-20"})
    with pytest.raises(modeles.ErreurModele, match="champ « début » interdit"):  # une entité n'a pas de date
        e.modifier(_guerre(e), champs={"début": "1847"})


def test_un_article_n_a_rien_d_impose(cx):
    assert modeles.regles_de_famille(cx, "article") == {}
    assert not [x for x in modeles.modele(cx, "Concept")["liens"] if x["verrouillee"]]
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Concept", {"Histoire:Début": "facultatif"})
    assert modeles.regle(cx, "Concept", "Histoire:Début") == "facultatif"


def test_les_regles_de_depart_ne_recopient_pas_celles_de_la_famille(cx):
    cx.execute("DELETE FROM regle_lien")
    proposees = modeles.deduire(cx)
    assert "Histoire:Début" not in proposees["Événement"] and "Histoire:Personnages" in proposees["Événement"]
    assert "Histoire:Début" in proposees["Concept"]
