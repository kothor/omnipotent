"""Corrections en masse toutes faites (omnipotent/masse.py et leurs commandes) : aperçu par défaut, écriture
avec --appliquer, historique par fiche, résumé court, journal TSV."""

import csv
import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import masse
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
# dans l'échantillon (noms inventés) : la faction a l'événement dans « Apparition », et l'événement a la
# faction dans « Factions (événements) » : le même lien enregistré deux fois
FACTION = "Fédération zotim d’Tuta et de Curikebo"
EVENEMENT = "Union de l’Tuta et de la Curikebo"


def _base(chemin) -> object:
    cx = ouvrir(chemin)
    importer(cx, Export(ICI / "echantillon"))
    # un axe de tags d'essai (catalogue), comme les catégories Notion de la vraie base
    cx.execute("INSERT INTO axe (id, code, libelle) VALUES ('axe:essai', 'essai', 'Essai')")
    for t in ("Vieux", "Neuf", "Autre"):
        cx.execute("INSERT INTO terme (id, axe_id, libelle) VALUES (?, 'axe:essai', ?)", (f"terme:essai:{t}", t))
    return cx


@pytest.fixture
def cx(tmp_path):
    return _base(tmp_path / "t.db")


def _factions(cx, n=None):
    ids = [r[0] for r in cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id "
                                    "WHERE t.code = 'Faction' ORDER BY o.id")]
    return ids[:n] if n else ids


def _classes(cx, o):
    return sorted(r[0] for r in cx.execute("SELECT t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id "
                                           "WHERE c.objet_id=? AND t.axe_id='axe:essai'", (o,)))


def _historique(cx, o):
    return cx.execute("SELECT count(*) FROM historique WHERE ligne_id=? AND auteur='Claude'", (o,)).fetchone()[0]


def _liens(cx, code):
    return sorted((r[0], r[1]) for r in cx.execute(
        "SELECT r.source_id, r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
        "WHERE t.code=?", (code,)))


def _classer(cx, ids, terme):
    e = ed.Edition(cx, "import")
    for o in ids:
        e.modifier(o, classer=[f"essai:{terme}"])


# -- modifier (classements) --------------------------------------------------------------------------------------

def test_modifier_masse_retire_un_tag_partout_apres_apercu(cx):
    a, b, c = _factions(cx, 3)
    _classer(cx, [a, b], "Vieux")
    e = ed.Edition(cx, "Claude")
    apercu = masse.modifier(e, declasser=["essai:Vieux"])
    assert (apercu.compte, apercu.fiches, apercu.applique) == (2, 2, False)
    assert _classes(cx, a) == ["Vieux"] and _historique(cx, a) == 0  # aperçu : rien n'est écrit
    fait = masse.modifier(e, declasser=["essai:Vieux"], appliquer=True)
    assert fait.compte == 2
    assert _classes(cx, a) == _classes(cx, b) == [] and _classes(cx, c) == []
    assert _historique(cx, a) == _historique(cx, b) == 1 and _historique(cx, c) == 0


def test_modifier_masse_remplace_et_ne_double_pas(cx):
    a, b = _factions(cx, 2)
    _classer(cx, [a, b], "Vieux")
    _classer(cx, [b], "Neuf")
    b_ = masse.modifier(ed.Edition(cx, "Claude"), declasser=["essai:Vieux"], classer=["essai:Neuf"], appliquer=True)
    assert _classes(cx, a) == ["Neuf"] and _classes(cx, b) == ["Neuf"]
    assert b_.compte == 2


def test_modifier_masse_seulement_dans_le_filtre(cx):
    a, b = _factions(cx, 2)
    _classer(cx, [a, b], "Vieux")
    _classer(cx, [a], "Autre")
    masse.modifier(ed.Edition(cx, "Claude"), declasser=["essai:Vieux"], filtre=masse.Filtre(classes=["essai:Autre"]),
                    appliquer=True)
    assert _classes(cx, a) == ["Autre"] and _classes(cx, b) == ["Vieux"]
    evenement = ed.resoudre(cx, EVENEMENT)
    _classer(cx, [evenement], "Vieux")
    masse.modifier(ed.Edition(cx, "Claude"), declasser=["essai:Vieux"], filtre=masse.Filtre(types=["Faction"]), appliquer=True)
    assert _classes(cx, b) == [] and _classes(cx, evenement) == ["Vieux"]


