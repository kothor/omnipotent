"""L'article d'une fiche à l'écran (maquette acceptée par Kothor le 23/12) : en lecture, l'introduction puis les sujets,
certitude à droite du titre et raisonnement replié ; ajouter, déplacer et écrire les sujets en mode Modifier seulement."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
ARTICLE = ("Révolte d'essai, écrasée.\n\n## Les marins\nCertitude : Probable\n\nIls viennent du port.\n\n"
           "### Raisonnement\n\n- Une source.\n\n## À revoir\n\nUne date.")


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "test.db"
    cx = ouvrir(base)
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    e.creer("Événement", "Révolte d'essai", note=ARTICLE)
    e.creer("Événement", "Conte d'essai", note="Il était une fois.\n\nUn long texte sans titre.")
    e.creer_certitude("Probable", "il manque une confirmation")
    cx.commit()
    return TestClient(creer_app(base, auteur="Kothor"))


def _fiche(client, nom):
    o = client.get("/api/chercher", params={"q": nom}).json()[0]["id"]
    return client.get(f"/api/objets/{o}").json()


def _nouvelle(client, nom, note):
    r = client.post("/api/objets", json={"type": "Événement", "nom": nom, "note": note})
    assert r.status_code == 200, r.text
    return _fiche(client, nom)


def test_article_a_afficher(client):
    f = _fiche(client, "Révolte d'essai")
    a = f["article_affiche"]
    assert a["introduction"] == "Révolte d'essai, écrasée."
    assert [(s["titre"], s["certitude"], s["travail"]) for s in a["sujets"]] == [
        ("Les marins", "Probable", False), ("À revoir", None, True)]  # notes de travail : repliées
    assert f["certitudes"] == [{"nom": "Probable", "ordre": 1, "definition": "il manque une confirmation"}]
    assert _fiche(client, "Conte d'essai")["article_affiche"] is None  # pas encore en sujets : montrée comme avant


def test_enregistrer_l_article(client):
    f = _fiche(client, "Révolte d'essai")
    a = f["article"]
    a["sujets"].reverse()
    a["sujets"].append({"titre": "La répression", "certitude": None, "texte": "Personne n'est jugé.", "raisonnement": ""})
    a["sujets"].append({"titre": "", "certitude": None, "texte": "", "raisonnement": ""})  # vide : oublié
    r = client.post(f"/api/objets/{f['id']}/enregistrer", json={"article": a})
    assert r.status_code == 200, r.text
    assert _fiche(client, "Révolte d'essai")["note"] == (
        "Révolte d'essai, écrasée.\n\n## À revoir\n\nUne date.\n\n## Les marins\nCertitude : Probable\n\n"
        "Ils viennent du port.\n\n### Raisonnement\n\n- Une source.\n\n## La répression\n\nPersonne n'est jugé.")


def test_sujet_sans_titre_refuse(client):
    f = _fiche(client, "Révolte d'essai")
    f["article"]["sujets"].append({"titre": " ", "certitude": None, "texte": "Perdu ?", "raisonnement": ""})
    r = client.post(f"/api/objets/{f['id']}/enregistrer", json={"article": f["article"]})
    assert r.status_code == 400 and "titre" in r.text
    assert _fiche(client, "Révolte d'essai")["note"] == ARTICLE


MELEE = ("Pays d'essai.\n\n# Références\n\nUne date.\n\n## Le port\nCertitude : Probable\n\nLe port ferme.\n\n"
         "### Raisonnement\n\n- Une source.\n\n## La grève\n\nElle dure un mois.")


def test_titre_plus_haut_devant_les_sujets(client):
    """« # Références » puis des sujets « ## » : chacun est un sujet, rien n'est caché dans le raisonnement du premier."""
    f = _nouvelle(client, "Pays d'essai", MELEE)
    assert [(s["titre"], s["raisonnement"]) for s in f["article_affiche"]["sujets"]] == [
        ("Références", ""), ("Le port", "- Une source."), ("La grève", "")]
    f["article"]["sujets"][2]["texte"] = "Elle dure deux mois."
    client.post(f"/api/objets/{f['id']}/enregistrer", json={"article": f["article"]})
    assert _fiche(client, "Pays d'essai")["note"] == MELEE.replace("un mois", "deux mois")  # titres au même niveau


@pytest.mark.parametrize(("texte", "affiche"), [("", True), ("Un texte sans titre.\n\n", False)])
def test_raisonnement_sans_sujet(client, texte, affiche):
    """Un raisonnement juste après l'introduction reste un raisonnement, à l'écran et à l'enregistrement."""
    note = f"Naissance d'essai.\n\n{texte}### Raisonnement\n\n- Une seule source."
    f = _nouvelle(client, "Naissance d'essai", note)
    assert bool(f["article_affiche"]) is affiche
    assert [(s["titre"], s["raisonnement"]) for s in f["article"]["sujets"]] == [("", "- Une seule source.")]
    f["article"]["introduction"] = "Naissance changée."
    r = client.post(f"/api/objets/{f['id']}/enregistrer", json={"article": f["article"]})
    assert r.status_code == 200, r.text
    assert _fiche(client, "Naissance d'essai")["note"] == note.replace("Naissance d'essai", "Naissance changée")


def test_ancienne_note_modifiee_sans_perte(client):
    f = _fiche(client, "Conte d'essai")
    f["article"]["introduction"] = "Il était deux fois."
    client.post(f"/api/objets/{f['id']}/enregistrer", json={"article": f["article"]})
    assert _fiche(client, "Conte d'essai")["note"] == "Il était deux fois.\n\nUn long texte sans titre."


def test_ecran_lecture_et_modifier():
    lire = lambda nom: (SRC / nom).read_text(encoding="utf-8")
    lecture, saisie, fiche = lire("Article.svelte"), lire("ArticleSaisie.svelte"), lire("Fiche.svelte")
    assert "<button" not in lecture and "<textarea" not in lecture  # rien ne se change en lecture
    assert '<details class="raisonnement">' in lecture
    for x in ("+ Ajouter un sujet", "Supprimer le sujet", "Monter", "Descendre", "Certitude", "Raisonnement"):
        assert x in saisie, x
    assert saisie.index("<legend>Article</legend>") < saisie.index("+ Ajouter un sujet") < saisie.index("{#each article.sujets")
    assert "onclick={ajouter} disabled={enCours}" in saisie  # un seul nouveau sujet à la fois (Kothor, 27/12)
    assert "f.article_affiche && !edition" in fiche and "<ArticleSaisie" in fiche
