"""Retrait des valeurs partagées et des listes de tags (Kothor, 16/12) : les tables disparaissent de la base, les
champs des modèles restent."""
import pytest
from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return b


def _tables(cx):
    return {r[0] for r in cx.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'trigger')")}


def test_tables_et_declencheurs_retires(base):
    noms = _tables(ouvrir(base))
    assert not noms & {"valeur_def", "valeur_tag", "champ_valeur_type", "champ_valeur_type_maj", "champ_valeur_cree"}
    assert "champ" in noms


def test_plus_de_creation_de_valeur(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    assert client.post("/api/valeur/creer", json={"libelle": "Tonnage", "nature": "nombre"}).status_code in (404, 405)

