"""Copie du texte d'une source (Kothor 22/12, maquette acceptée) : le texte de la page gardé sur la source, avec le
lien, la date de chargement et la version (Wikipédia) ; on y sélectionne la citation. Chargée à la demande, gardée
par « Enregistrer » ; recharger remplace la copie (l'ancienne reste dans l'historique)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import textes_sources
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
WIKI = "https://fr.wikipedia.org/wiki/Trait%C3%A9_d%27essai"
EXTRAIT = "Intro.\n\n== Histoire ==\nSigné à Bassein en 1802.\n\n=== Suites ===\nRompu en 1803."


def faux_wikipedia(revid):
    def telecharger(url):
        assert "fr.wikipedia.org/w/api.php" in url and "revisions" in url
        return json.dumps({"query": {"pages": [{"title": "Traité d'essai", "extract": EXTRAIT,
                                                "revisions": [{"revid": revid}]}]}}).encode(), "application/json"
    return telecharger


def test_charger_wikipedia_sections_et_version():
    c = textes_sources.charger(WIKI, faux_wikipedia(42))
    assert c["version"] == "42" and c["titre"] == "Traité d'essai" and c["lien"] == WIKI and c["chargee_le"]
    assert "## Histoire\n\nSigné à Bassein en 1802." in c["texte"] and "### Suites" in c["texte"]
    lu = textes_sources.lire(textes_sources.ecrire(c["texte"], c["lien"], c["chargee_le"], c["version"], c["titre"]))
    assert (lu["texte"].strip(), lu["version"], lu["lien"]) == (c["texte"], "42", WIKI)


def test_charger_une_page_html_sans_menus_ni_scripts():
    html = ("<html><head><title>Le traité</title><script>var x=1;</script></head><body><nav>Accueil Menu</nav>"
            "<h1>Le traité</h1><p>Signé   à <b>Bassein</b>.</p><h2>Suites</h2><p>Rompu.</p><footer>©</footer>"
            "</body></html>").encode()
    c = textes_sources.charger("https://exemple.org/t", lambda u: (html, "text/html; charset=utf-8"))
    assert c["titre"] == "Le traité" and c["version"] is None
    assert c["texte"] == "## Le traité\n\nSigné à Bassein.\n\n## Suites\n\nRompu."
    with pytest.raises(textes_sources.ErreurCopie, match="PDF"):
        textes_sources.charger("https://exemple.org/t.pdf", lambda u: (b"%PDF-1.4", "application/pdf"))


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "test.db"
    cx = ouvrir(base)
    importer(cx, Export(ICI / "echantillon"))
    cx.commit()
    c = TestClient(creer_app(base, auteur="Kothor"))
    c.app.state.telecharger = faux_wikipedia(42)
    return c


def test_lire_garder_puis_recharger_la_copie(client):
    r = client.get("/api/sources/copie", params={"adresse": WIKI}).json()
    assert r == {"source": None, "adresse": WIKI, "copie": None}
    lue = client.post("/api/sources/copie/lire", json={"adresse": WIKI}).json()  # lue, pas écrite
    assert client.get("/api/sources/copie", params={"adresse": WIKI}).json()["copie"] is None
    s = client.post("/api/sources/copie", json={"source": WIKI, **lue}).json()["source"]  # « Enregistrer »
    r = client.get("/api/sources/copie", params={"source": s}).json()
    assert (r["adresse"], r["copie"]["version"], r["copie"]["sorte"]) == (WIKI, "42", "copie")
    assert client.get("/api/sources/copie", params={"adresse": WIKI.replace("fr.", "fr.m.")}).json()["source"] == s

    client.app.state.telecharger = faux_wikipedia(43)
    lue = client.post("/api/sources/copie/lire", json={"adresse": WIKI}).json()
    client.post("/api/sources/copie", json={"source": s, **lue})
    assert client.get("/api/sources/copie", params={"source": s}).json()["copie"]["version"] == "43"
    fiche = client.get(f"/api/objets/{s}").json()
    assert [x["legende"] for x in fiche["fichiers"]] == [textes_sources.LEGENDE]  # une seule copie jointe
    histo = client.get(f"/api/objets/{s}/historique").json()
    assert len(histo) >= 3  # création, première copie, copie rechargée


def test_page_illisible_dit_pourquoi(client):
    def refus(url):
        raise textes_sources.ErreurCopie("page illisible (403)")
    client.app.state.telecharger = refus
    r = client.post("/api/sources/copie/lire", json={"adresse": "https://exemple.org/x"})
    assert r.status_code == 400 and "403" in r.json()["detail"]


def test_source_fichier_texte_ou_pdf(client):
    r = client.post("/api/sources/fichier", params={"nom": "traite.txt"}, content=b"## Article 1\n\nPaix.")
    assert r.status_code == 200, r.text
    c = client.get("/api/sources/copie", params={"source": r.json()["id"]}).json()["copie"]
    assert (c["sorte"], c["texte"]) == ("fichier", "## Article 1\n\nPaix.")
    assert client.post("/api/sources/fichier", params={"nom": "traite.pdf"}, content=b"%PDF-1.4 x").status_code == 200
    assert client.post("/api/sources/fichier", params={"nom": "faux.pdf"}, content=b"pas un pdf").status_code == 400


def test_ecran_copie_de_la_source():
    citer = (SRC / "Citer.svelte").read_text(encoding="utf-8")
    copie = (SRC / "CopieSource.svelte").read_text(encoding="utf-8")
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "<CopieSource" in citer and "api.lirePage(adresse)" in citer and "api.garderCopie" not in citer
    assert '"§ " + section' in citer  # la section remplit « Identifiant »
    assert "Recharger" in copie and "Chargée le" in copie and "version" in copie
    assert "api.garderCopie(op.copie)" in fiche  # gardée par « Enregistrer »
