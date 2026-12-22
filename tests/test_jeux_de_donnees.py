"""Jeux de données (CSV, TSV, TAB) joints aux sources : une citation désigne une ligne, l'interface la surligne."""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import fichiers, tableaux
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
RACINE = ICI.parent
# un petit jeu de données à la façon d'Archigos (valeurs entre guillemets, tabulations)
TAB = (b'obsid\tleader\tstartdate\n"AAA-1900"\t"Talike"\t"1900-01-01"\n"AAA-1910"\t"Panipo"\t"1910-05-02"\n'
       b'"BBB-1910"\t"Panipo"\t"1910-06-03"\n')
CSV = b"country_name,date,coup\nZecat,1955-11-13,2\nZecat,1956-01-01,1\n"


def test_reperes_colonne_valeur_et_numero_de_ligne():
    entete, lignes = tableaux.analyser(TAB, "archigos.tab")
    assert entete == ["obsid", "leader", "startdate"] and lignes[0] == ["AAA-1900", "Talike", "1900-01-01"]
    assert tableaux.trouver(entete, lignes, "obsid=AAA-1910") == [2]
    assert tableaux.trouver(entete, lignes, "leader=Panipo") == [2, 3]
    assert tableaux.trouver(entete, lignes, "leader = panipo ; startdate=1910-06-03") == [3]  # sans majuscules
    assert tableaux.trouver(entete, lignes, "OBSID=bbb-1910") == [3]
    assert tableaux.trouver(entete, lignes, "ligne 1") == [1]
    assert tableaux.trouver(entete, lignes, "obsid=ZZZ") == []
    with pytest.raises(tableaux.ErreurTableau, match="pas de colonne « pays »"):
        tableaux.trouver(entete, lignes, "pays=France")
    with pytest.raises(tableaux.ErreurTableau, match="pas de ligne 9"):
        tableaux.trouver(entete, lignes, "ligne 9")
    e, l2 = tableaux.analyser(CSV, "coups.csv")
    assert tableaux.trouver(e, l2, "country_name=Zecat ; date=1955-11-13") == [1]
    # une adresse web n'est pas un repère ; « colonne=valeur » et « ligne N » le sont
    assert not tableaux.est_repere("https://exemple.org/?a=b") and not tableaux.est_repere(None)
    assert tableaux.est_repere("obsid=AAA-1910") and tableaux.est_repere("ligne 12")
    assert not tableaux.est_repere("p. 12")


def test_jeu_de_donnees_accepte_seulement_comme_tableau(tmp_path):
    with pytest.raises(fichiers.ErreurFichier):  # sans l'option : toujours des images seulement
        fichiers.ranger(tmp_path, TAB, "archigos.tab")
    chemin = fichiers.ranger(tmp_path, TAB, "archigos.tab", tableaux=True)
    assert chemin.endswith(".tab") and (tmp_path / chemin).read_bytes() == TAB
    assert fichiers.type_mime("archigos.tab") == "text/tab-separated-values"
    for nom, contenu in (("faux.csv", b"\x00\x01\x02binaire"), ("vide.tsv", b""), ("notes.txt", b"a,b\n1,2")):
        with pytest.raises(fichiers.ErreurFichier):
            fichiers.ranger(tmp_path, contenu, nom, tableaux=True)
    assert fichiers.ranger(tmp_path, "pays;année\nÉgypte;1952\n".encode("latin-1"), "latin.csv", tableaux=True)


