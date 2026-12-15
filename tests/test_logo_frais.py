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


def test_adresse_du_logo_d_onglet_change_avec_le_logo(tmp_path):
    """Le navigateur garde l'icône d'onglet même en « no-cache » : l'adresse porte l'empreinte du logo."""
    from omnipotent.api import page_interface

    (tmp_path / "index.html").write_text('<link rel="icon" type="image/svg+xml" href="/logo.svg" />', "utf-8")
    (tmp_path / "logo.svg").write_text("<svg>ancien</svg>", "utf-8")
    ancienne = page_interface(tmp_path)
    (tmp_path / "logo.svg").write_text("<svg>nouveau</svg>", "utf-8")
    nouvelle = page_interface(tmp_path)
    assert 'href="/logo.svg?v=' in ancienne and 'href="/logo.svg?v=' in nouvelle
    assert ancienne != nouvelle
    assert page_interface(tmp_path) == nouvelle  # même logo, même adresse


def test_page_servie_avec_logo_versionne(client):
    for adresse in ("/", "/index.html", "/objet/quelque-chose"):
        r = client.get(adresse)
        assert r.status_code == 200 and 'href="/logo.svg?v=' in r.text
        assert r.headers["cache-control"] == "no-cache"


def test_favicon_ico_donne_le_logo(client):
    r = client.get("/favicon.ico")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/")
    assert r.content.startswith(b"\x00\x00\x01\x00")  # omnipotent.ico, pas la page de l'appli
