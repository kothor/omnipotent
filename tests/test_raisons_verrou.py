"""Kothor, 16/12 : pourquoi une ligne ne bouge pas doit se lire en clair, pas seulement au survol."""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def test_raison_ecrite_sous_la_ligne_et_dans_le_bloc_refuse():
    blocs = (SRC / "BlocsRegles.svelte").read_text(encoding="utf-8")
    # sous le nom de chaque ligne bloquée (ou refusée dans un bloc), la raison en texte
    assert '<span class="raison-ligne">{raison(l)}</span>' in blocs and "l.refuse" in blocs
    # pendant un glisser, le bloc qui refuse la ligne dit pourquoi
    assert 'class="refus-bloc"' in blocs and "ne peut pas aller ici" in blocs
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".ligne-objet .raison-ligne" in css and ".bloc-regle .refus-bloc" in css


def test_regle_de_famille_dite_regle_fondamentale():
    # Kothor, 16/12 : « règle fondamentale de la famille X » au lieu de « imposé par la famille X : verrouillé »
    for f in ("BlocsRegles.svelte", "Modele.svelte"):
        texte = (SRC / f).read_text(encoding="utf-8")
        assert "Règle fondamentale de la famille" in texte and "Imposé par la famille" not in texte
