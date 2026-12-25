"""Commande « fusionner » (omnipotent/masse.py) : fondre une fiche en double dans celle qu'on garde. La gardée
reçoit les autres noms, la note, les champs et classements qui lui manquent, les sources et tous les liens
(fondus quand ils sont identiques) ; la fondue part à la corbeille, restaurable. Aperçu par défaut."""

import subprocess
import sys

import pytest

from omnipotent import edition as ed
from omnipotent import masse
from omnipotent.base import ouvrir
from tests.test_corrections_masse import EVENEMENT, FACTION, _base, _cli, _factions


@pytest.fixture
def cx(tmp_path):
    return _base(tmp_path / "t.db")


def _id(cx, nom):
    return ed.resoudre(cx, nom)


def _liens_de(cx, o):
    return sorted((t, s, c) for t, s, c in cx.execute(
        "SELECT t.code, r.source_id, r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
        "WHERE (r.source_id=? OR r.cible_id=?) AND t.calcul IS NULL", (o, o)))


def _un_lieu(cx):
    return cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE t.code = 'Lieu' "
                      "OR t.parent_id IN (SELECT objet_id FROM type WHERE code='Lieu') ORDER BY o.id").fetchone()[0]


def _doublon(cx):
    """Une copie de FACTION : autre nom, note, tag, un lieu, et un événement qui la cite."""
    e = ed.Edition(cx, "Kothor")
    f = e.creer("Faction", "Doublon d'essai", note="Note du doublon.")
    e.modifier(f, classer=["essai:Vieux"])
    e.lier(f, "Factions:Géographie", _un_lieu(cx))
    e.lier(_id(cx, EVENEMENT), "Histoire:Factions (événements)", f)
    return f


def test_apercu_n_ecrit_rien(cx):
    f = _doublon(cx)
    avant = _liens_de(cx, f)
    b = masse.fusionner(ed.Edition(cx, "Claude"), [(FACTION, f)])
    assert b.compte == 1 and not b.applique and "aperçu" in b.resume()
    assert cx.execute("SELECT supprime_le FROM objet WHERE id=?", (f,)).fetchone()[0] is None
    assert _liens_de(cx, f) == avant


def test_la_gardee_recoit_tout_et_la_fondue_va_a_la_corbeille(cx):
    g, f = _id(cx, FACTION), _doublon(cx)
    titre = ed.nom_principal(cx, g)
    b = masse.fusionner(ed.Edition(cx, "Claude"), [(g, f)], appliquer=True)
    assert (b.compte, b.refus) == (1, [])
    assert cx.execute("SELECT supprime_le FROM objet WHERE id=?", (f,)).fetchone()[0] is not None
    assert ed.nom_principal(cx, g) == titre  # la gardée garde son titre
    assert "Doublon d'essai" in {r[0] for r in cx.execute("SELECT texte FROM nom WHERE objet_id=? AND sorte='alias'",
                                                           (g,))}
    note = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (g,)).fetchone()[0]
    assert "## Note de la fiche fondue « Doublon d'essai »" in note and "Note du doublon." in note
    assert cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id='terme:essai:Vieux'", (g,)).fetchone()
    codes = [t for t, *_ in _liens_de(cx, g)]
    assert "Factions:Géographie" in codes
    assert ("Histoire:Factions (événements)", _id(cx, EVENEMENT), g) in _liens_de(cx, g)
    assert _liens_de(cx, f) == []  # plus rien n'est rattaché à la fondue
    assert cx.execute("SELECT count(*) FROM historique WHERE ligne_id=? AND auteur='Claude'", (g,)).fetchone()[0]
    # restaurable
    ed.Edition(cx, "Claude").restaurer(f)


def test_lien_identique_fondu_et_lien_entre_les_deux_retire(cx):
    e = ed.Edition(cx, "Kothor")
    g = _id(cx, FACTION)
    f = e.creer("Faction", "Autre doublon")
    lieu = _un_lieu(cx)
    if not cx.execute("SELECT 1 FROM relation r JOIN type_relation t ON t.id=r.type_relation_id WHERE "
                      "t.code='Factions:Géographie' AND source_id=? AND cible_id=?", (g, lieu)).fetchone():
        e.lier(g, "Factions:Géographie", lieu)
    e.lier(f, "Factions:Géographie", lieu)
    e.lier(f, "Factions:Hérite de", g)
    masse.fusionner(ed.Edition(cx, "Claude"), [(g, f)], appliquer=True)
    geo = [x for x in _liens_de(cx, g) if x == ("Factions:Géographie", g, lieu)]
    assert len(geo) == 1
    assert not [x for x in _liens_de(cx, g) if x[0] == "Factions:Hérite de" and g in (x[1],) and x[2] == g]


