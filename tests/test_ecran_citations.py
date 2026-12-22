"""Écran des citations (maquette acceptée par Kothor le 22/12) : « + Citer » au survol d'une propriété (liste et
encart) et sur un passage sélectionné de la note, panneau « Citer » à droite, sources numérotées dans l'ordre
d'apparition avec ✎ ✕ et la fiabilité, sources en désaccord avec « retenir celle-ci »."""

from pathlib import Path

SRC = Path(__file__).parent.parent / "interface" / "src"


def _lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_panneau_citer():
    s = _lire("Citer.svelte")
    for champ in ("Identifiant", "Citation originale", "Citation traduite", "Commentaire", "Sens",
                  "Valeur que donne la source", "joindre un fichier", "api.citer(", "api.changerCitation("):
        assert champ in s, champ
    assert 'api.chercher(t, "Source")' in s  # la source se cherche parmi les sources


def test_sources_numerotees_modifiables():
    s = _lire("SourcesFiche.svelte")
    assert "dans l'ordre où elles apparaissent" in s
    assert "pastille-fiabilite" in s and "✎" in s and "✕" in s and "Retirer ?" in s
    assert "confirm(" not in s  # pas de fenêtre du navigateur (standardisation, 21/12)


def test_fiche_citer_partout():
    s = _lire("Fiche.svelte")
    assert "+ Citer ce passage" in s and "onmouseup={selectionNote}" in s
    assert 'class="renvoi"' in s and "sources en désaccord" in s and "retenir celle-ci" in s
    assert "{@render citations({ libelle: e.libelle" in s  # aussi dans l'encart
    assert "<SourcesFiche" in s and "<Citer" in s


def test_api_js():
    s = _lire("api.js")
    for appel in ("citables:", "citer:", "changerCitation:"):
        assert appel in s
