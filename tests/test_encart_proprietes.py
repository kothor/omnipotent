"""L'encart ne montre que des propriétés (Kothor, 20/12, PR 7 du chantier « tout devient propriété ») : les tags
(Sorte, Forme) en sortent (ils sont sur la ligne « Tags » de la fiche), l'univers est toujours en tête, à part ; un
encart recopié de son parent redevient hérité (conversion des liens)."""

import json
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser
from tests.test_organisation import _concepts

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PANIPO = "Talike Panipo"  # personnage de l'échantillon (inventé)


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _encart(cx, code):
    return json.loads(cx.execute("SELECT encart FROM type WHERE code = ?", (code,)).fetchone()[0] or "null")


def test_l_univers_est_toujours_en_tete_et_les_tags_n_y_sont_plus(cx):
    _concepts(cx)
    organiser(cx, CONFIG)
    ed.Edition(cx, "Kothor").modifier(PANIPO, classer=["univers:Univers réels"])
    f = ed.fiche(cx, ed.resoudre(cx, PANIPO))
    assert f["encart"][0]["libelle"] == "Univers" and f["encart"][0]["cache"] == {"sorte": "univers"}
    assert [e["libelle"] for e in f["encart"]].count("Univers") == 1
    # le modèle Faction a encore « Forme » (tag) dans son encart d'avant : il n'est plus montré
    assert "forme-faction" in json.dumps(_encart(cx, "Faction"))
    lignes = modeles.modele(cx, "Faction")["encart"]["lignes"]
    assert not [x for x in lignes if x["cle"].startswith("axe:")]


def test_un_tag_ou_l_univers_ne_se_coche_pas(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="toujours en tête"):
        e.regler_encart("Personnage", ["axe:univers"])
    with pytest.raises(ed.ErreurEdition, match="tag"):
        e.regler_encart("Événement", ["axe:sorte"])


def test_la_conversion_range_les_encarts(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_encart("Période", [x["cle"] for x in modeles.modele(cx, "Événement")["encart"]["lignes"]])
    cx.execute("UPDATE type SET encart = ? WHERE code = 'Période'",  # une copie d'avant, avec Sorte et Univers
               (cx.execute("SELECT encart FROM type WHERE code = 'Événement'").fetchone()[0],))
    b = e.convertir_liens(appliquer=True)
    assert "Événement" in b["encarts_nettoyes"] and "Faction" in b["encarts_nettoyes"]
    assert b["encarts_herites"] == ["Période"] and _encart(cx, "Période") is None
    assert not [x for x in _encart(cx, "Événement") if "axe" in x or x.get("sorte") == "univers"]
    assert modeles.modele(cx, "Période")["encart"]["herite_de"] == "Événement"
    b = e.convertir_liens()  # relancer ne refait rien
    assert b["encarts_nettoyes"] == [] and b["encarts_herites"] == []


def test_ecran():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert 'class="discret encart-univers"' in page and "toujours en tête de l'encart des fiches" in page
    assert "const horsEncart = (p) =>" in page and "horsEncart(p) ||" in page