def source_avec_repere(cx, dossier: Path, repere: str = "obsid=AAA-1910") -> tuple[str, str, str]:
    """(source, fiche qui la cite, chemin du jeu) : un jeu joint à une source, citée avec un repère."""
    e = ed.Edition(cx, "Claude")
    source = e.creer("Page web", "Archigos (essai)")
    chemin = fichiers.ranger(dossier, TAB, "archigos.tab", tableaux=True)
    e.joindre(source, chemin, "archigos.tab", "Archigos 4.1")
    o = e.creer("Personnage", "Dirigeant d'essai", sources=[source])
    e.modifier_citation(o, 1, localisation=repere)
    return source, o, chemin


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def test_citation_avec_repere_pointe_vers_le_jeu(cx, tmp_path):
    source, o, chemin = source_avec_repere(cx, tmp_path)
    c = ed.fiche(cx, o)["citations"][0]
    assert c["localisation"] == "obsid=AAA-1910" and c["tableau"] == chemin
    joint = ed.fiche(cx, source)["fichiers"][0]
    assert joint["tableau"] is True and joint["image"] is False and joint["legende"] == "Archigos 4.1"
    assert ed.fiches_du_fichier(cx, chemin) == [{"id": source, "nom": "Archigos (essai)", "legende": "Archigos 4.1"}]
    # une citation par adresse web garde son lien ordinaire
    e = ed.Edition(cx, "Claude")
    autre = e.creer("Personnage", "Autre dirigeant", sources=["https://exemple.org/autre"])
    assert "tableau" not in ed.fiche(cx, autre)["citations"][0]


def test_api_tableau_surligne_la_ligne_citee(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    donnees = tmp_path / "donnees"
    source, _, chemin = source_avec_repere(ouvrir(base), donnees / "fichiers")
    c = TestClient(creer_app(base, donnees, auteur="Kothor"))
    r = c.get(f"/api/tableaux/{chemin}", params={"repere": "obsid=AAA-1910"})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["entete"] == ["obsid", "leader", "startdate"] and t["total"] == 3 and t["trouvees"] == [2]
    assert [n for n, _ in t["lignes"]] == [1, 2, 3] and t["lignes"][1][1][1] == "Panipo"
    assert t["fiches"][0]["id"] == source and t["erreur"] is None
    assert c.get(f"/api/tableaux/{chemin}", params={"repere": "pays=X"}).json()["erreur"].startswith("pas de colonne")
    assert c.get("/api/tableaux/ab/abcdefabcdefabcdefabcdef.tab").status_code == 404
    # joint par l'API (comme une image), il est accepté
    r = c.post(f"/api/objets/{source}/fichiers", params={"nom": "coups.csv"}, content=CSV)
    assert r.status_code == 200, r.text


def test_ligne_de_commande_joindre_un_jeu(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    (tmp_path / "archigos.tab").write_bytes(TAB)
    (tmp_path / "donnees").mkdir()
    commun = [sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees", str(tmp_path / "donnees")]
    r = subprocess.run([*commun, "joindre", "Talike Panipo", str(tmp_path / "archigos.tab")],
                       capture_output=True, text=True, cwd=RACINE, check=False)
    assert r.returncode == 0, r.stderr
    assert "Jeu de données joint" in r.stdout
    chemin = r.stdout.split("fichier:")[1].split()[0]
    assert (tmp_path / "donnees" / "fichiers" / chemin).read_bytes() == TAB


def test_interface_ouvre_le_tableau_a_la_ligne():
    app = (RACINE / "interface" / "src" / "App.svelte").read_text(encoding="utf-8")
    assert 'route.page === "tableau"' in app and "<Tableau " in app
    fiche = (RACINE / "interface" / "src" / "Fiche.svelte").read_text(encoding="utf-8")
    sources = (RACINE / "interface" / "src" / "SourcesFiche.svelte").read_text(encoding="utf-8")
    assert '"#/tableau/" + c.tableau' in sources and "Jeux de données" in fiche  # liste des sources : à part
    tableau = (RACINE / "interface" / "src" / "Tableau.svelte").read_text(encoding="utf-8")
    assert "api.jeuDeDonnees(" in tableau and "class:trouvee" in tableau
    images = (RACINE / "interface" / "src" / "Fichiers.svelte").read_text(encoding="utf-8")
    assert "!x.tableau" in images  # le mode Modifier ne montre pas un jeu de données comme une image