def test_filtre_par_nom_et_par_liste_d_ids(cx, tmp_path):
    a, b, c = _factions(cx, 3)
    _classer(cx, [a, b, c], "Vieux")
    nom_b = ed.nom_principal(cx, b)
    journal = tmp_path / "journal.tsv"
    journal.write_text(f"id\tnom\n{a}\tx\n# commentaire\n\n", encoding="utf-8")
    e = ed.Edition(cx, "Claude")
    masse.modifier(e, declasser=["essai:Vieux"], filtre=masse.Filtre(ids=masse.lire_ids(journal)), appliquer=True)
    assert _classes(cx, a) == [] and _classes(cx, b) == ["Vieux"]
    masse.modifier(e, declasser=["essai:Vieux"], filtre=masse.Filtre(nom=nom_b.upper()), appliquer=True)
    assert _classes(cx, b) == [] and _classes(cx, c) == ["Vieux"]


# -- liens ------------------------------------------------------------------------------------------

def test_retyper_liens_garde_les_sources_et_peut_retourner(cx):
    avant = _liens(cx, "Factions:Scission de")
    assert len(avant) == 4
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Essai:Séparé de", "Séparé de", "Séparations")
    s, c = avant[0]
    cx.execute("INSERT INTO citation (source_id, cible_table, cible_id) SELECT ?, 'relation', CAST(r.id AS TEXT) "
               "FROM relation r JOIN type_relation t ON t.id = r.type_relation_id WHERE t.code='Factions:Scission de' "
               "AND r.source_id=? AND r.cible_id=?", (c, s, c))
    assert masse.retyper_liens(e, "Factions:Scission de", "Essai:Séparé de").compte == 4
    assert _liens(cx, "Factions:Scission de") == avant  # aperçu
    masse.retyper_liens(e, "Factions:Scission de", "Essai:Séparé de", appliquer=True)
    assert _liens(cx, "Factions:Scission de") == [] and _liens(cx, "Essai:Séparé de") == avant
    assert cx.execute("SELECT count(*) FROM citation c JOIN relation r ON CAST(r.id AS TEXT) = c.cible_id "
                      "WHERE c.cible_table='relation' AND r.source_id=? AND r.cible_id=?", (s, c)).fetchone()[0] == 1
    assert _historique(cx, s) == 1
    masse.retyper_liens(e, "Essai:Séparé de", "Séparations", appliquer=True)  # libellé inverse : retournés
    assert _liens(cx, "Essai:Séparé de") == sorted((c, s) for s, c in avant)


def test_retyper_liens_fond_dans_un_lien_deja_present(cx):
    e = ed.Edition(cx, "Claude")
    s, c = _liens(cx, "Factions:Scission de")[0]
    e.lier(s, "Factions:Hérite de", c)
    b = masse.retyper_liens(e, "Factions:Scission de", "Factions:Hérite de", appliquer=True)
    assert b.compte == 4
    assert _liens(cx, "Factions:Hérite de").count((s, c)) == 1


def test_retyper_liens_saute_ce_que_le_modele_interdit(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Essai:Interdit", "Interdit", "Interdit de")
    e.regler_lien("Faction", "Essai:Interdit", "interdit")
    b = masse.retyper_liens(e, "Factions:Scission de", "Essai:Interdit", appliquer=True)
    assert b.compte == 0 and len(b.refus) == 4
    assert len(_liens(cx, "Factions:Scission de")) == 4
    assert "Sautés (refusés) : 4" in b.resume()


def test_dedoublonner_les_liens_identiques(cx):
    s, c = _liens(cx, "Factions:Hérite de")[0]
    # un même lien enregistré deux fois (cas des imports), le second avec une source
    cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id) VALUES ('rel:Factions:Hérite de', ?, ?)",
               (s, c))
    double = cx.execute("SELECT max(id) FROM relation").fetchone()[0]
    cx.execute("INSERT INTO citation (source_id, cible_table, cible_id) VALUES (?, 'relation', ?)", (c, str(double)))
    e = ed.Edition(cx, "Claude")
    assert masse.dedoublonner(e).compte == 1
    masse.dedoublonner(e, "Factions:Hérite de", appliquer=True)
    assert _liens(cx, "Factions:Hérite de").count((s, c)) == 1
    assert cx.execute("SELECT count(*) FROM citation WHERE cible_table='relation' AND cible_id IN "
                      "(SELECT CAST(id AS TEXT) FROM relation WHERE source_id=? AND cible_id=?)", (s, c)).fetchone()[0] == 1
    assert masse.dedoublonner(e).compte == 0


def test_dedoublonner_si_un_autre_lien_relie_deja(cx):
    f, ev = ed.resoudre(cx, FACTION), ed.resoudre(cx, EVENEMENT)
    assert (f, ev) in _liens(cx, "Factions:Apparition")
    assert (ev, f) in _liens(cx, "Histoire:Factions (événements)")
    autres = [x for x in _liens(cx, "Histoire:Factions (événements)") if x != (ev, f)]
    e = ed.Edition(cx, "Claude")
    b = masse.dedoublonner(e, "Histoire:Factions (événements)", ["~Factions:Apparition"], appliquer=True)
    assert b.compte >= 1
    assert (ev, f) not in _liens(cx, "Histoire:Factions (événements)")
    assert (f, ev) in _liens(cx, "Factions:Apparition")  # le lien qui double est gardé
    assert set(_liens(cx, "Histoire:Factions (événements)")) <= set(autres)
    assert _historique(cx, ev) == 1


