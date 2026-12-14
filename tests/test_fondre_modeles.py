"""Fondre des modèles proches en un seul (masse.fondre_modeles, commande « fondre-modeles ») : chaque fiche passe
dans le modèle qui reçoit et garde le nom exact de son ancien modèle en classement (axe « Sorte »)."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import donnees, masse, modeles
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def cx(tmp_path):
    cx = ouvrir(tmp_path / "t.db")
    importer(cx, Export(ICI / "echantillon"))
    return cx


def _fiches(cx, code):
    return sorted(r[0] for r in cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id "
                                           "WHERE t.code = ?", (code,)))


def _classees(cx, terme):
    return sorted(r[0] for r in cx.execute("SELECT c.objet_id FROM classement c JOIN terme t ON t.id = c.terme_id "
                                           "JOIN axe a ON a.id = t.axe_id WHERE a.code = 'sorte' AND t.libelle = ?",
                                           (terme,)))


def _types(cx):
    return {r[0] for r in cx.execute("SELECT code FROM type")}


def test_apercu_n_ecrit_rien(cx):
    regions = _fiches(cx, "Région")
    b = masse.fondre_modeles(ed.Edition(cx, "Claude"), ["Région", "Macro-région"], "Territoire")
    assert not b.applique and b.compte == 9 and b.fiches == 9
    assert "Modèle créé : « Territoire » sous « Lieu »" in b.resume()
    assert "Territoire" not in _types(cx) and _fiches(cx, "Région") == regions


def test_chaque_fiche_garde_son_ancien_modele_en_classement(cx):
    regions, macros = _fiches(cx, "Région"), _fiches(cx, "Macro-région")
    b = masse.fondre_modeles(ed.Edition(cx, "Claude"), ["Région", "Macro-région"], "Territoire", appliquer=True)
    assert b.applique and b.compte == 9
    assert _fiches(cx, "Territoire") == sorted(regions + macros)
    assert _classees(cx, "Région") == regions and _classees(cx, "Macro-région") == macros  # retrouvables
    assert modeles.modele(cx, "Territoire")["parent"] == "Lieu"
    # les termes nouveaux sont rangés sous un terme au nom du modèle qui reçoit
    parent = cx.execute("SELECT p.libelle FROM terme t JOIN terme p ON p.id = t.parent_id "
                        "WHERE t.libelle = 'Région'").fetchone()[0]
    assert parent == "Territoire"
    # les anciens modèles : plus dans l'arbre, leur fiche à la corbeille avec son historique
    assert not {"Région", "Macro-région"} & _types(cx)
    assert cx.execute("SELECT supprime_le FROM objet WHERE id='type:Région'").fetchone()[0]
    assert "Région → Territoire" in ed.historique(cx, regions[0])[0]["resume"]
    assert masse.fondre_modeles(ed.Edition(cx, "Claude"), ["Territoire"], "Territoire").compte == 9  # déjà classées


def test_la_cible_peut_etre_un_des_anciens_modeles(cx):
    regions, macros = _fiches(cx, "Région"), _fiches(cx, "Macro-région")
    masse.fondre_modeles(ed.Edition(cx, "Claude"), ["Région", "Macro-région"], "Région", appliquer=True)
    assert _fiches(cx, "Région") == sorted(regions + macros) and "Macro-région" not in _types(cx)
    assert _classees(cx, "Région") == regions and _classees(cx, "Macro-région") == macros


def test_les_regles_communes_passent_sur_le_nouveau_modele(cx):
    for t in ("type:Région", "type:Macro-région"):
        cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES (?, 'axe', 'sorte', "
                   "'obligatoire')", (t,))
    cx.commit()
    b = masse.fondre_modeles(ed.Edition(cx, "Claude"), ["Région", "Macro-région"], "Territoire", appliquer=True)
    assert "Règles reprises sur « Territoire » : 1" in b.remarques
    assert cx.execute("SELECT regle FROM regle_propriete WHERE type_id = (SELECT objet_id FROM type "
                      "WHERE code='Territoire')").fetchone()[0] == "obligatoire"
    assert not cx.execute("SELECT 1 FROM regle_propriete WHERE type_id IN ('type:Région', 'type:Macro-région')"
                          ).fetchone()


def test_une_regle_qui_se_perdrait_bloque_sans_forcer(cx):
    cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES ('type:Région', 'axe', "
               "'categories-notion', 'interdit')")
    cx.commit()
    e = ed.Edition(cx, "Claude")
    b = masse.fondre_modeles(e, ["Région", "Macro-région"], "Territoire", appliquer=True)
    assert b.compte == 0 and "Région" in _types(cx) and "Territoire" not in _types(cx)
    assert any("Règles qui seraient perdues" in r and "Région :" in r for r in b.remarques)
    b = masse.fondre_modeles(e, ["Région", "Macro-région"], "Territoire", forcer=True, appliquer=True)
    assert b.compte == 9 and "Région" not in _types(cx)


def test_une_fiche_que_la_cible_refuse_est_sautee_et_son_modele_reste(cx):
    # « Territoire » existe déjà et interdit le lien « Élément parent » que portent les régions
    e = ed.Edition(cx, "Claude")
    e.creer_modele("Territoire", "Lieu")
    tr = cx.execute("SELECT id FROM type_relation WHERE code='Géographie:Élément parent'").fetchone()[0]
    cx.execute("INSERT INTO regle_lien (type_id, type_relation_id, sens, regle) VALUES "
               "((SELECT objet_id FROM type WHERE code='Territoire'), ?, 'sortant', 'interdit')", (tr,))
    cx.commit()
    regions = _fiches(cx, "Région")
    b = masse.fondre_modeles(e, ["Région", "Macro-région"], "Territoire", appliquer=True)
    assert len(b.refus) == 4 and b.compte == 5 and "interdit" in b.refus[0][3]
    assert _fiches(cx, "Région") == regions and "Région" in _types(cx)
    assert "Modèle gardé : « Région » (des fiches sautées y restent)" in b.remarques
    assert "Macro-région" not in _types(cx)


def test_un_evenement_qui_dure_sans_fin_ne_devient_pas_ponctuel(cx):
    prolonges = _fiches(cx, "Événement prolongé")
    sans_fin = prolonges[0]
    cx.execute("DELETE FROM valeur WHERE objet_id=? AND champ_id IN (SELECT id FROM champ WHERE code='fin')",
               (sans_fin,))
    cx.commit()
    b = masse.fondre_modeles(ed.Edition(cx, "Claude"), ["Événement ponctuel", "Événement prolongé"],
                             "Événement ponctuel", appliquer=True)
    assert [x[0] for x in b.refus] == [sans_fin] and "sans date de fin" in b.refus[0][3]
    assert _fiches(cx, "Événement prolongé") == [sans_fin]


def test_les_sous_modeles_et_champs_passent_a_la_cible(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_modele("Petite région", "Région")
    cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature) VALUES ('champ:Région:superficie', "
               "'type:Région', 'superficie', 'Superficie', 'nombre')")
    cx.commit()
    b = masse.fondre_modeles(e, ["Région", "Macro-région"], "Territoire", appliquer=True)
    assert modeles.modele(cx, "Petite région")["parent"] == "Territoire"
    assert "Sous-modèle rangé sous « Territoire » : « Petite région »" in b.remarques
    assert cx.execute("SELECT t.code FROM champ c JOIN type t ON t.objet_id = c.type_id "
                      "WHERE c.id='champ:Région:superficie'").fetchone()[0] == "Territoire"


def test_ecrit_puis_relu_depuis_les_donnees(cx, tmp_path):
    masse.fondre_modeles(ed.Edition(cx, "Claude"), ["Région", "Macro-région"], "Territoire", appliquer=True)
    donnees.ecrire(cx, tmp_path / "d")
    relu = donnees.lire(tmp_path / "d")
    assert _fiches(relu, "Territoire") == _fiches(cx, "Territoire")
    assert _classees(relu, "Région") == _classees(cx, "Région")
    assert not {"Région", "Macro-région"} & _types(relu)


def test_commande(tmp_path):
    base = tmp_path / "t.db"
    cx = ouvrir(base)
    importer(cx, Export(ICI / "echantillon"))
    cx.close()

    def lancer(*args):
        r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "fondre-modeles", *args,
                            "--journal", str(tmp_path / "j")], capture_output=True, text=True, cwd=ICI.parent,
                           check=False)
        assert r.returncode == 0, r.stderr
        return r.stdout

    sortie = lancer("Région", "Macro-région", "--dans", "Territoire")
    assert "aperçu" in sortie and "9 changement(s)" in sortie
    assert "fait." in lancer("Région", "Macro-région", "--dans", "Territoire", "--appliquer")
    assert _fiches(ouvrir(base), "Territoire")
