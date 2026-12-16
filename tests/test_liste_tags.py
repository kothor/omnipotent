"""Valeur « liste de tags » (Kothor, 16/12, PR 5) : ses choix sont des tags pris un par un, jamais deux tags qui
ne vont pas ensemble ; au moins / au plus par fiche ; la présence des autres tags se déduit des choix ; les modèles
sont en lecture sur les pages d'une valeur et d'un tag."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition import objets
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"
HISTOIRE, RECIT = "terme:cadre:Histoire", "terme:cadre:Récit"
GUERRE, MORT, AUTRE = "terme:sorte:Guerre", "terme:sorte:Mort", "terme:sorte:Autre"


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return b


def test_creer_une_liste_et_ses_choix(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.creer_valeur("Issue", "tags")
    e.regler_liste("Issue", ajouter=["sorte:Guerre", MORT], au_moins=1, au_plus=1)
    v = objets.valeur(cx, "Issue")
    assert v["type"] == "liste de tags"
    assert [t["libelle"] for t in v["liste"]["tags"]] == ["Guerre", "Mort"]
    assert (v["liste"]["au_moins"], v["liste"]["au_plus"]) == (1, 1)
    e.regler_liste("Issue", retirer=[MORT], au_plus=None)
    v = objets.valeur(cx, "Issue")["liste"]
    assert [t["id"] for t in v["tags"]] == [GUERRE] and v["au_plus"] is None
    # une valeur ordinaire n'est pas une liste ; un tag de liste ne se saisit pas comme un texte
    with pytest.raises(ed.ErreurEdition, match="pas une liste de tags"):
        e.regler_liste("début", ajouter=[GUERRE])


def test_jamais_deux_tags_incompatibles_dans_une_liste(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.creer_valeur("Cadre", "tags")
    e.regler_liste("Cadre", ajouter=[HISTOIRE])
    with pytest.raises(ed.ErreurEdition, match="ne va pas avec"):
        e.regler_liste("Cadre", ajouter=[RECIT])
    # par un tag exigé : Guerre exige Récit, qui exclut Histoire
    e.regler_tag(GUERRE, {RECIT: "obligatoire"})
    with pytest.raises(ed.ErreurEdition, match="exige"):
        e.regler_liste("Cadre", ajouter=[GUERRE])
    # la page de la liste grise les tags qu'on ne peut pas ajouter, avec la raison
    excl = objets.valeur(cx, "Cadre")["liste"]["exclusions"]
    assert RECIT in excl[HISTOIRE] and GUERRE in excl[HISTOIRE]


def test_pas_d_interdit_entre_deux_tags_d_une_meme_liste(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.creer_valeur("Issue", "tags")
    e.regler_liste("Issue", ajouter=[GUERRE, MORT])
    with pytest.raises(ed.ErreurEdition, match="liste « Issue »"):
        e.regler_tag(GUERRE, {MORT: "interdit"})
    assert [x["code"] for x in objets.tag(cx, GUERRE)["listes"]] == ["Issue"]


def test_bornes(base):
    e = ed.Edition(ouvrir(base), "Kothor")
    e.creer_valeur("Issue", "tags")
    with pytest.raises(ed.ErreurEdition, match="n'en a que 1"):
        e.regler_liste("Issue", ajouter=[GUERRE], au_moins=2)
    with pytest.raises(ed.ErreurEdition, match="au moins 2 mais au plus 1"):
        e.regler_liste("Issue", ajouter=[GUERRE, MORT], au_moins=2, au_plus=1)


def test_presence_deduite_des_choix(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.regler_tag(GUERRE, {HISTOIRE: "obligatoire"})
    e.regler_tag(MORT, {HISTOIRE: "obligatoire", AUTRE: "interdit"})
    e.creer_valeur("Issue", "tags")
    e.regler_liste("Issue", ajouter=[GUERRE, MORT], au_moins=1)
    p = {x["id"]: x for x in objets.valeur(cx, "Issue")["liste"]["presence"]}
    assert p[HISTOIRE]["regle"] == "obligatoire"   # exigé par les deux choix
    assert p[RECIT]["regle"] == "interdit"         # Histoire exclut Récit, pour les deux choix
    assert p[AUTRE]["regle"] == "facultatif" and "Mort" in p[AUTRE]["raison"]  # selon le choix
    # liste qui peut rester vide : rien n'est sûr
    e.regler_liste("Issue", au_moins=0)
    p = {x["id"]: x for x in objets.valeur(cx, "Issue")["liste"]["presence"]}
    assert p[HISTOIRE]["regle"] == "facultatif" and "peut rester vide" in p[HISTOIRE]["raison"]


def test_rangee_dans_les_catalogues(base, tmp_path):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.creer_valeur("Issue", "tags")
    e.regler_liste("Issue", ajouter=[MORT, GUERRE], au_moins=1, au_plus=1)
    dossier = tmp_path / "donnees"
    donnees.ecrire(cx, dossier)
    cx.close()
    donnees.lire(dossier, tmp_path / "relue.db")
    v = objets.valeur(ouvrir(tmp_path / "relue.db"), "Issue")["liste"]
    assert [t["id"] for t in v["tags"]] == [MORT, GUERRE] and (v["au_moins"], v["au_plus"]) == (1, 1)


def test_api_creer_et_regler(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/valeur/creer", json={"libelle": "Issue", "nature": "tags"})
    assert r.status_code == 200, r.text
    assert r.json()["liste"]["tags"] == []
    r = client.post("/api/valeur/liste", params={"code": "Issue"},
                    json={"tags": [GUERRE, MORT], "au_moins": 0, "au_plus": 1})
    assert r.status_code == 200, r.text
    assert [t["libelle"] for t in r.json()["liste"]["tags"]] == ["Guerre", "Mort"]
    r = client.post("/api/valeur/liste", params={"code": "Issue"}, json={"tags": [HISTOIRE, RECIT]})
    assert r.status_code == 400 and "ne va pas avec" in r.text


def test_interface_modeles_en_lecture_et_liste():
    valeur = (SRC / "Valeur.svelte").read_text(encoding="utf-8")
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    nouvel = (SRC / "NouvelObjet.svelte").read_text(encoding="utf-8")
    modeles_js = (SRC / "modeles.js").read_text(encoding="utf-8")
    assert "reglerListe" in valeur and "Présence" in valeur and "Ajouter un tag à la liste" in valeur
    assert "Se règle sur la page du modèle" in tag and "Ajouter un tag…" in tag
    # le bouton « + Nouvelle valeur » (barre du haut) propose le type « liste de tags »
    assert "TYPES_VALEUR" in nouvel and 'tags: "liste de tags"' in modeles_js
    # un seul jeu de blocs « Présence » : autres tags et modèles mélangés, comme sur la page d'un tag (Kothor, 16/12)
    assert valeur.count("<BlocsRegles") == 1 and 'titre="Présence"' in valeur and 'titre="Présence"' in tag
