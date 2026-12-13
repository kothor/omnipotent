"""Lecture et édition par la ligne de commande (outil de travail de Claude depuis le cloud)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.donnees import ecrire, lire
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def base(tmp_path):
    chemin = tmp_path / "test.db"
    importer(ouvrir(chemin), Export(ICI / "echantillon"))
    return chemin


def cli(base, *args, capsys=None) -> str:
    assert main(["--base", str(base), *args]) == 0
    return capsys.readouterr().out if capsys else ""


def test_chercher_sans_accents_et_nom_exact_en_tete(base):
    cx = ouvrir(base)
    r = ed.chercher(cx, "panipo")
    assert r[0]["nom"] == "Talike Panipo"
    assert ed.chercher(cx, "Talike Panipo")[0]["nom"] == "Talike Panipo"
    assert ed.chercher(cx, "guerre dozoni rosum", type_code="Événement")  # sous-types compris
    assert not ed.chercher(cx, "guerre dozoni rosum", type_code="Personnage")


def test_resoudre_par_nom_id_ou_identifiant_notion(base):
    cx = ouvrir(base)
    o = ed.resoudre(cx, "talike panipo")
    assert ed.resoudre(cx, o) == o
    notion = cx.execute("SELECT notion_id FROM objet WHERE id=?", (o,)).fetchone()[0]
    assert ed.resoudre(cx, notion) == o
    with pytest.raises(ed.ErreurEdition, match="aucun objet"):
        ed.resoudre(cx, "Personne qui n'existe pas")


def test_lire_une_fiche(base, capsys):
    sortie = cli(base, "lire", "Talike Panipo", capsys=capsys)
    assert "# Talike Panipo" in sortie and "Naissance de Panipo" in sortie and "Export Notion" in sortie
    f = json.loads(cli(base, "lire", "Talike Panipo", "--json", capsys=capsys))
    assert f["type"] == "Personnage" and "Naissance" in f["relations"]


def test_creer_avec_source_classement_et_historique(base, capsys):
    sortie = cli(base, "creer", "Personnage", "Jean Test", "--note", "Militant fictif.",
                 "--classer", "sorte:Guerre", "--source", "https://exemple.org/jean",
                 "--extrait", "Jean Test, militant", capsys=capsys)
    o = sortie.split(": ", 1)[1].strip()
    cx = ouvrir(base)
    f = ed.fiche(cx, o)
    assert f["note"] == "Militant fictif." and f["classements"] == ["sorte:Guerre"]
    assert f["citations"][0]["localisation"] == "https://exemple.org/jean"
    assert f["citations"][0]["extrait"] == "Jean Test, militant"
    h = cx.execute("SELECT auteur, action FROM historique WHERE ligne_id=?", (o,)).fetchall()
    assert [tuple(x) for x in h] == [("Claude", "création")]
    assert ed.chercher(cx, "jean test")[0]["id"] == o  # recherche à jour


def test_modifier_champs_dates_note_et_classements(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    o = ed.resoudre(cx, "Guerre dozoni rosum")
    e.modifier(o, champs={"début": "1917-11-08"}, ajout_note="Paragraphe ajouté.", alias=["Guerre civile en Zicuge"],
               classer=["sorte:Guerre"])
    f = ed.fiche(cx, o)
    assert {"champ": "début", "valeur": "1917-11-08"} in f["champs"]
    assert f["note"].endswith("Paragraphe ajouté.")
    assert ed.resoudre(cx, "Guerre civile en Zicuge") == o
    dernier = cx.execute("SELECT auteur, avant, apres FROM historique WHERE ligne_id=? ORDER BY id DESC", (o,)).fetchone()
    assert dernier["auteur"] == "Claude"
    assert "1917-11-08" in dernier["apres"] and "1917-11-08" not in dernier["avant"]
    with pytest.raises(ed.ErreurEdition, match="date illisible"):
        e.modifier(o, champs={"début": "novembre 1917"})
    with pytest.raises(ed.ErreurEdition, match="pas de champ"):
        e.modifier(o, champs={"champ inventé": "x"})
    e.modifier(o, champs={"champ inventé": "x"}, creer_champ=True)
    with pytest.raises(ed.ErreurEdition, match="terme inconnu"):
        e.modifier(o, classer=["sorte:Terme qui n'existe pas"])
    with pytest.raises(ed.ErreurEdition, match="rien à modifier"):
        e.modifier(o, classer=["sorte:Guerre"])


def test_une_erreur_n_ecrit_rien(base):
    cx = ouvrir(base)
    o = ed.resoudre(cx, "Talike Panipo")
    avant = ed.fiche(cx, o)
    with pytest.raises(ed.ErreurEdition):
        ed.Edition(cx, "Claude").modifier(o, nom="Autre nom", champs={"début": "pas une date"})
    assert ed.fiche(cx, o) == avant


def test_lier_et_delier(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    perso, culture = ed.resoudre(cx, "Talike Panipo"), ed.resoudre(cx, "Memicakem")
    jean = e.creer("Personnage", "Jean Test")
    e.lier(jean, "Culture", culture, sources=["https://exemple.org/jean"])
    assert [x["nom"] for x in ed.fiche(cx, jean)["relations"]["Culture"]["objets"]] == ["Memicakem"]
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.lier(jean, "Culture", culture)
    e.delier(jean, "Culture", culture)
    assert "Culture" not in ed.fiche(cx, jean)["relations"]
    with pytest.raises(ed.ErreurEdition, match="n'existe pas"):
        e.delier(jean, "Culture", culture)
    assert "Culture" in ed.fiche(cx, perso)["relations"]  # l'autre fiche n'a pas bougé


def test_les_modifications_survivent_aux_fichiers_et_a_la_reimportation(base, tmp_path):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    o = ed.resoudre(cx, "Talike Panipo")
    e.modifier(o, nom="Talike Panipo (1888-1934)")
    jean = e.creer("Personnage", "Jean Test", sources=["https://exemple.org/jean"])
    # aller-retour par les fichiers texte (synchronisation)
    ecrire(cx, tmp_path / "donnees")
    cx2 = lire(tmp_path / "donnees")
    assert ed.resoudre(cx2, "Talike Panipo (1888-1934)") == o
    assert ed.fiche(cx2, jean)["citations"][0]["localisation"] == "https://exemple.org/jean"
    # un nouvel import Notion n'écrase pas la fiche modifiée et ne supprime pas la fiche créée
    importer(cx, Export(ICI / "echantillon"))
    assert ed.nom_principal(cx, o) == "Talike Panipo (1888-1934)"
    assert ed.nom_principal(cx, jean) == "Jean Test"


def test_listes(base, capsys):
    assert "Personnage" in cli(base, "types", capsys=capsys)
    assert "Personnages:Culture" in cli(base, "types-relation", "--pour", "Talike Panipo", capsys=capsys)
    assert "Guerre" in cli(base, "termes", "sorte", capsys=capsys)
    assert "début (date" in cli(base, "champs", "Événement ponctuel", capsys=capsys)


def test_erreur_lisible(base, capsys):
    assert main(["--base", str(base), "lire", "Personne"]) == 1
    assert "aucun objet" in capsys.readouterr().err


def test_corbeille_masque_puis_restaure_avec_les_liens(base, tmp_path):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    perso = ed.resoudre(cx, "Talike Panipo")
    culture = ed.fiche(cx, perso)["relations"]["Culture"]["objets"][0]["id"]
    comptes = {t["code"]: t["objets"] for t in ed.lister_types(cx)}
    e.supprimer(perso)
    # masquée partout : recherche, liste, comptes, liens depuis les autres fiches
    assert all(r["id"] != perso for r in ed.chercher(cx, "Panipo"))
    assert all(o["id"] != perso for o in ed.lister(cx, "Personnage", limite=500)["objets"])
    assert {t["code"]: t["objets"] for t in ed.lister_types(cx)}["Personnage"] == comptes["Personnage"] - 1
    entrants = ed.fiche(cx, culture)["relations_entrantes"]
    assert all(x["id"] != perso for g in entrants.values() for x in g["objets"])
    assert [r["id"] for r in ed.corbeille(cx)] == [perso]
    # gardée : lisible, historisée, mais plus modifiable ni liable avant restauration
    f = ed.fiche(cx, perso)
    assert f["supprime_le"] and f["historique"][0]["action"] == "suppression"
    with pytest.raises(ed.ErreurEdition, match="corbeille"):
        e.modifier(perso, ajout_note="x")
    with pytest.raises(ed.ErreurEdition, match="corbeille"):
        e.supprimer(perso)
    # et elle survit à la synchronisation (fichiers texte)
    ecrire(cx, tmp_path / "fichiers")
    cx2 = lire(tmp_path / "fichiers")
    assert [r["id"] for r in ed.corbeille(cx2)] == [perso]
    e.restaurer(perso)
    assert ed.chercher(cx, "Talike Panipo")[0]["id"] == perso
    assert any(x["id"] == perso for g in ed.fiche(cx, culture)["relations_entrantes"].values()
               for x in g["objets"])
    assert ed.corbeille(cx) == [] and ed.fiche(cx, perso)["historique"][0]["action"] == "restauration"
    with pytest.raises(ed.ErreurEdition, match="pas dans la corbeille"):
        e.restaurer(perso)


def test_corbeille_en_ligne_de_commande(base, capsys):
    cli(base, "supprimer", "Talike Panipo")
    assert "Talike Panipo" in cli(base, "corbeille", capsys=capsys)
    assert "CORBEILLE" in cli(base, "lire", "Talike Panipo", capsys=capsys)
    cli(base, "restaurer", "Talike Panipo")
    assert "Corbeille vide." in cli(base, "corbeille", capsys=capsys)


def test_affichage_liste_sources_et_liens_entrants(base):
    cx = ouvrir(base)
    page = ed.lister(cx, "Événement", limite=500)
    assert page["sous_types"] and "début" in page["colonnes"]
    guerre = next(o for o in page["objets"] if o["nom"] == "Guerre dozoni rosum")
    assert guerre["dates"]["début"] == "1917-11-07"
    assert ed.lister(cx, "Personnage")["sous_types"] is False
    # une source montre les fiches qui la citent
    source = cx.execute("SELECT source_id FROM citation WHERE cible_table='objet' AND role='confirme' "
                        "LIMIT 1").fetchone()[0]
    f = ed.fiche(cx, source)
    assert f["cite_par_total"] >= 1 and f["cite_par"]
    # classements lisibles, liens entrants sans code technique
    perso = ed.fiche(cx, ed.resoudre(cx, "Talike Panipo"))
    assert all({"axe", "terme", "ref"} <= set(c) for c in perso["classements_detail"])
    assert not any("[" in libelle for libelle in perso["relations_entrantes"])


def test_chercher_un_mot_en_cours_de_frappe(base):
    """La grande barre cherche à chaque frappe : un mot pas encore fini doit déjà trouver la fiche."""
    cx = ouvrir(base)
    assert ed.chercher(cx, "Talike Pani")[0]["nom"] == "Talike Panipo"
    assert ed.chercher(cx, "tal pan")[0]["nom"] == "Talike Panipo"  # chaque mot, sans accents ni casse


def test_chercher_en_cours_de_frappe_par_l_api(base):
    client = TestClient(creer_app(base))
    r = client.get("/api/chercher", params={"q": "Talike Pani"})
    assert r.status_code == 200
    assert r.json()[0]["nom"] == "Talike Panipo"


def test_chercher_les_fiches_avant_les_pages_web(base):
    """Plus de 20 000 pages web (sources) noyaient les fiches : « révolution » ne montrait presque
    que des pages web. Les fiches dont le nom contient les mots passent devant, les sources à la fin."""
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    for i in range(40):
        e.creer("Page web", f"Zorbul {i}")
    for i in range(40):
        e.creer("Personnage", f"Témoin {i}", note="Il a vu la zorbul de près.")
    fiche = e.creer("Événement", "Zorbul de Kasisom")
    r = ed.chercher(cx, "zorb", limite=30)
    assert r[0]["id"] == fiche
    assert [x["type"] for x in r[1:30]] == ["Personnage"] * 29  # notes avant pages web


def test_chercher_mot_entier_et_nom_court_d_abord(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    long_ = e.creer("Événement", "Mort de Kesu Bronto")
    court = e.creer("Personnage", "Kesu Bronto")
    marque = e.creer("Faction", "Brontovchtchina")
    assert [x["id"] for x in ed.chercher(cx, "bronto")[:2]] == [court, long_]  # mot entier, nom court
    assert [x["id"] for x in ed.chercher(cx, "bront")] == [marque, court, long_]  # en cours de frappe
