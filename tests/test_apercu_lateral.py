"""Aperçu latéral (Kothor, 16/12) : dans les pages d'édition (modèle, tag, valeur), un lien ouvre la cible à droite,
en lecture ; la page principale se rétrécit (pas de panneau par-dessus) ; pas d'« Ouvrir en grand » ; un lien dans
l'aperçu fait naviguer l'aperçu (← Retour) ; quitter la page principale ferme l'aperçu."""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_les_liens_des_pages_d_edition_ouvrent_l_apercu():
    app, js = lire("App.svelte"), lire("apercu.svelte.js")
    assert 'PAGES_EDITION = ["modele", "tag", "valeur"]' in js
    assert "if (PAGES_EDITION.includes(route.page)) intercepter(e)" in app
    assert "e.preventDefault();\n  ouvrirApercu(cible);" in js
    for page in ("objet", "modele", "tag", "valeur", "type"):
        assert f'"{page}"' in js.split("PAGES_APERCU")[1].split("\n")[0]


def test_a_cote_de_la_page_et_ferme_en_quittant():
    app, css, apercu = lire("App.svelte"), lire("style.css"), lire("Apercu.svelte")
    assert "<Apercu />" in app and "untrack(fermerApercu)" in app
    # une colonne de plus dans la grille : la page se rétrécit, rien n'est posé par-dessus
    assert ".cadre:has(> .apercu) { grid-template-columns: 250px minmax(0, 1fr) var(--largeur-apercu); }" in css
    assert "position: fixed" not in css.split(".apercu {")[1].split("}")[0]
    assert "Ouvrir en grand" not in apercu and "← Retour" in apercu and "retourApercu" in apercu
    # l'aperçu navigue dans l'aperçu
    assert '<div class="apercu-corps" onclick={intercepter}>' in apercu


def test_lecture_seule_et_meme_mise_en_page():
    apercu, css, fiche = lire("Apercu.svelte"), lire("style.css"), lire("Fiche.svelte")
    for composant in ("<Fiche id={cible.param} apercu={true} />", "<Modele type={cible.param} />",
                      "<Tag id={cible.param} />", "<Valeur code={cible.param} />"):
        assert composant in apercu
    assert ".apercu-corps :is(input, select, textarea, button, [draggable=\"true\"]) { pointer-events: none; }" in css
    assert ".apercu-corps :is(.barre-edition, .ajout-propriete, .ajout-tag, .retirer-regle" in css
    assert "if (!apercu) ficheOuverte.type" in fiche  # une fiche en aperçu ne change pas la barre de gauche


def test_la_page_modele_a_des_liens_vers_ses_tags_et_valeurs():
    modele = lire("Modele.svelte")
    assert '<a href={"#/tag/" + encodeURIComponent(x.id)}>' in modele
    assert '<a href={"#/valeur/" + encodeURIComponent(p.code)} draggable="false">' in modele
