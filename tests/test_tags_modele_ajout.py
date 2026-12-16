"""Page Modèle : ajouter ou retirer un tag (seulement obligatoire), enregistré avec le reste (Kothor, 16/12)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import tags
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return b


def test_enregistrer_le_modele_pose_et_retire_un_tag(base):
    recit = tags.tag_id(ouvrir(base), "cadre:Récit")
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/enregistrer", json={"tags": {recit: "obligatoire"}})
    assert r.status_code == 200, r.text
    assert [t["libelle"] for t in r.json()["tags"]] == ["Récit"]
    assert recit in tags.obligatoires(ouvrir(base), "type:Faction")
    r = client.post("/api/modeles/Faction/enregistrer", json={"tags": {recit: None}})
    assert r.status_code == 200, r.text
    assert r.json()["tags"] == []


def test_interdit_refuse_et_rien_n_est_garde(base):
    recit = tags.tag_id(ouvrir(base), "cadre:Récit")
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/enregistrer", json={"tags": {recit: "interdit"}})
    assert r.status_code == 400 and "seulement obligatoire" in r.text
    assert tags.du_modele(ouvrir(base), "type:Faction") == {}


def test_interface():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    js = (SRC / "modeles.js").read_text(encoding="utf-8")
    bande = modele[modele.index('<section class="tags-modele">'):]
    bande = bande[:bande.index("</section>")]
    # ajout en haut de la bande (même champ que pour ajouter un lien), × seulement sur un tag réglé ici
    assert bande.index("<Recherche ") < bande.index("{#each chaines")
    chaine = (SRC / "ChaineTags.svelte").read_text(encoding="utf-8")
    assert "x.propre && !lecture}<button class=\"lien retirer-tag\"" in chaine and "reglerTag(x.id, null)" in bande
    assert "corps.tags = attente.tags" in js and "export function noterTag" in js
