"""Tags ↔ modèles (Kothor, 16/12) : un tag sur un modèle est seulement obligatoire et se règle sur la page du
modèle (donné d'office à ses fiches et sous-modèles) ; la page d'un tag règle les tags qu'il « entraîne » (sens
unique, ↔ si aussi en retour) et montre en lecture ceux qui l'entraînent et les modèles qui l'ont obligatoire."""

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


def test_un_tag_sur_un_modele_est_seulement_obligatoire(base):
    e = ed.Edition(ouvrir(base), "Kothor")
    for regle in ("interdit", "facultatif"):
        with pytest.raises(ed.ErreurEdition, match="seulement obligatoire"):
            e.regler_tags_modele("Faction", {"cadre:Récit": regle})
    e.regler_tags_modele("Faction", {"cadre:Récit": "obligatoire"})
    assert tags.tag_id(e.cx, "cadre:Récit") in tags.obligatoires(e.cx, "type:Faction")


def test_page_modele_montre_ses_tags_et_d_ou_ils_viennent(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("cadre", "Datation")
    e.regler_tag("cadre:Histoire", {"cadre:Datation": "obligatoire"})  # Histoire entraîne Datation
    cx.commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    m = client.get("/api/modeles/Événement ponctuel").json()
    par_nom = {t["libelle"]: t for t in m["tags"]}
    assert par_nom["Histoire"]["herite_de"] == "Événement" and not par_nom["Histoire"]["propre"]
    assert par_nom["Datation"]["entraine_par"] == "Histoire"
    assert par_nom["Histoire"]["chemin"] == "Cadre"
    assert next(t for t in client.get("/api/modeles/Événement").json()["tags"] if t["libelle"] == "Histoire")["propre"]


def test_enregistrer_le_modele_pose_et_retire_un_tag(base):
    cx = ouvrir(base)
    recit = tags.tag_id(cx, "cadre:Récit")
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/enregistrer", json={"tags": {recit: "obligatoire"}})
    assert r.status_code == 200, r.text
    assert [t["libelle"] for t in r.json()["tags"]] == ["Récit"]
    assert recit in tags.obligatoires(ouvrir(base), "type:Faction")
    r = client.post("/api/modeles/Faction/enregistrer", json={"tags": {recit: None}})
    assert r.status_code == 200, r.text
    assert r.json()["tags"] == []
    # « interdit » refusé, tout ou rien
    r = client.post("/api/modeles/Faction/enregistrer", json={"tags": {recit: "interdit"}})
    assert r.status_code == 400 and "seulement obligatoire" in r.text


def test_page_tag_entraine_entraine_par_et_modeles(base):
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
    assert {x["libelle"]: x["double"] for x in t["entraine"]} == {"Chronologie": True, "Datation": False}
    assert [(x["libelle"], x["double"]) for x in t["entraine_par"]] == [("Chronologie", True)]
    assert [m["type"] for m in t["obligatoire_dans"]] == ["Événement"] and t["obligatoire_dans"][0]["fiches"] > 0
    # retirer un tag entraîné depuis la page du tag
    d = tags.tag_id(cx, "cadre:Datation")
    t = client.post("/api/tag/enregistrer", params={"id": h}, json={"tags": {d: None}}).json()
    assert [x["libelle"] for x in t["entraine"]] == ["Chronologie"]


def test_interface():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    js = (SRC / "modeles.js").read_text(encoding="utf-8")
    # page Modèle : lignes de tags dans Obligatoires, anciennes lignes par axe masquées, pastille de nature
    assert "lignesTags" in modele and "ancienAxe" in modele and "natureLigne(p)" in modele
    assert "+ Ajouter une propriété ou un tag" in modele
    assert "corps.tags = attente.tags" in js
    # page Tag : « Entraîne » modifiable, ajout en haut du bloc ; le reste en lecture, sans blocs
    assert "Entraîne" in tag and "Entraîné par" in tag and "Modèles qui l'ont obligatoire" in tag
    assert "BlocsRegles" not in tag
    assert tag.index("+ Ajouter un tag entraîné") < tag.index("{#each entraine as e")
