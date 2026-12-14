"""Après une mise à jour, le navigateur doit montrer le nouveau logo : le logo et la page (même nom d'une
version à l'autre) sont servis avec « Cache-Control: no-cache », pour qu'il redemande s'ils ont changé."""

import pytest
from fastapi.testclient import TestClient

from omnipotent.api import STATIQUE, creer_app
from omnipotent.base import ouvrir

pytestmark = pytest.mark.skipif(not (STATIQUE / "index.html").exists(), reason="interface pas construite")


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "test.db"
    ouvrir(base).close()
    return TestClient(creer_app(base, auteur="Kothor"))


def test_logo_redemande_au_serveur(client):
    r = client.get("/logo.svg")
    assert r.status_code == 200 and "svg" in r.headers["content-type"]
    assert r.headers["cache-control"] == "no-cache"


def test_page_redemandee_au_serveur(client):
    for adresse in ("/", "/objet/quelque-chose"):
        r = client.get(adresse)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
