"""Barre de gauche : « Tout déplier » / « Tout replier » sous « Page aléatoire », fixés avec lui (Kothor, 15/12).
Même fonctionnement que « Tout cocher » / « Tout décocher » : chacun disparaît quand il n'a rien à faire."""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"
APP = (SRC / "App.svelte").read_text(encoding="utf-8")


def test_boutons_dans_la_partie_fixe_sous_page_aleatoire():
    tete = APP[APP.index('<div class="tete-barre"'):APP.index("<nav>")]
    assert tete.index('class="au-hasard"') < tete.index('class="plis"')
    assert ">Tout déplier</button>" in tete and ">Tout replier</button>" in tete
    assert tete.index('class="plis"') < tete.index("{#if choixHasard}")  # juste sous le bouton, avant le menu


def test_chaque_bouton_disparait_quand_il_ne_sert_a_rien():
    plis = APP[APP.index('<p class="plis">'):]
    plis = plis[:plis.index("</p>")]
    assert '{#if plis.some((c) => !ouverts[c])}<button class="lien" onclick={() => plier(true)}>Tout déplier' in plis
    assert '{#if plis.some((c) => ouverts[c])}<button class="lien" onclick={() => plier(false)}>Tout replier' in plis


def test_tous_les_niveaux_et_les_univers():
    calcul = APP[APP.index("let plis = $derived.by("):]
    calcul = calcul[:calcul.index("function plier")]
    assert "t.enfants.forEach(parcourir)" in calcul  # sous-modèles à toute profondeur
    assert "...arbre.ordinaires, ...arbre.speciaux" in calcul and '"*univers"' in calcul
