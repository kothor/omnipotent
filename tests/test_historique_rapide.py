"""Photo d'une fiche pour l'historique (Edition._etat) sans ce que l'écran calcule pour l'afficher (Kothor, 22/12) :
une correction en masse de milliers de fiches prenait des heures (~0,6 s par photo, ordre des propriétés)."""

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.edition import lecture, proprietes
from tests.test_recettes_calculs import _preparer


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _une_fiche(cx):
    return cx.execute("SELECT source_id FROM relation GROUP BY source_id ORDER BY count(*) DESC LIMIT 1").fetchone()[0]


def test_la_photo_ne_calcule_pas_l_affichage(cx, monkeypatch):
    def interdit(*a, **k):
        raise AssertionError("calcul d'affichage pendant une photo d'historique")
    o = _une_fiche(cx)
    complete = lecture.fiche(cx, o, limite_relations=None, entrantes=False)
    for nom in ("de_la_fiche", "pointent_ici"):
        monkeypatch.setattr(proprietes, nom, interdit)
    monkeypatch.setattr(lecture, "encart", interdit)
    photo = lecture.fiche(cx, o, limite_relations=None, entrantes=False, avec_encart=False)
    for cle in ("type", "noms", "etat_redaction", "champs", "classements", "note", "citations", "proprietes_fiche",
                "statut_canonique", "supprime_le"):
        assert photo[cle] == complete[cle]
    ed.Edition(cx, "Claude")._etat(o)  # la photo de l'historique passe par là


def test_une_modification_garde_son_historique(cx):
    o = _une_fiche(cx)
    e = ed.Edition(cx, "Claude")
    avant = e._etat(o)
    e.modifier(o, etat="à relire")
    apres = e._etat(o)
    assert avant["etat_redaction"] != apres["etat_redaction"] and avant["relations"] == apres["relations"]
