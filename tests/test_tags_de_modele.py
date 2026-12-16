"""Chaque modèle a son propre tag, du même nom (Kothor, 16/12) : rouge sur lui, orange (hérité) chez ses héritiers,
donné d'office à leurs fiches, et réservé à eux (on ne le pose ni sur un autre modèle, ni à la main sur une fiche)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import tags
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).parent.parent / "interface/src"


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    cx = _preparer(ouvrir(b))
    _cadre(cx)
    e = ed.Edition(cx, "Kothor")
    e.creer_tags_de_modeles()
    e.creer_modele("Parti des tests", "Faction")  # créé après : reçoit son tag tout seul
    e.creer("Parti des tests", "Parti des essais")
    cx.commit()
    cx.close()
    return b


def test_chaque_modele_a_son_tag(base):
    cx = ouvrir(base)
    a_un_tag = set(tags.tags_de_modeles(cx))
    assert {t for (t,) in cx.execute("SELECT objet_id FROM type")} == a_un_tag
    assert ed.Edition(cx, "Kothor").creer_tags_de_modeles() == []  # rien de plus la deuxième fois


def test_rouge_sur_lui_orange_chez_ses_heritiers(base):
    cx = ouvrir(base)
    client = TestClient(creer_app(base, auteur="Kothor"))
    lignes = {x["libelle"]: x for x in client.get("/api/modeles/Parti des tests").json()["tags"]}
    assert lignes["Parti des tests"]["modele"] and not lignes["Parti des tests"]["propre"]
    assert lignes["Faction"]["herite_de"] == "Faction" and not lignes["Faction"]["modele"]
    faction = {x["libelle"]: x for x in client.get("/api/modeles/Faction").json()["tags"]}
    assert faction["Faction"]["modele"] and "Parti des tests" not in faction
    # la fiche l'a d'office : comptée dans le tag du parent, montrée « du modèle »
    cond, params = tags.sql_a_le_tag(cx, "o", tags.tags_de_modeles(cx)["type:Faction"])
    ids = {i for (i,) in cx.execute(f"SELECT o.id FROM objet o WHERE {cond}", params)}
    assert ed.resoudre(cx, "Parti des essais") in ids


def test_reserve_a_son_modele(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="tag du modèle"):
        e.regler_tags_modele("Personnage", {"modele:Faction": "obligatoire"})
    with pytest.raises(ed.ErreurEdition, match="tag du modèle"):
        e.regler_tag("cadre:Récit", {"modele:Faction": "obligatoire"})
    with pytest.raises(ed.ErreurEdition, match="tag de modèle"):
        e.modifier(ed.resoudre(cx, "Parti des essais"), classer=["modele:Faction"])


def test_interface():
    chaine = (SRC / "ChaineTags.svelte").read_text(encoding="utf-8")
    assert "class:du-modele={x.modele}" in chaine
    assert "--tag-modele-fond" in (SRC / "style.css").read_text(encoding="utf-8")
    js = (SRC / "modeles.js").read_text(encoding="utf-8")
    assert "modele: !!p?.modele" in js and "|| x.modele)" in js
    for page in ("Modele.svelte", "Tag.svelte"):  # pas proposé dans « + Ajouter un tag »
        assert "tousTags.filter((x) => !x.modele" in (SRC / page).read_text(encoding="utf-8")
