"""Lecture et édition par la ligne de commande (outil de travail de Claude depuis le cloud)."""

import json
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.__main__ import main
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
    r = ed.chercher(cx, "makhno")
    assert r[0]["nom"] == "Nestor Makhno"
    assert ed.chercher(cx, "Nestor Makhno")[0]["nom"] == "Nestor Makhno"
    assert ed.chercher(cx, "guerre civile russe", type_code="Événement")  # sous-types compris
    assert not ed.chercher(cx, "guerre civile russe", type_code="Personnage")


def test_resoudre_par_nom_id_ou_identifiant_notion(base):
    cx = ouvrir(base)
    o = ed.resoudre(cx, "nestor makhno")
    assert ed.resoudre(cx, o) == o
    notion = cx.execute("SELECT notion_id FROM objet WHERE id=?", (o,)).fetchone()[0]
    assert ed.resoudre(cx, notion) == o
    with pytest.raises(ed.ErreurEdition, match="aucun objet"):
        ed.resoudre(cx, "Personne qui n'existe pas")


def test_lire_une_fiche(base, capsys):
    sortie = cli(base, "lire", "Nestor Makhno", capsys=capsys)
    assert "# Nestor Makhno" in sortie and "Naissance de Makhno" in sortie and "Export Notion" in sortie
    f = json.loads(cli(base, "lire", "Nestor Makhno", "--json", capsys=capsys))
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
    o = ed.resoudre(cx, "Guerre civile russe")
    e.modifier(o, champs={"début": "1917-11-08"}, ajout_note="Paragraphe ajouté.", alias=["Guerre civile en Russie"],
               classer=["sorte:Guerre"])
    f = ed.fiche(cx, o)
    assert {"champ": "début", "valeur": "1917-11-08"} in f["champs"]
    assert f["note"].endswith("Paragraphe ajouté.")
    assert ed.resoudre(cx, "Guerre civile en Russie") == o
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
    o = ed.resoudre(cx, "Nestor Makhno")
    avant = ed.fiche(cx, o)
    with pytest.raises(ed.ErreurEdition):
        ed.Edition(cx, "Claude").modifier(o, nom="Autre nom", champs={"début": "pas une date"})
    assert ed.fiche(cx, o) == avant


