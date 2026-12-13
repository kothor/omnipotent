"""Lieux de naissance et de mort recalculés depuis la géographie des événements (comme un rollup Notion)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import donnees
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _lieux(cx, perso, code):
    return sorted(ed.nom_principal(cx, r[0]) for r in cx.execute(
        "SELECT r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
        "WHERE r.source_id=? AND t.code=?", (perso, code)))


def _nouveau_lieu(e, nom):
    return e.creer("Lieu", nom)


def test_calcul_declare_dans_le_catalogue(cx):
    calcul = dict(cx.execute("SELECT code, calcul FROM type_relation WHERE calcul IS NOT NULL"))
    assert json.loads(calcul["Personnages:Lieu de mort"]) == ["Personnages:Mort", "Histoire:Géographie"]
    assert json.loads(calcul["Personnages:Lieu de naissance"]) == ["Personnages:Naissance", "Histoire:Géographie"]
    types = {t["code"]: t for t in ed.lister_types_relation(cx)}
    assert types["Personnages:Lieu de mort"]["calcule"] and not types["Personnages:Mort"]["calcule"]


def test_geographie_de_la_mort_change_le_lieu_de_mort(cx):
    e = ed.Edition(cx, "Kothor")
    perso = ed.resoudre(cx, "Talike Panipo")
    avant = _lieux(cx, perso, "Personnages:Lieu de mort")
    assert avant == ["Peroro de l’gukiv"]
    paris = _nouveau_lieu(e, "Ville test")
    e.lier("Mort de Talike Panipo", "Histoire:Géographie", paris)
    assert _lieux(cx, perso, "Personnages:Lieu de mort") == ["Peroro de l’gukiv", "Ville test"]
    e.delier("Mort de Talike Panipo", "Histoire:Géographie", "Peroro de l’gukiv")
    assert _lieux(cx, perso, "Personnages:Lieu de mort") == ["Ville test"]
    # la naissance n'a pas bougé ; la fiche montre « Mort : 1934 · Ville test »
    assert _lieux(cx, perso, "Personnages:Lieu de naissance") == ["Peroro de l’est"]
    f = ed.fiche(cx, perso)
    assert [x["nom"] for x in f["relations"]["Mort"]["objets"][0]["lieux"]] == ["Ville test"]
    # le personnage a son entrée d'historique (pour que la synchro envoie son fichier)
    h = ed.historique(cx, perso, 1)[0]
    assert h["auteur"] == "Kothor"


def test_changer_d_evenement_de_mort(cx):
    e = ed.Edition(cx, "Kothor")
    perso = ed.resoudre(cx, "Talike Panipo")
    autre = e.creer("Événement", "Autre mort test")
    lieu = _nouveau_lieu(e, "Lieu test")
    e.lier(autre, "Histoire:Géographie", lieu)
    e.delier(perso, "Personnages:Mort", "Mort de Talike Panipo")
    assert _lieux(cx, perso, "Personnages:Lieu de mort") == []
    e.lier(perso, "Personnages:Mort", autre)
    assert _lieux(cx, perso, "Personnages:Lieu de mort") == ["Lieu test"]
    # une seule entrée d'historique par geste sur le personnage
    assert len([h for h in ed.historique(cx, perso, 10) if h["auteur"] == "Kothor"]) == 2


def test_evenement_a_la_corbeille_puis_restaure(cx):
    e = ed.Edition(cx, "Kothor")
    perso = ed.resoudre(cx, "Talike Panipo")
    e.supprimer("Mort de Talike Panipo")
    assert _lieux(cx, perso, "Personnages:Lieu de mort") == []
    e.restaurer("Mort de Talike Panipo")
    assert _lieux(cx, perso, "Personnages:Lieu de mort") == ["Peroro de l’gukiv"]


def test_lien_calcule_ne_se_saisit_pas(cx):
    e = ed.Edition(cx, "Kothor")
    lieu = _nouveau_lieu(e, "Lieu test")
    with pytest.raises(ed.ErreurEdition, match="se calcule tout seul"):
        e.lier("Talike Panipo", "Personnages:Lieu de mort", lieu)
    with pytest.raises(ed.ErreurEdition, match="se calcule tout seul"):
        e.delier("Talike Panipo", "Personnages:Lieu de mort", "Peroro de l’gukiv")


def test_interface_ne_propose_pas_les_liens_calcules():
    fiche = (ICI.parent / "interface" / "src" / "Fiche.svelte").read_text(encoding="utf-8")
    assert "typesRelation.filter((t) => !t.calcule)" in fiche


def test_recalculer_toute_la_base(cx):
    e = ed.Edition(cx, "Claude")
    perso = ed.resoudre(cx, "Talike Panipo")
    assert e.recalculer() == 0  # les copies venues de Notion sont déjà justes
    # une copie figée fausse (comme avant) : le recalcul la remet d'accord, avec historique
    cx.execute("DELETE FROM relation WHERE source_id=? AND type_relation_id=(SELECT id FROM type_relation "
               "WHERE code='Personnages:Lieu de mort')", (perso,))
    assert e.recalculer() == 1
    assert _lieux(cx, perso, "Personnages:Lieu de mort") == ["Peroro de l’gukiv"]
    assert ed.historique(cx, perso, 1)[0]["auteur"] == "Claude"
    assert e.recalculer() == 0


def test_catalogue_ecrit_et_relu(cx, tmp_path):
    donnees.ecrire(cx, tmp_path)
    relu = donnees.lire(tmp_path)
    assert relu.execute("SELECT calcul FROM type_relation WHERE code='Personnages:Lieu de mort'").fetchone()[0]


def test_commande_recalculer(cx, tmp_path):
    base = tmp_path / "base.sqlite"
    disque = ouvrir(base)
    cx.backup(disque)
    disque.close()
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "recalculer"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    assert "tout était déjà juste" in r.stdout


def test_historique_montre_le_lieu_calcule(cx):
    e = ed.Edition(cx, "Kothor")
    perso = ed.resoudre(cx, "Talike Panipo")
    lieu = _nouveau_lieu(e, "Ville test")
    e.lier("Mort de Talike Panipo", "Histoire:Géographie", lieu)
    assert "lien ajouté : Lieu de mort → Ville test" in ed.historique(cx, perso, 1)[0]["resume"]


def test_base_existante_migree_sans_organiser(tmp_path, monkeypatch):
    """Une base d'avant (migrations jusqu'à 0007) reçoit les calculs à l'ouverture, sans « organiser »."""
    import omnipotent.base as b
    import omnipotent.organisation as org
    toutes = b.migrations()
    monkeypatch.setattr(b, "migrations", lambda: [m for m in toutes if m[0] < 8])
    monkeypatch.setattr(org, "poser_calculs", lambda cx, c: 0)
    monkeypatch.setattr(org, "poser_sans_reciproque", lambda cx, c: 0)  # ni les liens à sens unique (0009)
    base = tmp_path / "o.db"
    c = b.ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    c.close()
    monkeypatch.setattr(b, "migrations", lambda: toutes)
    c = b.ouvrir(base)
    assert {t["code"] for t in ed.lister_types_relation(c) if t["calcule"]} == {
        "Personnages:Lieu de naissance", "Personnages:Lieu de mort"}
