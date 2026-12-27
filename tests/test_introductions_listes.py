"""L'introduction d'une fiche sous son nom, en entier, dans les listes et la recherche (Kothor, 23 et 27/12) ;
un bouton les cache ou les montre."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import vues
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx(tmp_path):
    cx = ouvrir(tmp_path / "test.db")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    e.creer("Événement", "Révolte d'essai", note="Révolte du **port**[^1], menée par [Ana](x.md).\n\n## Les marins\n\nSuite.")
    e.creer("Événement", "Rien d'essai", note="## Les marins\n\nPas d'introduction.")
    return cx


def test_dans_les_listes(cx):
    lignes = {x["nom"]: x["introduction"] for x in vues.tableau(cx, "Événement", recherche="d'essai")["lignes"]}
    assert lignes == {"Révolte d'essai": "Révolte du port, menée par Ana.", "Rien d'essai": ""}


def test_dans_la_recherche(cx):
    trouvees = {x["nom"]: x.get("introduction") for x in ed.chercher(cx, "d'essai")}
    assert trouvees["Révolte d'essai"] == "Révolte du port, menée par Ana." and trouvees["Rien d'essai"] is None


@pytest.mark.parametrize(("note", "attendu"), [
    ("Il couvre 30 km² en 1802².", "Il couvre 30 km² en 1802."),
    ("Créé pour <être un ennemi>, en <br/>secret.", "Créé pour <être un ennemi>, en secret."),
    ("Le code_interne reste.", "Le code_interne reste."),
    ("\n\n" + "a" * 5000 + "\nSuite.", "a" * 5000),
    (None, ""),
])
def test_texte_simple(note, attendu):
    from omnipotent.sujets import introduction_nue
    assert introduction_nue(note) == attendu


def test_entieres_avec_un_bouton():
    lire = lambda nom: (SRC / nom).read_text(encoding="utf-8")
    for nom in ("Liste.svelte", "App.svelte"):
        assert "introductions.montrees && " in lire(nom) and "<BoutonIntroductions />" in lire(nom), nom
    css = lire("style.css").split(".introduction {")[1].split("}")[0]
    assert "nowrap" not in css and "ellipsis" not in css
    for x in ("Cacher les introductions", "Montrer les introductions"):
        assert x in lire("BoutonIntroductions.svelte"), x
