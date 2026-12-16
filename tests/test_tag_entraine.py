"""Page Tag : les tags qu'il « entraîne » (sens unique, ↔ si aussi en retour), modifiables (Kothor, 16/12)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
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


def test_entraine_sens_unique_ou_double(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("cadre", "Datation")
    e.creer_terme("cadre", "Chronologie")
    e.regler_tag("cadre:Histoire", {"cadre:Datation": "obligatoire", "cadre:Chronologie": "obligatoire"})
    e.regler_tag("cadre:Chronologie", {"cadre:Histoire": "obligatoire"})  # dans les deux sens
    cx.commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    h = tags.tag_id(cx, "cadre:Histoire")
    t = client.get("/api/tag", params={"id": h}).json()
    assert [(x["libelle"], x["double"]) for x in t["entraine"]] == [("Chronologie", True), ("Datation", False)]
    assert t["retour"] == [tags.tag_id(cx, "cadre:Chronologie")]  # pour dire « ↔ » avant d'enregistrer
    # ajouter puis retirer depuis la page du tag
    d, r = tags.tag_id(cx, "cadre:Datation"), tags.tag_id(cx, "cadre:Récit")
    t = client.post("/api/tag/enregistrer", params={"id": h}, json={"tags": {d: None, r: "obligatoire"}}).json()
    assert [x["libelle"] for x in t["entraine"]] == ["Chronologie", "Récit"]


def test_interface():
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    assert "Entraîne" in tag and "BlocsRegles" not in tag
    # « + Ajouter » en haut, au-dessus des pastilles ; même présentation que la bande « Tags » d'un modèle
    assert tag.index("+ Ajouter un tag entraîné") < tag.index("{#each chaines as c")
    assert '<section class="tags-modele">' in tag and "↔ dans les deux sens" in tag


def test_sens_montre_avant_d_enregistrer():
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    ajout = tag[tag.index("function chercherAjout"):]
    # le sens n'est précisé que s'il y a déjà un lien
    assert 'retour.has(x.id) ? "↔ dans les deux sens" : ""' in ajout and "déjà entraîné" in ajout and "raison:" in ajout
    assert "double: (t.retour ?? []).includes(c[0].id)" in tag
