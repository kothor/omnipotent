"""Page Tag : « Entraîné par » et les modèles qui l'ont obligatoire, en lecture ; couleurs des tags hérités (orange)
et entraînés (bleu) sur les pages Modèle et Tag (Kothor, 16/12)."""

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


def test_entraine_par_et_modeles(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("cadre", "Datation")
    e.creer_terme("cadre", "Chronologie")
    e.regler_tag("cadre:Histoire", {"cadre:Datation": "obligatoire"})
    e.regler_tag("cadre:Chronologie", {"cadre:Datation": "obligatoire"})
    e.regler_tag("cadre:Datation", {"cadre:Chronologie": "obligatoire"})  # Chronologie ↔ Datation
    cx.commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    t = client.get("/api/tag", params={"id": tags.tag_id(cx, "cadre:Datation")}).json()
    assert [(x["libelle"], x["double"]) for x in t["entraine_par"]] == [("Chronologie", True), ("Histoire", False)]
    h = client.get("/api/tag", params={"id": tags.tag_id(cx, "cadre:Histoire")}).json()
    assert h["obligatoire_dans"] == ["Événement"]


def test_couleurs_et_lecture():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert "<ChaineTags" in modele
    chaine = (SRC / "ChaineTags.svelte").read_text(encoding="utf-8")
    assert "<ChaineTags" in tag and "class:propre=" in chaine and "class:entraine=" in chaine
    assert "--tag-herite-fond" in css and "--tag-entraine-fond" in css
    lecture = tag[tag.index('<div class="lecture-tag">'):]
    assert "Entraîné par" in lecture and "Modèles qui l'ont obligatoire" in lecture
    assert "<button" not in lecture[:lecture.index("barre-edition")] and "<li" not in lecture[:lecture.index("barre-edition")]
