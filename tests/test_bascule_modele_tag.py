"""« Passer au tag correspondant » sur la page d'un modèle, « Passer au modèle correspondant » sur la page de son tag
(Kothor, 18/12) : sur la page, la page passe à l'autre ; dans l'aperçu latéral, l'aperçu passe à l'autre."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).parent.parent / "interface/src"


@pytest.fixture
def client(tmp_path):
    b = tmp_path / "o.db"
    cx = _preparer(ouvrir(b))
    _cadre(cx)
    e = ed.Edition(cx, "Kothor")
    e.creer_tags_de_modeles()
    e.creer_tag("Tag ordinaire")
    cx.commit()
    cx.close()
    return TestClient(creer_app(b, auteur="Kothor"))


def test_le_modele_donne_son_tag_et_le_tag_son_modele(client):
    tid = client.get("/api/modeles/Faction").json()["tag_du_modele"]
    assert tid
    assert client.get("/api/tag", params={"id": tid}).json()["modele"] == "Faction"


def test_un_tag_ordinaire_n_a_pas_de_modele(client):
    ordinaire = next(t for t in client.get("/api/tags").json() if t["libelle"] == "Tag ordinaire")
    assert client.get("/api/tag", params={"id": ordinaire["id"]}).json()["modele"] is None


def lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_boutons_sur_les_deux_pages_et_dans_l_apercu():
    modele, tag, apercu, js = lire("Modele.svelte"), lire("Tag.svelte"), lire("Apercu.svelte"), lire("apercu.svelte.js")
    assert "Passer au tag correspondant" in modele and 'basculerVers("tag", m.tag_du_modele, apercu)' in modele
    assert "Passer au modèle correspondant" in tag and 'basculerVers("modele", t.modele, apercu)' in tag
    # un tag sans modèle : le même bouton, grisé, non cliquable (Kothor, 18/12)
    assert '{:else}<button class="bascule" disabled title="Ce tag n\'est le tag d\'aucun modèle">Pas de modèle correspondant</button>' in tag
    assert "<Tag id={cible.param} apercu={true} />" in apercu  # le tag sait qu'il est dans l'aperçu
    # dans l'aperçu : l'aperçu montre l'autre ; sur la page : la page passe à l'autre
    corps = js.split("export function basculerVers")[1].split("\n}")[0]
    assert "if (dansApercu) { ouvrirApercu({ page, param }); return; }" in corps and "location.hash" in corps


def test_basculer_la_page_garde_l_apercu_ouvert():
    """Kothor, 18/12 : l'aperçu ouvert reste quand la page bascule ; tout autre changement de page le ferme."""
    app, js = lire("App.svelte"), lire("apercu.svelte.js")
    assert "untrack(() => pageChangee())" in app
    corps = js.split("export function basculerVers")[1].split("\n}")[0]
    assert "garderPour = apercu.pile.length ? adresse : null;" in corps
    change = js.split("export function pageChangee")[1].split("\n}")[0]
    assert "location.hash === garderPour" in change and "if (!garder) fermerApercu(true);" in change
