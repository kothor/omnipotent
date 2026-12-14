"""Page d'accueil (demandé par Kothor) : « Derniers changements » (fiches changées récemment, et par qui : Kothor
sur le PC ou Claude depuis le cloud) et « Fiches ouvertes récemment »."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PANIPO = "9615309b-bd73-5e21-ba81-f7e88e2d148d"      # personnage de l'échantillon
NAISSANCE = "12b32f4c-f777-5389-a3f7-0780017c8922"   # « Naissance de Panipo »


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _ids(r):
    return [(c["id"], c["auteur"]) for c in r["changements"]]


def test_l_import_seul_ne_montre_rien(cx):
    r = ed.derniers_changements(cx)
    assert r["changements"] == [] and r["auteurs"] == [] and r["suite"] is False


def test_une_ligne_par_fiche_la_plus_recente_d_abord_avec_l_auteur(cx):
    kothor, claude = ed.Edition(cx, "Kothor"), ed.Edition(cx, "Claude")
    kothor.modifier(PANIPO, ajout_note="Premier ajout.")
    claude.modifier(NAISSANCE, ajout_note="Ajout du cloud.")
    kothor.modifier(PANIPO, ajout_note="Deuxième ajout.")
    r = ed.derniers_changements(cx)
    assert _ids(r) == [(PANIPO, "Kothor"), (NAISSANCE, "Claude")]
    p = r["changements"][0]
    assert p["nombre"] == 2 and p["resume"] == "note modifiée" and p["existe"] and not p["supprimee"]
    assert p["nom"] == ed.nom_principal(cx, PANIPO) and p["type"] == "Personnage" and p["le"].endswith("Z")
    assert r["changements"][1]["type"].startswith("Histoire")  # le modèle tel que l'appli l'affiche
    assert r["auteurs"] == ["Claude", "Kothor"]


def test_filtre_par_auteur_et_limite(cx):
    kothor, claude = ed.Edition(cx, "Kothor"), ed.Edition(cx, "Claude")
    kothor.modifier(PANIPO, ajout_note="Sur le PC.")
    claude.modifier(NAISSANCE, ajout_note="Dans le cloud.")
    claude.modifier(PANIPO, ajout_note="Dans le cloud aussi.")
    assert _ids(ed.derniers_changements(cx, auteur="Kothor")) == [(PANIPO, "Kothor")]
    assert _ids(ed.derniers_changements(cx, auteur="Claude")) == [(PANIPO, "Claude"), (NAISSANCE, "Claude")]
    un = ed.derniers_changements(cx, limite=1)
    assert _ids(un) == [(PANIPO, "Claude")] and un["suite"] is True


def test_fiche_mise_a_la_corbeille(cx):
    ed.Edition(cx, "Kothor").supprimer(NAISSANCE)
    # (les liens calculés d'autres fiches, Panipo ici, changent aussi : elles ont leur propre ligne)
    (c,) = [c for c in ed.derniers_changements(cx)["changements"] if c["id"] == NAISSANCE]
    assert c["supprimee"] and c["resume"] == "mise à la corbeille"


def test_apercus_des_fiches_ouvertes(cx):
    ed.Edition(cx, "Kothor").supprimer(NAISSANCE)
    r = ed.apercus(cx, [NAISSANCE, "inconnue", PANIPO])
    assert [(a["id"], a["supprimee"]) for a in r] == [(NAISSANCE, True), (PANIPO, False)]
    assert r[1]["type"] == "Personnage" and r[1]["nom"] == ed.nom_principal(cx, PANIPO)


def test_api(cx, tmp_path):
    ed.Edition(cx, "Claude").modifier(PANIPO, ajout_note="Depuis le cloud.")
    dossier = tmp_path / "donnees"
    donnees.ecrire(cx, dossier)
    base = tmp_path / "base.sqlite"
    donnees.lire(dossier, base).close()  # l'historique (auteur, date) passe par les données partagées
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.get("/api/derniers-changements", params={"limite": 5}).json()
    assert _ids(r) == [(PANIPO, "Claude")]
    assert client.get("/api/derniers-changements", params={"auteur": "Kothor"}).json()["changements"] == []
    a = client.post("/api/apercus", json={"ids": [PANIPO, "inconnue"]}).json()
    assert [x["id"] for x in a] == [PANIPO]


def test_l_interface_affiche_l_accueil():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "<Accueil" in app
    accueil = (SRC / "Accueil.svelte").read_text(encoding="utf-8")
    assert "api.derniersChangements" in accueil and "api.apercus" in accueil
    assert "Derniers changements" in accueil and "Fiches ouvertes récemment" in accueil
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "noterOuverture(" in fiche  # chaque fiche ouverte est retenue
    recentes = (SRC / "recentes.js").read_text(encoding="utf-8")
    assert "localStorage" in recentes
    css = (SRC / "style.css").read_text(encoding="utf-8").split("Page d'accueil", 1)[1]
    assert ".accueil" in css and "var(--accent)" in css and "#" not in css.replace(".", "")  # aucune couleur en dur