def test_lier_et_delier(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    makhno, ukrainien = ed.resoudre(cx, "Nestor Makhno"), ed.resoudre(cx, "Ukrainien")
    jean = e.creer("Personnage", "Jean Test")
    e.lier(jean, "Culture", ukrainien, sources=["https://exemple.org/jean"])
    assert [x["nom"] for x in ed.fiche(cx, jean)["relations"]["Culture"]["objets"]] == ["Ukrainien"]
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.lier(jean, "Culture", ukrainien)
    e.delier(jean, "Culture", ukrainien)
    assert "Culture" not in ed.fiche(cx, jean)["relations"]
    with pytest.raises(ed.ErreurEdition, match="n'existe pas"):
        e.delier(jean, "Culture", ukrainien)
    assert "Culture" in ed.fiche(cx, makhno)["relations"]  # l'autre fiche n'a pas bougé


def test_les_modifications_survivent_aux_fichiers_et_a_la_reimportation(base, tmp_path):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    o = ed.resoudre(cx, "Nestor Makhno")
    e.modifier(o, nom="Nestor Makhno (1888-1934)")
    jean = e.creer("Personnage", "Jean Test", sources=["https://exemple.org/jean"])
    # aller-retour par les fichiers texte (synchronisation)
    ecrire(cx, tmp_path / "donnees")
    cx2 = lire(tmp_path / "donnees")
    assert ed.resoudre(cx2, "Nestor Makhno (1888-1934)") == o
    assert ed.fiche(cx2, jean)["citations"][0]["localisation"] == "https://exemple.org/jean"
    # un nouvel import Notion n'écrase pas la fiche modifiée et ne supprime pas la fiche créée
    importer(cx, Export(ICI / "echantillon"))
    assert ed.nom_principal(cx, o) == "Nestor Makhno (1888-1934)"
    assert ed.nom_principal(cx, jean) == "Jean Test"


def test_listes(base, capsys):
    assert "Personnage" in cli(base, "types", capsys=capsys)
    assert "Personnages:Culture" in cli(base, "types-relation", "--pour", "Nestor Makhno", capsys=capsys)
    assert "Guerre" in cli(base, "termes", "sorte", capsys=capsys)
    assert "début (date" in cli(base, "champs", "Événement ponctuel", capsys=capsys)


def test_erreur_lisible(base, capsys):
    assert main(["--base", str(base), "lire", "Personne"]) == 1
    assert "aucun objet" in capsys.readouterr().err


def test_corbeille_masque_puis_restaure_avec_les_liens(base, tmp_path):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    makhno = ed.resoudre(cx, "Nestor Makhno")
    ukrainien = ed.fiche(cx, makhno)["relations"]["Culture"]["objets"][0]["id"]
    comptes = {t["code"]: t["objets"] for t in ed.lister_types(cx)}
    e.supprimer(makhno)
    # masquée partout : recherche, liste, comptes, liens depuis les autres fiches
    assert all(r["id"] != makhno for r in ed.chercher(cx, "Makhno"))
    assert all(o["id"] != makhno for o in ed.lister(cx, "Personnage", limite=500)["objets"])
    assert {t["code"]: t["objets"] for t in ed.lister_types(cx)}["Personnage"] == comptes["Personnage"] - 1
    entrants = ed.fiche(cx, ukrainien)["relations_entrantes"]
    assert all(x["id"] != makhno for g in entrants.values() for x in g["objets"])
    assert [r["id"] for r in ed.corbeille(cx)] == [makhno]
    # gardée : lisible, historisée, mais plus modifiable ni liable avant restauration
    f = ed.fiche(cx, makhno)
    assert f["supprime_le"] and f["historique"][0]["action"] == "suppression"
    with pytest.raises(ed.ErreurEdition, match="corbeille"):
        e.modifier(makhno, ajout_note="x")
    with pytest.raises(ed.ErreurEdition, match="corbeille"):
        e.supprimer(makhno)
    # et elle survit à la synchronisation (fichiers texte)
    ecrire(cx, tmp_path / "fichiers")
    cx2 = lire(tmp_path / "fichiers")
    assert [r["id"] for r in ed.corbeille(cx2)] == [makhno]
    e.restaurer(makhno)
    assert ed.chercher(cx, "Nestor Makhno")[0]["id"] == makhno
    assert any(x["id"] == makhno for g in ed.fiche(cx, ukrainien)["relations_entrantes"].values()
               for x in g["objets"])
    assert ed.corbeille(cx) == [] and ed.fiche(cx, makhno)["historique"][0]["action"] == "restauration"
    with pytest.raises(ed.ErreurEdition, match="pas dans la corbeille"):
        e.restaurer(makhno)


def test_corbeille_en_ligne_de_commande(base, capsys):
    cli(base, "supprimer", "Nestor Makhno")
    assert "Nestor Makhno" in cli(base, "corbeille", capsys=capsys)
    assert "CORBEILLE" in cli(base, "lire", "Nestor Makhno", capsys=capsys)
    cli(base, "restaurer", "Nestor Makhno")
    assert "Corbeille vide." in cli(base, "corbeille", capsys=capsys)


def test_affichage_liste_sources_et_liens_entrants(base):
    cx = ouvrir(base)
    page = ed.lister(cx, "Événement", limite=500)
    assert page["sous_types"] and "début" in page["colonnes"]
    guerre = next(o for o in page["objets"] if o["nom"] == "Guerre civile russe")
    assert guerre["dates"]["début"] == "1917-11-07"
    assert ed.lister(cx, "Personnage")["sous_types"] is False
    # une source montre les fiches qui la citent
    source = cx.execute("SELECT source_id FROM citation WHERE cible_table='objet' AND role='confirme' "
                        "LIMIT 1").fetchone()[0]
    f = ed.fiche(cx, source)
    assert f["cite_par_total"] >= 1 and f["cite_par"]
    # classements lisibles, liens entrants sans code technique
    makhno = ed.fiche(cx, ed.resoudre(cx, "Nestor Makhno"))
    assert all({"axe", "terme", "ref"} <= set(c) for c in makhno["classements_detail"])
    assert not any("[" in libelle for libelle in makhno["relations_entrantes"])
