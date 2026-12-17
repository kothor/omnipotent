"""Barre de gauche et aperçu de droite : largeur réglable en glissant leur bord, comme la hauteur de la frise
(Kothor, 17/12) ; largeur gardée dans le navigateur ; double-clic : largeur d'origine ; bornée à la fenêtre."""

from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_un_bord_a_glisser_pour_la_barre_et_pour_l_apercu():
    app = lire("App.svelte")
    assert 'import BordLargeur from "./BordLargeur.svelte"' in app
    barre = app[app.index('<BordLargeur variable="--largeur-barre"'):]
    assert 'cle="omnipotent:largeur-barre" cote="gauche"' in barre[:200]
    # le bord de l'aperçu n'existe que quand l'aperçu est ouvert
    apercu = app[app.index("{#if apercu.pile.length > 0}\n    <BordLargeur"):]
    assert 'variable="--largeur-apercu" cle="omnipotent:largeur-apercu" cote="droite"' in apercu[:200]


def test_meme_geste_que_la_frise():
    bord = lire("BordLargeur.svelte")
    assert 'role="separator" aria-orientation="vertical"' in bord
    assert "onpointerdown={tirer} onpointermove={bouger} onpointerup={lacher}" in bord
    assert "setPointerCapture" in bord
    assert "localStorage.setItem(cle" in bord and "ondblclick={parDefaut}" in bord  # gardée ; double-clic
    assert 'cote === "gauche" ? ecart : -ecart' in bord  # l'aperçu s'élargit vers la gauche
    css = lire("style.css")
    regle = css[css.index(".bord-largeur {"):]
    assert "cursor: ew-resize" in regle[: regle.index("}")]
    # même trait au survol que le bord de la frise
    assert ".bord-largeur:hover { background: var(--accent); opacity: .5; }" in css
    assert ".frise-bord:hover { background: var(--accent); opacity: .5; }" in css


def test_largeurs_lues_par_la_grille_et_bornees_a_la_fenetre():
    css = lire("style.css")
    assert ":root { --largeur-barre: 250px; --largeur-apercu: 540px; }" in css
    assert "--barre: clamp(160px, var(--largeur-barre), 30vw)" in css
    # la page du milieu garde au moins 480 px, en glissant comme à l'ouverture
    assert "--cote-apercu: clamp(320px, var(--largeur-apercu), min(55vw, 100vw - var(--barre) - 480px))" in css
    bord = lire("BordLargeur.svelte")
    assert "const RESTE = 480;" in bord and "plafond: Math.max(l, l + page - RESTE)" in bord
    assert "grid-template-columns: var(--barre) 1fr;" in css
    assert "linear-gradient(to right, var(--panneau) var(--barre), transparent var(--barre))" in css
    assert css.count("250px") == 1  # plus aucune largeur de barre en dur, hors la valeur d'origine
    app = lire("App.svelte")
    assert "min={160} max={0.3}" in app and "min={320} max={0.55}" in app  # mêmes bornes en glissant


def test_l_encart_passe_au_dessus_du_texte_quand_la_page_est_etroite():
    # page du milieu ou aperçu rétrécis : l'encart (300 px, à droite) ne déborde plus à gauche (Kothor, 17/12)
    css = lire("style.css")
    assert ".principal-zone, .apercu { container-type: inline-size; }" in css
    assert "@container (max-width: 700px) { aside.encart { float: none; width: auto; margin: 8px 0; } }" in css
