"""Propriétés obligatoires montrées dans la fiche (demandé par Kothor) : une fiche montre par défaut toutes les
propriétés obligatoires du modèle de son type (héritage compris), même vides, avec une case « à remplir » qui
ouvre le mode Modifier sur cette propriété."""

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
PANIPO = "9615309b-bd73-5e21-ba81-f7e88e2d148d"      # personnage : 3 cultures, 2 événements, sans sorte
NAISSANCE = "12b32f4c-f777-5389-a3f7-0780017c8922"   # « Naissance de Panipo » (Événement ponctuel, champ début)


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _resume(cx, objet):
    return [(o["propriete"], o["nature"], o["code"], o["libelle"], o["nombre"], o["manque"])
            for o in modeles.obligatoires_fiche(cx, objet)]


def test_sans_regle_rien(cx):
    assert modeles.obligatoires_fiche(cx, PANIPO) == []
    assert ed.fiche(cx, PANIPO)["obligatoires"] == []


def test_toutes_les_obligatoires_remplies_ou_non(cx):
    ed.Edition(cx, "Kothor").regler_liens("Personnage", {
        "Personnages:Culture": "obligatoire", "axe:sorte": "obligatoire", "~Histoire:Personnages": "obligatoire",
        "Personnages:Espèce": "facultatif", "Personnages:Mort": "interdit"})
    assert _resume(cx, PANIPO) == [
        ("Personnages:Culture", "lien", "Personnages:Culture", "Culture", 3, False),
        ("axe:sorte", "axe", "sorte", "Sorte", 0, True),
        ("~Histoire:Personnages", "inverse", "Histoire:Personnages", "Événements", 2, False),
    ]


def test_champ_obligatoire_herite(cx):
    # la date, obligatoire pour la famille Événement (posée sur la racine, affichée « Histoire »), vaut pour un
    # Événement ponctuel ; une règle posée sur Événement aussi
    ed.Edition(cx, "Kothor").regler_liens("Événement", {"Histoire:Factions (événements)": "obligatoire"})
    assert [x for x in _resume(cx, NAISSANCE) if x[1] == "champ" or x[2].startswith("Histoire:Factions")] == [
        ("champ:début", "champ", "début", "début", 1, False),
        ("Histoire:Factions (événements)", "lien", "Histoire:Factions (événements)", "Factions", 0, True),
    ]
    o = modeles.obligatoires_fiche(cx, NAISSANCE)[0]
    assert (o["modele"], o["modele_libelle"], o["minimum"]) == ("Événement", "Histoire", 1)


def test_au_moins(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Personnage", {"Personnages:Culture": "obligatoire"})
    e.limiter("Personnage", minimums={"Personnages:Culture": 4})
    (o,) = modeles.obligatoires_fiche(cx, PANIPO)
    assert (o["nombre"], o["minimum"], o["manque"]) == (3, 4, True)


def test_api(cx, tmp_path):
    ed.Edition(cx, "Kothor").regler_liens("Personnage", {"axe:sorte": "obligatoire"})
    dossier = tmp_path / "donnees"
    donnees.ecrire(cx, dossier)
    base = tmp_path / "base.sqlite"
    donnees.lire(dossier, base).close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.get(f"/api/objets/{PANIPO}").json()
    assert [(o["propriete"], o["nombre"]) for o in r["obligatoires"]] == [("axe:sorte", 0)]


def test_la_fiche_montre_les_obligatoires_vides():
    page = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "f.obligatoires" in page and "à remplir" in page
    assert "champsManquants" in page and "liensManquants" in page  # lecture : champs et liens/classements
    assert 'id={"champ-" + c.code}' in page and "remplir(o)" in page  # la case ouvre le mode Modifier dessus
    css = (SRC / "style.css").read_text(encoding="utf-8")
    suite = css.split("button.lien.remplir", 1)[1]
    assert "#fff" not in suite.lower()  # thème sombre/beige : pas de blanc
