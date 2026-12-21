"""Le nom d'un tag dans sa pastille est un lien orange, comme tous les liens (Kothor, 16/12)."""

from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "interface" / "src" / "style.css").read_text(encoding="utf-8")


def test_nom_du_tag_garde_la_couleur_des_liens():
    # sauf la case Type de la page Modèle : pastilles neutres, toutes pareilles (maquette validée par Kothor, 21/12)
    regles = [ligne for ligne in CSS.splitlines() if ".lien-tag" in ligne and ".type-ligne" not in ligne]
    assert regles and not any("color" in ligne for ligne in regles)
