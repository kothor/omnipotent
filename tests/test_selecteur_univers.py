"""Le sélecteur d'univers de la barre de gauche est retiré (choix de Kothor, 13/12) : on filtre par les
colonnes. Un ancien choix gardé dans le navigateur est oublié, pour ne pas filtrer sans qu'on le voie."""

from pathlib import Path

SRC = Path(__file__).parent.parent / "interface" / "src"


def test_plus_de_selecteur_d_univers_a_gauche():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "choix-univers" not in app and "Tous les univers" not in app


def test_ancien_choix_d_univers_oublie():
    js = (SRC / "univers.svelte.js").read_text(encoding="utf-8")
    assert 'localStorage.removeItem("omnipotent:univers")' in js
    assert "localStorage.setItem" not in js and "localStorage.getItem" not in js
