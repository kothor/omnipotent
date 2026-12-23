"""« charger-sources » (Kothor, 23/12) : les textes de plusieurs sources chargés d'un coup, avec ce que les pages disent
d'elles-mêmes, prêts pour un lot ; et le lot complète ses sources et retire les citations devenues inutiles."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import charger_sources, textes_sources
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.lot import appliquer_lot
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
PAGE = """<html><head><title>Brève | Un site</title><meta property="og:title" content="La grève d'essai">
<meta name="citation_author" content="Essai, Jeanne"><meta name="DC.creator" content="Paul Inconnu">
<meta property="article:modified_time" content="2020-01-01"><meta property="article:published_time" content="1938-04-02T10:00">
<meta property="article:author" content="https://exemple.org/jeanne"></head>
<body><svg><title>Logo</title></svg><p>La grève commence le 3 mai 1901.</p><p>Elle finit en juin.</p></body></html>"""
URL, AUTRE = "https://exemple.org/greve.htm", "https://exemple.org/autre/12"


def _site(pages):
    def telecharger(url):
        if url.endswith("/robots.txt") and url not in pages:
            raise textes_sources.ErreurCopie("page illisible (404)", code=404)
        x = pages[url].pop(0) if isinstance(pages[url], list) else pages[url]
        if isinstance(x, Exception):
            raise x
        return x if isinstance(x, tuple) else (x.encode(), "text/html; charset=utf-8")
    return telecharger


def _sources(dossier):
    return json.loads((dossier / "sources.json").read_text(encoding="utf-8"))


def test_ce_que_la_page_dit_d_elle_meme():
    c = textes_sources.charger(URL, _site({URL: PAGE}))
    assert (c["titre"], c["auteurs"], c["parution"]) == ("La grève d'essai", ["Jeanne Essai", "Paul Inconnu"], "1938-04-02")
    c = textes_sources.charger(URL, _site({URL: "<html><head><title>Seul</title></head><body><p>Texte.</p><svg>"
                                                "<title>Logo</title></svg></body></html>"}))
    assert c["titre"] == "Seul" and "auteurs" not in c and "parution" not in c


def test_numeros_de_note_et_de_paragraphe_hors_des_phrases():
    page = """<html><body><p><span class="n">13</span>Autour de 70 000 morts<a href="#note37">37</a>. Voir <a href="#t2">le tableau 2</a>
    et <a href="https://exemple.org">12</a>.</p><p><b>3</b> morts.</p>
    <p><a href="#appel37">37</a> Selon un historien.</p></body></html>"""
    assert textes_sources.charger(URL, _site({URL: page}))["texte"].split("\n\n") == [
        "Autour de 70 000 morts. Voir le tableau 2 et 12.", "3 morts.", "37 Selon un historien."]


def test_vieilles_pages_accentuees():
    page = "<html><body><p>La vérité</p></body></html>".encode("cp1252")
    assert textes_sources.charger(URL, lambda u: (page, "text/html"))["texte"] == "La vérité"


def test_liste_une_erreur_n_arrete_pas_les_autres(tmp_path):
    long = "<p>" + "Une phrase assez longue. " * 60 + "</p>"
    site = _site({URL: PAGE, AUTRE: long, "https://exemple.org/non": textes_sources.ErreurCopie("page illisible (404)")})
    lignes = charger_sources.charger_liste([URL, "https://exemple.org/non", AUTRE, URL], tmp_path, site, lambda s: None)
    assert [("erreur" in r, r.get("court")) for r in lignes] == [(False, True), (True, None), (False, False)]
    s = _sources(tmp_path)
    assert s["greve"] == {"nom": "La grève d'essai", "auteurs": ["Jeanne Essai", "Paul Inconnu"], "parution": "1938-04-02",
                          "adresse": URL, "texte": "greve.md"}
    assert "3 mai 1901" in (tmp_path / "greve.md").read_text(encoding="utf-8") and set(s) == {"greve", "autre-12"}
    texte = charger_sources.resume(lignes, tmp_path)
    assert "2 source(s) sur 3" in texte and "✗ https://exemple.org/non" in texte and "très court" in texte


def test_recharger_garde_ce_qui_est_corrige_a_la_main(tmp_path):
    charger_sources.charger_liste([URL], tmp_path, _site({URL: PAGE}))
    s = _sources(tmp_path)
    s["greve"]["nom"] = "Mon titre"
    (tmp_path / "sources.json").write_text(json.dumps(s), encoding="utf-8")
    charger_sources.charger_liste(["http://www.exemple.org/greve.htm"], tmp_path,
                                  _site({"http://www.exemple.org/greve.htm": PAGE.replace("juin", "juillet")}))
    s = _sources(tmp_path)
    assert list(s) == ["greve"] and s["greve"]["nom"] == "Mon titre"
    assert "juillet" in (tmp_path / "greve.md").read_text(encoding="utf-8")


def test_attend_quand_le_site_demande_de_ralentir(tmp_path):
    lent = textes_sources.ErreurCopie("page illisible (429)", ralentir=True, attendre=7)
    attentes = []
    r = charger_sources.charger_liste([URL], tmp_path, _site({URL: [lent, lent, PAGE]}), attentes.append)
    assert "erreur" not in r[0] and attentes == [7, 7]
    r = charger_sources.charger_liste([URL], tmp_path, _site({URL: [lent] * 9}), attentes.append)
    assert "429" in r[0]["erreur"]


def test_pdf_sans_outil(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(textes_sources.ErreurCopie, match="pdftotext"):
        textes_sources.charger(URL, lambda u: (b"%PDF-1.4", "application/pdf"))


def test_pdf_une_section_par_page(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: "pdftotext")
    sortie = "Un dan\u00ad\nger pour\nla ville.\n\nSuite.\f\fFin.".encode()
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, sortie, b""))
    c = textes_sources.charger(URL, lambda u: (b"%PDF-1.4", "application/pdf"))
    assert c["texte"] == "## Page 1\n\nUn danger pour la ville.\n\nSuite.\n\n## Page 3\n\nFin."


# -- dans un lot ---------------------------------------------------------------------------------------

@pytest.fixture
def base(tmp_path):
    cx = ouvrir(tmp_path / "t.db")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    e.creer("Personnage", "Jeanne Essai")
    e.creer_champ("Source", "parution_essai", "texte", "Paru le")
    e.creer_champ("Source", "ecrit_par", "texte", "Écrit par")
    charger_sources.charger_liste([URL], tmp_path, _site({URL: PAGE}))
    yield e
    cx.close()


def _lot(e, dossier, fiche, appliquer=True, **plus):
    lot = {"sources": "sources.json", "fiches": [fiche], **plus}
    (dossier / "lot.json").write_text(json.dumps(lot, ensure_ascii=False), encoding="utf-8")
    return appliquer_lot(e, dossier / "lot.json", appliquer, dossier_fichiers=dossier / "fichiers")


COMMUN = {"commun": {"sources": {"proprietes": {"parution_essai": "{parution}", "ecrit_par": "{auteurs}"}}}}
FICHE = {"type": "Événement", "nom": "Grève neuve", "proprietes": {"début": "1901"},
         "note": "Elle commence en mai.{{greve: commence le}}"}


def _source(e):
    sid = ed.textes_sources.source_de_adresse(e.cx, URL)
    return sid and ed.fiche(e.cx, sid)


def test_lot_complete_ses_sources_et_garde_la_copie(base, tmp_path):
    b = _lot(base, tmp_path, FICHE, appliquer=False, **COMMUN)
    assert _source(base) is None and not (tmp_path / "fichiers").exists()  # aperçu : rien d'écrit
    b = _lot(base, tmp_path, FICHE, **COMMUN)
    s = _source(base)
    assert ed.nom_principal(base.cx, s["id"]) == "La grève d'essai"
    assert "Paul Inconnu" in " ".join(b.remarques) and "Jeanne Essai" not in " ".join(b.remarques)
    valeurs = str(s["champs"])
    assert "1938-04-02" in valeurs and "Jeanne Essai" in valeurs and "Paul Inconnu" not in valeurs
    copie = ed.textes_sources.copie(base.cx, s["id"])
    lue = textes_sources.lire((tmp_path / "fichiers" / copie["chemin"]).read_bytes())
    assert copie["sorte"] == "copie" and "3 mai 1901" in lue["texte"] and lue["lien"] == URL


def test_source_qui_porte_deja_le_nom_du_lot(base, tmp_path):
    """Le nom fait de l'adresse est déjà le bon (Wikipédia) : rien à renommer, ce n'est pas une erreur."""
    d = _sources(tmp_path)
    _lot(base, tmp_path, {"type": "Événement", "nom": "Autre grève", "proprietes": {"début": "1901"}})
    base.citer(ed.resoudre(base.cx, "Autre grève"), [URL], extrait="x")
    d["greve"]["nom"] = ed.nom_principal(base.cx, _source(base)["id"])
    (tmp_path / "sources.json").write_text(json.dumps(d), encoding="utf-8")
    _lot(base, tmp_path, FICHE)
    assert ed.nom_principal(base.cx, _source(base)["id"]) == d["greve"]["nom"]


def test_le_nom_donne_a_la_main_reste(base, tmp_path):
    _lot(base, tmp_path, FICHE)
    base.modifier(_source(base)["id"], nom="Nom choisi")
    _lot(base, tmp_path, {"fiche": "Grève neuve", "ajout_note": "Elle finit.{{greve: finit en juin}}"})
    assert ed.nom_principal(base.cx, _source(base)["id"]) == "Nom choisi"


def test_nouvelle_note_retire_les_citations_sans_repere(base, tmp_path):
    _lot(base, tmp_path, FICHE)
    o = ed.resoudre(base.cx, "Grève neuve")
    base.citer(o, [URL], extrait="de toute la fiche")
    base.citer(o, [URL], extrait="gardée", passage="Elle commence en mai.")
    gardee = max(c["rang"] for c in ed.fiche(base.cx, o)["citations"])
    b = _lot(base, tmp_path, {"fiche": "Grève neuve", "note": f"Début en mai.[^{gardee}] Fin en juin.{{{{greve: finit en}}}}"})
    extraits = {c["extrait"] for c in ed.fiche(base.cx, o)["citations"]}
    assert extraits == {"de toute la fiche", "gardée", "Elle finit en juin."}
    assert "1 citation(s) retirée(s)" in " ".join(b.remarques)


def test_commande(tmp_path):
    ouvrir(tmp_path / "t.db").close()
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(tmp_path / "t.db"), "charger-sources",
                        "--dossier", str(tmp_path / "s"), "ftp://exemple.org/x"], capture_output=True, text=True,
                       encoding="utf-8", check=False)
    assert "0 source(s) sur 1" in r.stdout and "pas une adresse web" in r.stdout, r.stderr


def test_regles_du_site_pour_les_robots(tmp_path):
    regles = ("User-agent: autre\nDisallow: /\n\nUser-agent: *\nDisallow: /*pg_ # pages scannées\nDisallow: /ferme\n"
              "Allow: /ferme/ouvert\nDisallow: /fin$\nCrawl-delay: 20\n")
    base = "https://exemple.org"
    pages = {f"{base}{c}": PAGE for c in ("/livre/pg_3", "/ferme/a", "/ferme/ouvert", "/fin", "/fin/suite")}
    attentes = []
    lignes = charger_sources.charger_liste(list(pages), tmp_path, _site(pages | {f"{base}/robots.txt": regles}),
                                           attentes.append)
    assert ["erreur" in r for r in lignes] == [True, True, False, True, False]
    assert "robots" in lignes[0]["erreur"] and attentes == [20]


def test_pause_entre_deux_pages_du_meme_site(tmp_path):
    attentes = []
    ailleurs = "https://ailleurs.org/x"
    charger_sources.charger_liste([URL, ailleurs, AUTRE], tmp_path, _site({URL: PAGE, ailleurs: PAGE, AUTRE: PAGE}),
                                  attentes.append)
    assert attentes == [charger_sources.PAUSE]


def test_regles_illisibles_page_non_lue(tmp_path):
    panne = textes_sources.ErreurCopie("page illisible (503)", code=503)
    r = charger_sources.charger_liste([URL], tmp_path, _site({URL: PAGE, "https://exemple.org/robots.txt": panne}))
    assert "robots.txt" in r[0]["erreur"]


def test_regles_a_notre_nom():
    from omnipotent.robots import Regles
    r = Regles("User-agent: *\nDisallow: /\n\nUser-agent: a\nUser-agent: Omnipotent\nDisallow: /non\n")
    assert r.permet("https://exemple.org/oui") and not r.permet("https://exemple.org/non/1")
