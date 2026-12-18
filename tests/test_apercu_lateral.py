"""Aperçu latéral (Kothor, 16/12) : dans les pages d'édition (modèle, tag), un lien ouvre la cible à droite
(modifiable depuis le 17/12) ; la page principale se rétrécit (pas de panneau par-dessus) ; pas d'« Ouvrir en grand » ; un lien dans
l'aperçu fait naviguer l'aperçu (← Retour) ; quitter la page principale ferme l'aperçu."""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_les_liens_des_pages_d_edition_ouvrent_l_apercu():
    app, js = lire("App.svelte"), lire("apercu.svelte.js")
    assert 'PAGES_EDITION = ["modele", "tag", "objet"]' in js
    assert "if (PAGES_EDITION.includes(route.page)) intercepter(e)" in app
    assert "e.preventDefault();\n  ouvrirApercu(cible);" in js
    for page in ("objet", "modele", "tag", "type"):
        assert f'"{page}"' in js.split("PAGES_APERCU")[1].split("\n")[0]


def test_a_cote_de_la_page_et_ferme_en_quittant():
    app, css, apercu = lire("App.svelte"), lire("style.css"), lire("Apercu.svelte")
    assert "<Apercu />" in app and "untrack(() => fermerApercu(true))" in app
    # une colonne de plus dans la grille : la page se rétrécit, rien n'est posé par-dessus
    assert ".cadre:has(> .apercu) { grid-template-columns: var(--barre) minmax(0, 1fr) var(--cote-apercu); }" in css
    assert "position: fixed" not in css.split(".apercu {")[1].split("}")[0]
    assert "Ouvrir en grand" not in apercu and "Retour" not in apercu  # ni l'un ni l'autre (Kothor, 16/12)
    # l'aperçu navigue dans l'aperçu
    assert '<div class="apercu-corps" onclick={intercepter}>' in apercu


def test_meme_mise_en_page():
    apercu, fiche = lire("Apercu.svelte"), lire("Fiche.svelte")
    for composant in ("<Fiche id={cible.param} apercu={true} />", "<Modele type={cible.param} apercu={true} />",
                      "<Tag id={cible.param} apercu={true} />"):
        assert composant in apercu
    assert "if (!apercu) ficheOuverte.type" in fiche  # une fiche en aperçu ne change pas la barre de gauche


def test_barre_enregistrer_en_bas_de_l_apercu():
    # Dans l'aperçu, la barre Enregistrer se colle en bas comme dans la page, au lieu de flotter par-dessus les
    # propriétés (Kothor, 18/12) : la frise est sous l'aperçu aussi, il ne faut plus la décaler de sa hauteur.
    css = lire("style.css")
    assert "var(--frise-hauteur" not in css.split(".barre-edition {")[1].split("}")[0]
    # pas de marge en bas du panneau qui défile : elle laisserait voir les lignes sous la barre collée
    regle = css.split("\n.apercu {")[1].split("}")[0]
    assert "padding: 0 18px;" in regle and "30px" not in regle
    assert ".apercu-corps { padding-bottom: 30px; }" in css


def test_barre_enregistrer_collee_en_bas_meme_tout_en_bas():
    # Tout en bas de la page, la barre reste collée au bas (Kothor, 18/12) : aucune marge sous elle, et dans la
    # fiche elle vient en dernier (une barre collante ne descend pas sous sa place dans la page).
    css, fiche = lire("style.css"), lire("Fiche.svelte")
    assert "main:has(.barre-edition), .apercu-corps:has(.barre-edition) { padding-bottom: 0; }" in css
    fin = fiche[fiche.index('<p class="discret identifiant">'):]
    assert '<div class="barre-edition">' in fin
    assert fiche.count('<div class="barre-edition">') == 1
