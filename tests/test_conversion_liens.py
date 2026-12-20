"""Conversion des liens en propriétés (Kothor, 20/12, PR 6 du chantier « tout devient propriété ») : chaque lien que
des fiches utilisent devient une propriété déclarée de son modèle (comme Notion), un type utilisé sous plusieurs
racines est coupé en un type par racine, les « interdit » écrits disparaissent, les noms restent uniques par
modèle."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import cibles, modeles
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


def _preparer(c):
    """Faction et Lieu rangés sous une racine Entité qui ne fait que regrouper ; une faction a un lien
    « Personnages » (celui des événements, qui en ont plus) : le type est utilisé sous deux racines ; un
    « interdit » écrit."""
    e = ed.Edition(c, "Claude")
    e.creer_tags_de_modeles()
    e.creer_modele("Entité", famille="entite")
    e.regler_regroupe("Entité", True)
    for m in ("Faction", "Lieu"):
        e.deplacer_modele(m, "Entité")
    e.lier("Tuta", "Histoire:Personnages", "Talike Panipo")
    e.regler_liens("Culture", {"Factions:Géographie": "interdit"})
    return e


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    _preparer(c)
    return c


def _ligne(cx, modele, cle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle)


def _compte(cx, table):
    return cx.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_l_apercu_n_ecrit_rien(cx):
    avant = [_compte(cx, t) for t in ("type_relation", "regle_lien", "historique", "cible_lien")]
    b = ed.Edition(cx, "Claude").convertir_liens()
    assert b["coupes"] and b["declarees"] and b["interdits"] == 1
    assert [_compte(cx, t) for t in ("type_relation", "regle_lien", "historique", "cible_lien")] == avant


def test_un_lien_utilise_sous_deux_racines_est_coupe(cx):
    ids = [r[0] for r in cx.execute("SELECT r.id FROM relation r JOIN nom n ON n.objet_id = r.source_id "
                                    "WHERE r.type_relation_id = 'rel:Histoire:Personnages' AND n.texte = 'Tuta'")]
    evenements = _compte(cx, "relation WHERE type_relation_id = 'rel:Histoire:Personnages'") - len(ids)
    b = ed.Edition(cx, "Claude").convertir_liens(appliquer=True)
    assert [(c["ancien"], c["nouveau"], c["liens"]) for c in b["coupes"]] == [
        ("Histoire:Personnages", "Entité:Personnages", 1)]
    # les liens gardent leur id (sources, citations) et prennent le type de leur racine
    assert {r[0] for r in cx.execute("SELECT id FROM relation WHERE type_relation_id = 'rel:Entité:Personnages'")} \
        == set(ids)
    assert _compte(cx, "relation WHERE type_relation_id = 'rel:Histoire:Personnages'") == evenements
    libelle, inverse = cx.execute("SELECT libelle, libelle_inverse FROM type_relation "
                                  "WHERE id = 'rel:Entité:Personnages'").fetchone()
    # même nom côté faction ; en face (Personnage), « Événements » est déjà pris par celui des événements
    assert libelle == "Personnages" and inverse == "Personnages de"
    # la fiche part au prochain envoi : une ligne d'historique
    tuta = cx.execute("SELECT objet_id FROM nom WHERE texte = 'Tuta'").fetchone()[0]
    assert cx.execute("SELECT count(*) FROM historique WHERE ligne_id = ?", (tuta,)).fetchone()[0] >= 1


def test_chaque_lien_utilise_devient_une_propriete_declaree(cx):
    ed.Edition(cx, "Claude").convertir_liens(appliquer=True)
    x = _ligne(cx, "Faction", "Entité:Personnages")
    assert (x["regle"], x["propre"], x["libelle"]) == ("facultatif", "facultatif", "Personnages")
    # elle vise le modèle des fiches liées (comme Notion)
    assert [t["modele"] for t in cibles.lignes(cx, "type:Faction")["Entité:Personnages"]["tags"]] == ["Personnage"]
    # l'autre côté aussi (lien double)
    y = _ligne(cx, "Personnage", "~Entité:Personnages")
    assert (y["propre"], y["libelle"]) == ("facultatif", "Personnages de")
    # un lien de Faction vers des régions : déclaré en face sur Lieu (le plus petit ancêtre), pas sur Entité
    assert _ligne(cx, "Lieu", "~Factions:Géographie")["propre"] == "facultatif"
    assert not cx.execute("SELECT 1 FROM regle_lien WHERE type_id = 'type:Entité'").fetchone()
    # une ligne d'historique sur le modèle
    assert cx.execute("SELECT count(*) FROM historique WHERE ligne_id = 'type:Faction'").fetchone()[0] >= 1


def test_les_interdits_ecrits_disparaissent(cx):
    ed.Edition(cx, "Claude").convertir_liens(appliquer=True)
    assert not cx.execute("SELECT 1 FROM regle_lien WHERE regle = 'interdit'").fetchone()


def test_deux_proprietes_d_un_modele_n_ont_jamais_le_meme_nom(cx):
    b = ed.Edition(cx, "Claude").convertir_liens(appliquer=True)
    for (code,) in cx.execute("SELECT code FROM type").fetchall():
        noms = [x["libelle"] for x in modeles.modele(cx, code)["liens"]
                if x.get("propre") and x["regle"] != "interdit"]
        assert len(noms) == len({cibles.simple(n) for n in noms}), (code, noms)
    # un nom qui gêne encore reste déduit (listé) : « Factions » des périodes, déjà pris par celui des événements
    assert {(c["modele"], c["nom"]) for c in b["conflits"]} == {("Période", "Factions")}


def test_relancer_ne_refait_rien(cx):
    e = ed.Edition(cx, "Claude")
    e.convertir_liens(appliquer=True)
    n = _compte(cx, "historique")
    b = e.convertir_liens(appliquer=True)
    assert (b["coupes"], b["declarees"], b["interdits"], b["modeles"]) == ([], [], 0, 0)
    assert _compte(cx, "historique") == n


def test_ligne_de_commande(tmp_path):
    base = tmp_path / "t.db"
    c = ouvrir(str(base))
    importer(c, Export(ICI / "echantillon"))
    _preparer(c)
    c.close()
    sortie = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "modele", "--convertir-liens"],
                            capture_output=True, text=True, check=True).stdout
    assert "Histoire:Personnages → Entité:Personnages (1 lien)" in sortie
    assert "Rien n'est écrit" in sortie
