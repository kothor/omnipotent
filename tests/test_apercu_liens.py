"""Pages Modèle et Tag : les tags, les modèles (parents, modèles qui ont un tag) et les valeurs sont des liens, qui
ouvrent l'aperçu latéral (Kothor, 16/12)."""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_tags_cliquables_dans_les_chaines():
    chaine = lire("ChaineTags.svelte")
    assert '<a class="lien-tag" href={"#/tag/" + encodeURIComponent(x.id)}' in chaine


def test_page_tag_liens_vers_tags_et_modeles():
    tag = lire("Tag.svelte")
    lecture = tag[tag.index('<div class="lecture-tag">'):]
    assert "<a href={lien(e.id)}>{e.libelle}</a>" in lecture
    assert '<a href={"#/modele/" + encodeURIComponent(code)}>{code}</a>' in lecture


def test_page_modele_liens_vers_parents_et_valeurs():
    modele = lire("Modele.svelte")
    assert '<a href={"#/modele/" + encodeURIComponent(codes[i])}>{c}</a>' in modele
    assert '<a href={"#/valeur/" + encodeURIComponent(p.code)} draggable="false">{p.libelle}</a>' in modele


def test_lignes_lien_menent_au_modele_lie(tmp_path):
    from fastapi.testclient import TestClient

    from omnipotent import edition as ed
    from omnipotent.api import creer_app
    from omnipotent.base import ouvrir
    from tests.test_divergence import _preparer
    from tests.test_liste_objets import _cadre

    b = tmp_path / "o.db"
    cx = _cadre(_preparer(ouvrir(b)))
    e = ed.Edition(cx, "Kothor")
    f = e.creer("Faction", "Parti des essais")
    ev = e.creer("Événement", "Congrès des essais", champs={"début": "1920"})
    e.lier(ev, "Histoire:Factions (événements)", f)
    cx.commit()
    m = TestClient(creer_app(b, auteur="Kothor")).get("/api/modeles/Événement").json()
    lignes = {p["lien"]: p for p in m["liens"]}
    assert lignes["Histoire:Factions (événements)"]["vers"] == ["Faction"]
    assert "vers" not in next(p for p in m["liens"] if p["nature"] != "lien")
    modele = lire("Modele.svelte")
    # le nom de la ligne est lui-même le lien (orange), vers le modèle lié
    assert '{:else if p.vers?.length}<a href={"#/modele/" + encodeURIComponent(p.vers[0])}' in modele
    assert "→" not in modele[modele.index("{:else if p.vers?.length}"):][:300]
