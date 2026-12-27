"""Écran des citations (maquette acceptée par Kothor le 22/12) : en lecture, les numéros des sources, les sources dans
l'ordre d'apparition et les désaccords ; dans le mode Modifier SEULEMENT (Kothor, 22/12) : « + Citer » sur une
propriété et sur un passage sélectionné de la note, panneau « Citer » à droite, ✎ ✕, « retenir celle-ci », le tout
écrit par « Enregistrer »."""

from pathlib import Path

SRC = Path(__file__).parent.parent / "interface" / "src"


def _lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_panneau_citer():
    s = _lire("Citer.svelte")
    for champ in ("Identifiant", "Citation originale", "Citation traduite", "Commentaire", "Sens",
                  "Valeur que donne la source", "joindre un fichier", "Rien n'est écrit avant « Enregistrer »"):
        assert champ in s, champ
    assert "api.chercherSources(t)" in s and "\"Source\"" not in s  # le modèle des sources : connu du serveur seul
    assert "api.citer(" not in s and "api.changerCitation(" not in s  # rien d'écrit depuis le panneau


def test_sources_numerotees_modifiables():
    s = _lire("SourcesFiche.svelte")
    assert "dans l'ordre où elles apparaissent" in s
    assert "pastille-fiabilite" in s and "✎" in s and "✕" in s and "À ajouter" in s
    assert "{#if edition && c.rang != null}" in s  # outils en mode Modifier seulement
    assert "api." not in s and "confirm(" not in s


def test_fiche_citer_partout():
    s = _lire("Fiche.svelte")
    assert "+ Citer le passage sélectionné" in s and "onselection={selectionNote}" in s  # l'article du mode Modifier
    assert _lire("ArticleSaisie.svelte").count("onselect={onselection}") == 3  # introduction, texte, raisonnement
    assert 'class="renvoi"' in s and "sources en désaccord" in s and "retenir celle-ci" in s
    assert "{@render citations({ libelle: e.libelle" in s  # numéros aussi dans l'encart
    assert "{#if edition}<button type=\"button\" class=\"lien citer-propriete\"" in s
    assert "{#if citer && edition}" in s and "await appliquerCitations()" in s  # écrit par « Enregistrer »
    assert "<SourcesFiche" in s and "<Citer" in s


def test_api_js():
    s = _lire("api.js")
    for appel in ("citables:", "citer:", "changerCitation:"):
        assert appel in s


def test_citation_ajoutee_visible_avant_enregistrer():
    """Kothor 22/12 : une citation ajoutée en mode Modifier se voit tout de suite
    à côté de la propriété ou du passage cité, pas seulement en bas de la fiche."""
    fiche = _lire("Fiche.svelte")
    assert "aCiterSur(p)" in fiche
    assert "passage-a-citer" in fiche
    assert "{#snippet citationAjoutee(op)}" in fiche


def test_citation_pas_encore_enregistree_se_change():
    """Kothor 22/12 : ✎ aussi sur une citation ajoutée mais pas encore enregistrée (pastille, « À ajouter »)."""
    fiche, sources, citer = _lire("Fiche.svelte"), _lire("SourcesFiche.svelte"), _lire("Citer.svelte")
    assert "changerBrouillon(op)" in fiche and "brouillon={citer.brouillon}" in fiche
    assert "onchanger(op)" in sources
    assert "brouillon = null" in citer and "b.commentaire" in citer


def test_autre_valeur_contredit_ou_nuance():
    """Kothor 22/12 : une source qui donne une autre valeur peut la nuancer, pas seulement la contredire ; pas
    d'autre valeur pour une fiche liée (le serveur la refuse)."""
    citer = _lire("Citer.svelte")
    assert 's === "confirme" && !!valeurCitee.trim()' in citer and "sensVoulu()" in citer
    assert "!estLien" in citer


def test_plus_de_source_pour_toute_la_fiche():
    """Kothor 22/12 : une source se cite seulement sur un passage ou une propriété ; les sources d'une fiche sont
    celles de ses citations (plus de « Source de ces changements » ni de « Citer … pour toute la fiche »)."""
    fiche, sources = _lire("Fiche.svelte"), _lire("SourcesFiche.svelte")
    assert "Source de ces changements" not in fiche and "form.source" not in fiche
    assert "pour toute la fiche" not in sources


def test_meme_facon_de_changer_avant_et_apres_enregistrer():
    """Kothor 22/12 : en mode Modifier, une citation enregistrée et une citation à ajouter ont la même pastille sous
    leur propriété ou passage, avec ✎ et ✕ ; une citation enregistrée peut changer de source (retirée et remplacée)."""
    fiche, citer = _lire("Fiche.svelte"), _lire("Citer.svelte")
    assert "{#snippet citationEnregistree(c, cible)}" in fiche and "{#snippet citationAjoutee(op)}" in fiche
    assert fiche.count('class="pastille-citation') == 2
    assert "op.remplace" in fiche and "remplace: citation" in citer


def test_camps_affiches():
    """Maquette acceptée par Kothor (22/12) : sous une propriété appuyée par 2 sources ou plus, « N camps » (vert) ou
    « 1 seul camp » (orange) ; dans les Sources, d'où parle chaque source."""
    s = _lire("Fiche.svelte")
    assert "pastille-camps" in s and '"1 seul camp"' in s and 'r.camps + " camps"' in s and "r.sources >= 2" in s
    assert ".pastille-camps.meme-camp" in _lire("style.css")
    t = _lire("SourcesFiche.svelte")
    assert '" · camp : "' in t and '" · non située"' in t
