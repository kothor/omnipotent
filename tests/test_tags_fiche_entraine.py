"""Un tag posé à la main sur une fiche entraîne aussi ses tags, de proche en proche, comme celui d'un modèle
(Kothor, 16/12 : Nestor Makhno classé Catastrophe doit recevoir Régional si Catastrophe entraîne Régional)."""

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import tags
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    cx = _preparer(ouvrir(b))
    _cadre(cx)
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("cadre", "Datation")
    e.creer_terme("cadre", "Chronologie")
    e.regler_tag("cadre:Récit", {"cadre:Datation": "obligatoire"})  # Récit → Datation → Chronologie
    e.regler_tag("cadre:Datation", {"cadre:Chronologie": "obligatoire"})
    e.creer("Faction", "Parti des essais", classements=["cadre:Récit"])
    cx.commit()
    cx.close()
    return b


def test_compte_sur_la_page_du_tag(base):
    cx = ouvrir(base)
    client = TestClient(creer_app(base, auteur="Kothor"))
    n = client.get("/api/tag", params={"id": tags.tag_id(cx, "cadre:Récit")}).json()["fiches"]
    assert n >= 1  # dont « Parti des essais », classée Récit à la main
    for ref in ("cadre:Datation", "cadre:Chronologie"):
        assert client.get("/api/tag", params={"id": tags.tag_id(cx, ref)}).json()["fiches"] == n


def test_qui_entrainent(base):
    cx = ouvrir(base)
    ids = {tags.tag_id(cx, r) for r in ("cadre:Récit", "cadre:Datation", "cadre:Chronologie")}
    assert tags.qui_entrainent(cx, tags.tag_id(cx, "cadre:Chronologie")) == ids


def test_filtre_classe_en_masse(base):
    cx = ouvrir(base)
    cond, params = tags.sql_a_le_tag(cx, "o", tags.tag_id(cx, "cadre:Chronologie"))
    ids = {i for (i,) in cx.execute(f"SELECT o.id FROM objet o WHERE {cond}", params)}
    assert ed.resoudre(cx, "Parti des essais") in ids


def test_tags_de_la_fiche_en_chaine(base):
    """La fiche montre ses tags comme la page d'un modèle (Kothor, 16/12) : Récit posé ici, puis Datation et
    Chronologie entraînés, collés derrière lui ; ils ne sont plus répétés dans « Liens et classements »."""
    cx = ouvrir(base)
    client = TestClient(creer_app(base, auteur="Kothor"))
    f = client.get(f"/api/objets/{ed.resoudre(cx, 'Parti des essais')}").json()
    recit = next(i for i, x in enumerate(f["tags"]) if x["libelle"] == "Récit")
    suite = f["tags"][recit:recit + 3]
    assert [(x["libelle"], x["niveau"], x["propre"]) for x in suite] == [
        ("Récit", 0, True), ("Datation", 1, False), ("Chronologie", 2, False)]
    assert suite[1]["entraine_par"] == "Récit"


def test_page_fiche_montre_les_chaines():
    from pathlib import Path
    src = (Path(__file__).parent.parent / "interface/src/Fiche.svelte").read_text(encoding="utf-8")
    assert "<ChaineTags" in src and "lecture" in src
