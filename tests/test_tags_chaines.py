"""Entraînements de tags en chaîne (A entraîne B qui entraîne C…) : comptés de proche en proche, et montrés
collés les uns aux autres sur les pages Modèle et Tag, le premier vert (retirable), les suivants bleus (Kothor, 16/12)."""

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
    cx = _preparer(ouvrir(b))
    _cadre(cx)
    e = ed.Edition(cx, "Kothor")
    for nom in ("Datation", "Chronologie", "Calendrier civil", "Annexe"):
        e.creer_terme("cadre", nom)
    # Histoire → Datation → Chronologie → Calendrier civil → Datation (boucle) ; Histoire → Annexe
    e.regler_tag("cadre:Histoire", {"cadre:Datation": "obligatoire", "cadre:Annexe": "obligatoire"})
    e.regler_tag("cadre:Datation", {"cadre:Chronologie": "obligatoire"})
    e.regler_tag("cadre:Chronologie", {"cadre:Calendrier civil": "obligatoire"})
    e.regler_tag("cadre:Calendrier civil", {"cadre:Datation": "obligatoire"})
    cx.commit()
    cx.close()
    return b


def test_modele_chaine_dans_l_ordre(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    lignes = client.get("/api/modeles/Événement").json()["tags"]
    assert [(x["libelle"], x["entraine_par"], x["attache"]) for x in lignes] == [
        ("Histoire", None, False), ("Annexe", "Histoire", True), ("Datation", "Histoire", True),
        ("Chronologie", "Datation", True), ("Calendrier civil", "Chronologie", True)]
    assert lignes[0]["propre"]


def test_page_tag_suite_recursive_sans_boucle(base):
    cx = ouvrir(base)
    client = TestClient(creer_app(base, auteur="Kothor"))
    t = client.get("/api/tag", params={"id": tags.tag_id(cx, "cadre:Histoire")}).json()
    par = {e["libelle"]: e for e in t["entraine"]}
    assert par["Annexe"]["suite"] == []
    assert [(s["libelle"], s["par"]) for s in par["Datation"]["suite"]] == [
        ("Chronologie", "Datation"), ("Calendrier civil", "Chronologie")]


def test_fiche_du_modele_a_toute_la_chaine(base):
    cx = ouvrir(base)
    d = tags.du_modele(cx, cx.execute("SELECT objet_id FROM type WHERE code = 'Événement'").fetchone()[0])
    noms = {tags.nom_court(cx, k) for k, (r, _) in d.items() if r == "obligatoire"}
    assert {"Histoire", "Datation", "Chronologie", "Calendrier civil", "Annexe"} <= noms


def test_ecran_pastilles_collees():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert '<li class="chaine">' in modele and '<li class="chaine">' in tag
    assert "{#each e.suite" in tag and "class:propre={x.propre}" in modele
    assert ".tags-modele .chaine { display: flex; }" in css and "--tag-propre-fond" in css
    assert "border-top-left-radius: 0" in css and "border-top-right-radius: 0" in css
