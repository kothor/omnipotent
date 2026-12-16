"""Page d'accueil (demandé par Kothor) : « Derniers changements » (fiches changées récemment, et par qui : Kothor
sur le PC ou Claude depuis le cloud) et « Fiches ouvertes récemment »."""

import inspect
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


def _plans_sur_l_historique(cx, appel) -> list[tuple[str, str]]:
    """Les requêtes sur l'historique faites par ``appel``, avec le plan que SQLite choisit pour chacune."""
    requetes: list[str] = []
    cx.set_trace_callback(requetes.append)
    try:
        appel()
    finally:
        cx.set_trace_callback(None)
    plans = []
    for sql in requetes:
        if "FROM historique" in sql and "WHERE id=" not in sql:
            plan = " / ".join(r[3] for r in cx.execute("EXPLAIN QUERY PLAN " + sql))
            plans.append((sql, plan))
    return plans


@pytest.mark.parametrize("auteur", [None, "Kothor"])
def test_ne_relit_pas_tout_l_historique(cx, auteur):
    """Kothor (16/12) : la page était lente. L'historique garde la fiche entière avant/après chaque changement
    (des centaines de Mo) : l'accueil doit le lire du plus récent au plus ancien et s'arrêter tôt, sans tout relire
    pour le trier (« TEMP B-TREE ») ni passer par l'index des fiches (historique_ligne)."""
    ed.Edition(cx, "Kothor").modifier(PANIPO, ajout_note="Sur le PC.")
    plans = _plans_sur_l_historique(cx, lambda: ed.derniers_changements(cx, auteur=auteur))
    assert len(plans) == 2  # les changements, puis la liste des auteurs
    for sql, plan in plans:
        assert "TEMP B-TREE" not in plan and "historique_ligne" not in plan, (sql, plan)
    assert "COVERING INDEX historique_auteur" in plans[1][1]  # les auteurs : sans lire les photos des fiches


def test_index_des_auteurs_dans_la_base(cx):
    index = {n for (n,) in cx.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='historique'")}
    assert "historique_auteur" in index


def test_cent_derniers_changements_par_page():
    """Kothor (16/12) : l'accueil montre les 100 derniers changements (puis « Voir plus »)."""
    accueil = (SRC / "Accueil.svelte").read_text(encoding="utf-8")
    assert "const PAS = 100;" in accueil
    assert inspect.signature(ed.derniers_changements).parameters["limite"].default == 100
