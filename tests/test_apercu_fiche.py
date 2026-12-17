"""Aperçu latéral depuis une fiche (Kothor, 17/12) : sur la page d'une fiche, un lien vers une autre fiche, un tag ou
un modèle ouvre l'aperçu à droite, comme sur les pages Modèle, Tag et Valeur ; le badge d'univers garde son effet
(choisir l'univers et ouvrir la liste)."""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_les_liens_d_une_fiche_ouvrent_l_apercu():
    js = lire("apercu.svelte.js")
    ligne = js.split("export const PAGES_EDITION")[1].split("\n")[0]
    assert '"objet"' in ligne


def test_le_badge_d_univers_garde_son_effet():
    js, fiche = lire("apercu.svelte.js"), lire("Fiche.svelte")
    assert '!a.hasAttribute("data-naviguer")' in js
    badge = fiche.split('<a class="badge univers"')[1].split("title=")[0]
    assert "data-naviguer" in badge and "choisirUnivers" in badge
