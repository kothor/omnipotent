"""Hauts de page communs et décalages corrigés (Kothor, 21/12) : même petite ligne grise au-dessus du titre (Fiche,
Modèle, Tag, Propriétés spéciales, Nouvelle fiche), titre de même taille, « Passer au… » à droite en taille normale ;
encart du modèle collé sous la barre du haut ; « en défaut » qui passe à la ligne au lieu de déborder ; barre du haut
toujours sur une ligne ; Propriétés spéciales sans marge en double."""

import re
from pathlib import Path

SRC = Path(__file__).parent.parent / "interface" / "src"


def _lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def _regle(css, selecteur):
    m = re.search(r"(?m)^" + re.escape(selecteur) + r" \{([^}]*)\}", css)
    assert m, selecteur
    return m.group(1)


def test_meme_ligne_grise_au_dessus_de_chaque_titre():
    # le modèle de la fiche se clique (Kothor, 21/12)
    assert '<p class="chemin-objet">Fiche · <a href={"#/modele/" + encodeURIComponent(f.type)}' in _lire("Fiche.svelte")
    modele = _lire("Modele.svelte")
    assert '<p class="chemin-objet">Modèle · {#each chemin' in modele
    assert '<h1 class="titre-modele">' in modele and '<h2 class="titre-modele">' not in modele
    assert 'class="discret chemin-objet">Tag</p>' in _lire("Tag.svelte")
    assert '<p class="chemin-objet">Liste fixée par l\'appli</p>' in _lire("Speciales.svelte")
    assert '<p class="chemin-objet">Fiches</p>' in _lire("Nouveau.svelte")
    css = _lire("style.css")
    assert "margin: 8px 0 0" in _regle(css, ".chemin-objet")
    assert ".detail-modele .titre-modele { margin: 0 0 4px; font-size: 1.6em; }" not in css


def test_le_type_n_est_plus_en_double_sur_la_fiche():
    # il est dans la ligne grise : plus de pastille « Personnage » à côté du titre
    assert '<span class="badge">{f.type_libelle ?? f.type}</span>' not in _lire("Fiche.svelte")


def test_bouton_passer_au_a_droite_en_taille_normale():
    css = _lire("style.css")
    assert "justify-content: space-between" in _regle(css, ".titre-bascule")
    assert "font-size: inherit" in _regle(css, ".titre-bascule .bascule")
    assert "max-width: none" in _regle(css, ".detail-objet")  # tag : bord droit comme fiche et modèle


def test_encart_du_modele_sous_la_barre_du_haut():
    regle = _regle(_lire("style.css"), "aside.encart-modele")
    assert "position: sticky" in regle and "top: calc(53px + 8px)" in regle


def test_en_defaut_passe_a_la_ligne_sans_deborder():
    css = _lire("style.css")
    assert "white-space: normal" in _regle(css, ".ligne-propriete.liste .alerte")
    assert "en\u00a0défaut\u00a0{ouverts[p.lien]" in _lire("Modele.svelte")


def test_barre_du_haut_sur_une_ligne():
    css = _lire("style.css")
    assert "flex-wrap: nowrap" in _regle(css, ".barre")
    assert "flex-wrap: wrap" in _regle(css, ".barre:has(.autres-onglets)")
    assert "min-width: 120px" in _regle(css, ".barre .recherche")
    assert 'placeholder="Chercher une fiche…"' in _lire("App.svelte")


def test_proprietes_speciales_alignees_sur_les_autres_pages():
    speciales = _lire("Speciales.svelte")
    assert ".speciales { padding" not in speciales
    assert "🔒" not in speciales  # la colonne « Imposée par » le dit déjà (Kothor, 21/12)
    app = _lire("App.svelte")
    assert 'disabled title="Fixées par l\'appli : on ne peut pas en créer">+ Nouvelle propriété</button>' in app