def test_paire_refusee_par_le_modele_sautee_en_entier(cx):
    e = ed.Edition(cx, "Kothor")
    a, b_ = _factions(cx, 2)
    e.creer_type_relation("Essai:Unique", "Unique", "Unique de")
    lieu = _un_lieu(cx)
    autre = cx.execute("SELECT id FROM objet WHERE id NOT IN (?, ?, ?) AND supprime_le IS NULL ORDER BY id LIMIT 1",
                       (a, b_, lieu)).fetchone()[0]
    e.lier(a, "Essai:Unique", lieu)
    f = e.creer("Faction", "Doublon refusé", note="garde-moi")
    e.lier(f, "Essai:Unique", autre)
    e.limiter("Faction", {"Essai:Unique": 1})
    bilan = masse.fusionner(ed.Edition(cx, "Claude"), [(a, f)], appliquer=True)
    assert bilan.compte == 0 and len(bilan.refus) == 1 and "au plus 1" in bilan.refus[0][3]
    assert cx.execute("SELECT supprime_le FROM objet WHERE id=?", (f,)).fetchone()[0] is None
    assert "Doublon refusé" not in {r[0] for r in cx.execute("SELECT texte FROM nom WHERE objet_id=?", (a,))}


def test_une_fiche_ne_se_fond_pas_deux_fois(cx):
    f = _doublon(cx)
    a, b_ = _factions(cx, 2)
    with pytest.raises(ed.ErreurEdition):
        masse.fusionner(ed.Edition(cx, "Claude"), [(a, f), (b_, f)])
    with pytest.raises(ed.ErreurEdition):
        masse.fusionner(ed.Edition(cx, "Claude"), [(a, a)])


def test_commande_avec_fichier_de_paires(cx, tmp_path):
    f = _doublon(cx)
    g = _id(cx, FACTION)
    cx.close()
    paires = tmp_path / "paires.tsv"
    paires.write_text(f"gardee\tfondue\tremarque\n# un commentaire\n{g}\t{f}\tmême parti\n", encoding="utf-8")
    sortie = _cli(tmp_path, "fusionner", "--paires", str(paires))
    assert "aperçu" in sortie and "1 changement" in sortie
    sortie = _cli(tmp_path, "fusionner", "--paires", str(paires), "--appliquer")
    assert "fait" in sortie
    cx = ouvrir(tmp_path / "t.db")
    assert cx.execute("SELECT supprime_le FROM objet WHERE id=?", (f,)).fetchone()[0] is not None
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(tmp_path / "t.db"), "fusionner", "--help"],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert "--paires" in r.stdout


def test_les_reperes_de_la_note_reportee_gardent_leur_citation(cx):
    e = ed.Edition(cx, "Kothor")
    commune, autre = "https://exemple.org/commune", "https://exemple.org/autre"
    g = e.creer("Faction", "Gardée", note="Un fait. Un autre.")
    f = e.creer("Faction", "Fondue", note="Pareil. Ailleurs. Autre page.")
    for o, citees in ((g, [("Un fait.", commune, "un"), ("Un autre.", commune, "deux")]),
                      (f, [("Pareil.", commune, "deux"), ("Ailleurs.", commune, "trois"), ("Autre page.", autre, "quatre")])):
        for passage, source, extrait in citees:
            e.citer(o, [source], extrait=extrait, passage=passage)
    b = masse.fusionner(ed.Edition(cx, "Claude"), [(g, f)], appliquer=True)
    assert (b.compte, b.refus) == (1, [])
    par_rang = cx.execute("SELECT rang, extrait FROM citation WHERE cible_table='objet' AND cible_id=? ORDER BY rang",
                          (g,)).fetchall()
    assert [tuple(r) for r in par_rang] == [(1, "un"), (2, "deux"), (3, "trois"), (4, "quatre")]
    note = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (g,)).fetchone()[0]
    assert note.startswith("Un fait.[^1] Un autre.[^2]")
    assert note.endswith("Pareil.[^2] Ailleurs.[^3] Autre page.[^4]")


def test_fondre_deux_sources_garde_les_reperes_des_notes(cx):
    e = ed.Edition(cx, "Kothor")
    f = e.creer("Faction", "Citante", note="Un fait. Un autre.")
    gardee, fondue = "https://exemple.org/page", "https://exemple.org/page-en-double"
    e.citer(f, [gardee], extrait="un", passage="Un fait.")
    e.citer(f, [fondue], extrait="un", passage="Un autre.")
    sources = [r[0] for r in cx.execute("SELECT source_id FROM citation WHERE cible_id = ? ORDER BY rang", (f,))]
    cx.execute("UPDATE citation SET localisation = NULL WHERE cible_id = ?", (f,))
    cx.commit()
    b = masse.fusionner(ed.Edition(cx, "Claude"), [tuple(sources)], appliquer=True)
    assert (b.compte, b.refus) == (1, [])
    assert [r[0] for r in cx.execute("SELECT rang FROM citation WHERE cible_id = ?", (f,))] == [1]
    assert cx.execute("SELECT markdown FROM note WHERE objet_id = ?", (f,)).fetchone()[0] == "Un fait.[^1] Un autre.[^1]"
