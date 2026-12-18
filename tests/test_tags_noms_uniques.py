"""Tous les tags ont un nom différent (Kothor, 18/12) : majuscules et accents ignorés, tags racines et tags des
modèles compris ; les univers ne sont pas des tags. Refusé à la création d'un tag (y compris depuis la page d'un
modèle), à son renommage, et à la création d'un modèle (son tag porte son nom)."""

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import tags
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return b


@pytest.fixture
def e(base):
    return ed.Edition(ouvrir(base), "Kothor")


def test_cle_de_nom_ignore_majuscules_accents_et_espaces():
    assert tags.cle_de_nom("  Âge ") == tags.cle_de_nom("age") == tags.cle_de_nom("AGE")
    assert tags.cle_de_nom("Récit  secret") == tags.cle_de_nom("recit secret")


def test_creer_un_tag_au_nom_d_un_autre_axe_refuse(e):
    # « Récit » existe dans l'axe Cadre : pas de « récit » ailleurs, même sous une autre racine
    e.creer_terme("cadre", "Clandestin")
    with pytest.raises(ed.ErreurEdition, match="« Récit » existe déjà : tous les tags ont un nom différent"):
        e.creer_tag("Recit", "axe:cadre")
    with pytest.raises(ed.ErreurEdition, match="« Clandestin » existe déjà"):
        e.creer_terme("sorte", "CLANDESTIN")


def test_un_tag_racine_ne_prend_pas_le_nom_d_un_tag(e):
    with pytest.raises(ed.ErreurEdition, match="« Récit » existe déjà"):
        e.creer_tag("Récit")


def test_renommer_vers_un_nom_pris_refuse_mais_changer_la_casse_permis(e):
    e.creer_terme("sorte", "Clandestin")
    with pytest.raises(ed.ErreurEdition, match="« Récit » existe déjà"):  # dans un autre axe (Cadre)
        e.modifier_terme("sorte", "Clandestin", nouveau_libelle="récit")
    e.modifier_terme("sorte", "Clandestin", nouveau_libelle="clandestin")  # lui-même : permis


def test_nouveau_modele_au_nom_d_un_tag_refuse(e):
    with pytest.raises(ed.ErreurEdition, match="« Récit » existe déjà"):
        e.creer_modele("Récit", "Événement")


def test_tag_au_nom_d_un_modele_refuse(e):
    e.creer_modele("Clandestinité", "Événement")  # son tag porte son nom
    with pytest.raises(ed.ErreurEdition, match="« Clandestinité » existe déjà"):
        e.creer_terme("cadre", "clandestinite")


def test_depuis_la_page_d_un_modele_refuse_et_rien_n_est_garde(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/enregistrer", json={
        "tags": {"nouveau:recit": "obligatoire"}, "nouveaux_tags": [{"nom": "recit"}]})
    assert r.status_code == 400 and "tous les tags ont un nom différent" in r.text
    assert tags.du_modele(ouvrir(base), "type:Faction") == {}
