"""Cartes de tags (pages Modèle et Tag) : un tag qu'un ajout entraînera, montré d'avance, ne doit pas porter la
classe « apercu », qui est celle du panneau de droite (largeur nulle, barre de défilement) : la carte était écrasée
à quelques pixels de large dans l'aperçu (Kothor, 18/12)."""

import re
from pathlib import Path

SRC = Path(__file__).parent.parent / "interface" / "src"


def test_la_classe_du_panneau_apercu_n_est_portee_que_par_le_panneau():
    for f in SRC.glob("*.svelte"):
        texte = f.read_text(encoding="utf-8")
        if f.name != "Apercu.svelte":
            assert "class:apercu=" not in texte, f.name
            assert not re.search(r'class="[^"]*\bapercu\b(?!-)', texte), f.name


def test_tag_montre_d_avance_garde_son_style():
    chaine = (SRC / "ChaineTags.svelte").read_text(encoding="utf-8")
    style = (SRC / "style.css").read_text(encoding="utf-8")
    assert "class:prevu={x.apercu}" in chaine
    assert ".tags-modele .tag-modele.prevu { opacity: 0.7; }" in style
    assert ".tag-modele.apercu" not in style


def test_une_longue_chaine_passe_a_la_ligne_sans_deborder():
    # 5 tags entraînés en chaîne dans l'aperçu : la rangée débordait (barre de défilement), pastilles écrasées
    style = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".tags-modele .chaine { display: flex; flex-wrap: wrap;" in style
    assert ".tags-modele .chaine > .tag-modele { flex: none; max-width: 100%; }" in style
