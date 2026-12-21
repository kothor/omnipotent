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


def test_l_apercu_est_modifiable():
    """Kothor, 17/12 : dans l'aperçu, on fait les mêmes actions que sur la page (retirer un tag, enregistrer…)."""
    css, apercu = lire("style.css"), lire("Apercu.svelte")
    bloc = css.split("/* Aperçu latéral")[1]
    assert "pointer-events: none" not in bloc  # boutons et champs actifs
    assert ".apercu-corps :is(.barre-edition" not in css  # barre d'enregistrement visible
    assert "(lecture)" not in apercu
    # la liste des tags (pour « + Ajouter un tag ») se charge aussi dans l'aperçu
    for nom in ("Modele.svelte", "Tag.svelte"):
        assert "if (!apercu) api.tags()" not in lire(nom)


def test_changements_pas_enregistres_dans_l_apercu():
    js, modele, route = lire("apercu.svelte.js"), lire("Modele.svelte"), lire("route.svelte.js")
    # changer ou fermer l'aperçu demande d'abord, comme quitter la page
    assert "if (!peutPartir()) return;" in js and "!sansDemander && !peutPartir()" in js
    assert "apercu ? garderApercu(demander)" in modele
    # la page et l'aperçu gardent chacun leurs changements (plus une seule garde qui écrase l'autre)
    assert "const gardes = new Set();" in route


def test_deux_fiches_en_modification_a_la_fois():
    fiche = lire("Fiche.svelte")
    assert 'document.querySelector(apercu ? ".apercu-corps" : "main")' in fiche
    assert 'cadre()?.querySelector(".univers-saisie input")' in fiche
    assert "document.getElementById(" not in fiche
