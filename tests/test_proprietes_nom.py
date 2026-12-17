"""« Valeurs » s'appelle « Propriétés » à l'écran (Kothor, 16-17/12) : le type affiché sur la page Modèle. (Le mode
« Propriétés » et sa page sont retirés : Kothor, 17/12.)"""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def _lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_type_de_la_propriete_sur_la_page_modele():
    assert 'title="Type de la propriété"' in _lire("Modele.svelte")
    assert 'title="Type de la valeur"' not in _lire("Modele.svelte")
