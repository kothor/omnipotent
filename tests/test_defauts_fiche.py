"""Écarts au modèle montrés dans la fiche (demandé par Kothor) : une fiche en défaut dit elle-même ce qu'elle ne
respecte pas dans le modèle de son type (propriété obligatoire absente, interdite présente, plus que « au plus N »,
moins que « au moins N »), avec le modèle qui pose la règle (héritage compris)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees, modeles
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PANIPO = "9615309b-bd73-5e21-ba81-f7e88e2d148d"      # personnage : 1 naissance, 1 mort, 3 cultures
NAISSANCE = "12b32f4c-f777-5389-a3f7-0780017c8922"   # « Naissance de Panipo » (Événement)


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _messages(cx, objet):
    return [(d["propriete"], d["regle"], d["message"], d["modele_libelle"]) for d in modeles.defauts_fiche(cx, objet)]


def test_sans_regle_aucun_ecart(cx):
    assert modeles.defauts_fiche(cx, PANIPO) == []
    assert ed.fiche(cx, PANIPO)["defauts"] == []


def test_obligatoire_interdit_et_au_plus(cx):
    e = ed.Edition(cx, "Kothor")
    e.limiter("Personnage", {"Personnages:Culture": 2})
    e.regler_liens("Personnage", {"Personnages:Naissance": "interdit", "axe:sorte": "obligatoire"})
    assert _messages(cx, PANIPO) == [
        ("Personnages:Culture", "trop", "« Culture » : au plus 2, la fiche en a 3", "Personnage"),
        ("Personnages:Naissance", "interdit", "« Naissance » : interdit, la fiche en a 1", "Personnage"),
        ("axe:sorte", "obligatoire", "« Sorte » : obligatoire, la fiche n'en a pas", "Personnage"),
    ]
    d = ed.fiche(cx, PANIPO)["defauts"][0]
    assert (d["nombre"], d["borne"], d["modele"]) == (3, 2, "Personnage")


def test_au_moins(cx):
    ed.Edition(cx, "Kothor").limiter("Personnage", minimums={"Personnages:Culture": 4})
    assert _messages(cx, PANIPO) == [
        ("Personnages:Culture", "trop_peu", "« Culture » : au moins 4, la fiche en a 3", "Personnage")]


def test_regle_heritee_nomme_le_modele_qui_la_pose(cx):
    # « Naissance de Panipo » est un Événement ponctuel : la règle posée sur Événement (affiché « Histoire ») vaut
    ed.Edition(cx, "Kothor").regler_liens("Événement", {"axe:categories-notion": "obligatoire"})
    assert ed.fiche(cx, NAISSANCE)["type"] != "Événement"
    (d,) = modeles.defauts_fiche(cx, NAISSANCE)
    assert (d["regle"], d["modele"], d["modele_libelle"]) == ("obligatoire", "Événement", "Histoire")


def test_respectee_plus_d_ecart(cx):
    e = ed.Edition(cx, "Kothor")
    e.limiter("Personnage", {"Personnages:Culture": 3})
    e.regler_liens("Personnage", {"Personnages:Naissance": "obligatoire"})
    assert modeles.defauts_fiche(cx, PANIPO) == []


def test_api_et_ligne_de_commande(cx, tmp_path):
    ed.Edition(cx, "Kothor").regler_liens("Personnage", {"axe:sorte": "obligatoire"})
    texte = ed.fiche_en_texte(ed.fiche(cx, PANIPO))
    assert "## Écarts au modèle\n- « Sorte » : obligatoire, la fiche n'en a pas (modèle « Personnage »)" in texte
    dossier = tmp_path / "donnees"
    donnees.ecrire(cx, dossier)
    base = tmp_path / "base.sqlite"
    donnees.lire(dossier, base).close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.get(f"/api/objets/{PANIPO}").json()
    assert [d["propriete"] for d in r["defauts"]] == ["axe:sorte"]


def test_la_fiche_affiche_les_ecarts():
    page = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "f.defauts" in page and "ecarts-modele" in page and '"#/modele/"' in page
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".ecarts-modele" in css and "var(--erreur)" in css.split(".ecarts-modele", 1)[1]
    assert "#fff" not in css.split(".ecarts-modele", 1)[1].lower()  # thème sombre/beige : pas de blanc
