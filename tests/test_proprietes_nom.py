"""« Valeurs » s'appelle « Propriétés » à l'écran (Kothor, 16-17/12) : la liste déroulante, la page d'accueil du
mode, la page d'une propriété, le type affiché sur la page Modèle et le message d'erreur. Rien d'autre ne change
(adresses #/valeur/…, API /api/valeur)."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def _lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def _textes_visibles(source):
    """Le texte affiché d'un composant : son balisage, sans script, commentaires ni expressions."""
    sans_script = re.sub(r"<script>.*?</script>", "", source, flags=re.DOTALL)
    sans_commentaires = re.sub(r"<!--.*?-->", "", sans_script, flags=re.DOTALL)
    texte = re.sub(r"\{[^{}]*\}", " ", sans_commentaires)  # expressions Svelte (noms de variables, adresses)
    texte = re.sub(r"<[^>]*>", " ", texte)
    return texte


def test_le_mode_s_appelle_proprietes():
    choix = _lire("ChoixObjet.svelte")
    assert '["valeurs", "Propriétés"]' in choix
    assert "Les propriétés (champs des modèles)" in choix


def test_page_d_une_propriete_et_accueil_du_mode():
    page = _textes_visibles(_lire("Valeur.svelte"))
    assert "Propriété" in page and "ont cette propriété" in page
    assert not re.search(r"\b[Vv]aleurs?\b", page)
    app = _lire("App.svelte")
    assert "<h1>Propriétés</h1>" in app and "<h1>Valeurs</h1>" not in app
    assert "Choisir une propriété à gauche" in app


def test_type_de_la_propriete_sur_la_page_modele():
    assert 'title="Type de la propriété"' in _lire("Modele.svelte")
    assert 'title="Type de la valeur"' not in _lire("Modele.svelte")


def test_message_d_une_propriete_inconnue(tmp_path):
    base = tmp_path / "o.db"
    _preparer(ouvrir(base)).close()
    r = TestClient(creer_app(base, auteur="Kothor")).get("/api/valeur", params={"code": "inconnue"})
    assert r.status_code == 404 and "propriété inconnue" in r.text