# -- corbeille, catalogue ---------------------------------------------------------------------------

def test_supprimer_filtre_exige_un_filtre_et_reste_restaurable(cx):
    e = ed.Edition(cx, "Claude")
    with pytest.raises(ed.ErreurEdition, match="au moins un critère"):
        masse.supprimer(e, masse.Filtre())
    vide = e.creer("Faction", "Fiche vide d'essai")
    pleine = e.creer("Faction", "Fiche pleine d'essai", note="du texte")
    b = masse.supprimer(e, masse.Filtre(vides=True), appliquer=True)
    assert b.compte == 1 and b.lignes[0][0] == vide
    assert {r["id"] for r in ed.corbeille(cx)} == {vide} and pleine not in {r["id"] for r in ed.corbeille(cx)}
    e.restaurer(vide)
    assert ed.corbeille(cx) == []


def test_renommer_type_lien(cx):
    e = ed.Edition(cx, "Claude")
    b = masse.renommer_type_lien(e, "Factions:Scission de", libelle="Issue de", inverse="Branches")
    assert b.compte == 2 and not b.applique
    masse.renommer_type_lien(e, "Factions:Scission de", libelle="Issue de", inverse="Branches", appliquer=True)
    t = cx.execute("SELECT libelle, libelle_inverse FROM type_relation WHERE code='Factions:Scission de'").fetchone()
    assert tuple(t) == ("Issue de", "Branches")
    with pytest.raises(ed.ErreurEdition, match="nomme déjà"):
        masse.renommer_type_lien(e, "Factions:Scission de", libelle="Hérite de")


# -- ligne de commande ------------------------------------------------------------------------------

def _cli(tmp_path, *args):
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(tmp_path / "t.db"),
                        "--donnees", str(tmp_path / "sans-donnees"), *args, "--journal", str(tmp_path / "j")],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_commande_apercu_puis_appliquer_avec_journal(cx, tmp_path):
    _classer(cx, _factions(cx), "Vieux")
    cx.close()
    sortie = _cli(tmp_path, "modifier", "--declasser", "essai:Vieux", "--type", "Faction")
    assert "aperçu" in sortie and "--appliquer" in sortie
    assert len(sortie.strip().splitlines()) <= 4  # résumé court, même pour 70 fiches
    sortie = _cli(tmp_path, "modifier", "--declasser", "essai:Vieux", "--type", "Faction", "--appliquer")
    assert "fait" in sortie and "envoyer" in sortie
    journaux = sorted((tmp_path / "j").glob("*.tsv"))
    assert [p.name.endswith("_apercu.tsv") for p in journaux].count(True) == 1
    fait = next(p for p in journaux if not p.name.endswith("_apercu.tsv"))
    lignes = list(csv.reader(fait.open(encoding="utf-8"), delimiter="\t"))
    assert lignes[0] == ["id", "nom", "type", "changement"] and len(lignes) == 1 + 70
    cx = ouvrir(tmp_path / "t.db")
    assert cx.execute("SELECT count(*) FROM classement WHERE terme_id='terme:essai:Vieux'").fetchone()[0] == 0
    # le journal sert de liste d'identifiants pour une correction suivante
    assert "70 changement(s)" in _cli(tmp_path, "supprimer", "--ids", str(fait))


def test_limites_au_plus_respectees(cx):
    e = ed.Edition(cx, "Claude")
    a, b = _factions(cx, 2)
    _classer(cx, [a], "Vieux")
    _classer(cx, [b], "Vieux")
    _classer(cx, [b], "Autre")
    e.limiter("Faction", {"axe:essai": 1})
    # remplacer dans le même axe ne change pas le nombre de termes : permis même pour b, qui dépasse déjà
    masse.modifier(e, declasser=["essai:Vieux"], classer=["essai:Neuf"], appliquer=True)
    assert _classes(cx, a) == ["Neuf"] and _classes(cx, b) == ["Autre", "Neuf"]
    # un lien de trop pour la limite du nouveau type est sauté, pas ajouté
    e.creer_type_relation("Essai:Unique", "Unique", "Unique de")
    e.limiter("Faction", {"Essai:Unique": 1, "~Essai:Unique": 1})
    # dans l'échantillon, deux factions ont la même scission d'origine (« FA (1953) ») : une seule passe
    b_ = masse.retyper_liens(e, "Factions:Scission de", "Essai:Unique", appliquer=True)
    assert (b_.compte, len(b_.refus)) == (3, 1) and "au plus 1" in b_.refus[0][3]
    assert len(_liens(cx, "Factions:Scission de")) == 1
