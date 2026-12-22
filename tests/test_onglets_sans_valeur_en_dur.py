"""Onglets d'état des listes : la liste des états vient du serveur (edition.commun.ETATS), rien en dur dans
la page (Kothor, 22/12 : rien de nouveau codé en dur, gérer les différents cas)."""

from pathlib import Path

from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition import commun

SRC = Path(__file__).parent.parent / "interface" / "src"


def test_onglets_dans_l_ordre_du_plus_avance(tmp_path):
    base = tmp_path / "test.db"
    ouvrir(base)
    r = TestClient(creer_app(base, auteur="Kothor")).get("/api/onglets-etats").json()
    assert r == [{"etat": "validée", "libelle": "Validées"}, {"etat": "à relire", "libelle": "À relire"},
                 {"etat": "brouillon", "libelle": "Brouillons"}]


def test_un_etat_ajoute_a_son_onglet(monkeypatch):
    monkeypatch.setattr(commun, "ETATS", commun.ETATS + ("publiée",))
    assert commun.onglets_etats()[0] == {"etat": "publiée", "libelle": "Publiée"}


def test_page_sans_liste_d_etats_en_dur():
    page = (SRC / "Liste.svelte").read_text(encoding="utf-8")
    assert '"Validées"' not in page and '"etat:validée"' not in page and "api.ongletsEtats()" in page
