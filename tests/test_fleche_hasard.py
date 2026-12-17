"""La petite flèche à droite de « Page aléatoire » (choisir les modèles du tirage) a le même dessin que le bouton
« Page aléatoire » : jamais orange, même quand on a limité les modèles (Kothor, 17/12)."""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def test_la_fleche_du_tirage_n_est_jamais_orange():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    bouton = app[app.index('<button class="choisir"'):]
    assert "class:actif" not in bouton[:bouton.index(">")]
    assert ".au-hasard .choisir.actif" not in (SRC / "style.css").read_text(encoding="utf-8")
