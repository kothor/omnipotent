"""Calculs définis à la main, PR 3 (Kothor, 21/12, fil « Définir ses propres calculs ») : l'écran du modèle crée une
propriété de type « calcul » (« + Ajouter une propriété ») avec sa recette, ce qu'elle lit et ses tags ; un aperçu
sur deux fiches du modèle avant d'enregistrer ; × retire un calcul déclaré ici."""

import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_lien_double import SRC
from tests.test_recettes_calculs import _preparer


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _ligne(cx, modele, libelle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["libelle"] == libelle)


def test_enregistrer_un_calcul_depuis_l_ecran(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_tag("Essai de calcul")
    tag = cx.execute("SELECT id FROM terme WHERE libelle = 'Essai de calcul'").fetchone()[0]
    avant = cx.execute("SELECT count(*) FROM historique").fetchone()[0]
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Essais", "type": "calcul", "recette": "compter",
                                                 "entrees": ["Événements"], "tags_calcul": [tag]}])
    assert tuple(cx.execute("SELECT recette, entrees, tags FROM propriete_calculee WHERE libelle = 'Essais'").fetchone()) \
        == ("compter", '[["~Histoire:Factions (événements)"]]', f'["{tag}"]')
    assert cx.execute("SELECT count(*) FROM historique").fetchone()[0] == avant + 1  # une seule ligne d'historique
    ligne = _ligne(cx, "Faction", "Essais")
    assert ligne["nature"] == "calcul" and ligne["seulement_tags"] == ["Essai de calcul"]
    # × sur la ligne : « sorte:<code> » dans les retraits
    e.enregistrer_modele("Faction", retirer=[ligne["lien"]])
    assert not cx.execute("SELECT 1 FROM propriete_calculee WHERE libelle = 'Essais'").fetchone()


def test_calcul_refuse_a_l_enregistrement(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="au moins une entrée"):
        e.enregistrer_modele("Faction", proprietes=[{"nom": "Rien", "type": "calcul", "recette": "compter",
                                                     "entrees": []}])
    with pytest.raises(ed.ErreurEdition, match="déjà"):
        e.enregistrer_modele("Faction", proprietes=[{"nom": "Événements", "type": "calcul", "recette": "compter",
                                                     "entrees": ["Événements"]}])


def test_apercu_sur_des_fiches_du_modele(cx):
    e = ed.Edition(cx, "lecture")
    exemples = e.apercu_calcul("Faction", "compter", ["Événements"])
    assert len(exemples) == 2 and all(x["nom"] for x in exemples)
    for x in exemples:  # chacune : le nombre de ses événements
        n = cx.execute("SELECT count(*) FROM relation r JOIN type_relation tr ON tr.id = r.type_relation_id "
                       "WHERE tr.code = 'Histoire:Factions (événements)' AND r.cible_id = ?", (x["id"],)).fetchone()[0]
        assert x["valeurs"] == [[{"texte": str(n)}]]
    # l'âge à la mort se calcule aussi sans l'encart (Début et Fin de la fiche elle-même)
    age = e.apercu_calcul("Personnage", "ecart", ["Naissance", "Mort"])
    assert age and age[0]["valeurs"][0][0]["texte"].endswith("ans")
    assert not cx.execute("SELECT 1 FROM propriete_calculee WHERE recette = 'compter'").fetchone()  # rien d'écrit
    with pytest.raises(ed.ErreurEdition, match="pas des fiches"):
        e.apercu_calcul("Faction", "compter", ["Début"])


def test_suite_de_reprendre(cx):
    suite = ed.Edition(cx, "lecture").suite_calcul("Personnage", "Naissance")
    assert "Géographie" in suite
    assert ed.Edition(cx, "lecture").suite_calcul("Personnage", "N'existe pas") == []


def test_api(tmp_path):
    base = tmp_path / "o.db"
    _preparer(ouvrir(base)).commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/calcul/apercu", json={"recette": "compter", "entrees": ["Événements"]})
    assert r.status_code == 200 and r.json()["exemples"]
    r = client.post("/api/modeles/Faction/calcul/apercu", json={"recette": "ecart", "entrees": ["Début"]})
    assert "2 entrées" in r.json()["refus"]
    assert "Géographie" in client.get("/api/modeles/Personnage/calcul/suite", params={"entree": "Naissance"}).json()


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_noter_un_calcul_dans_l_attente():
    script = """
      import { noterNouvelle, entreesCalcul, appliquerAttente, typeLigne } from "./modeles.js";
      const vide = { proprietes: [] };
      const r = noterNouvelle(vide, [], "Région natale", "calcul", null, [], "", [],
        { recette: "reprendre", entrees: ["Naissance"], suite: "Géographie", tags: ["t1"] });
      console.log(JSON.stringify(r.attente.proprietes[0]));
      console.log(noterNouvelle(vide, [], "X", "calcul", null, [], "", [], { recette: "ecart", entrees: ["Naissance", ""] }).erreur);
      const a = noterNouvelle(vide, [], "Guerres", "calcul", null, [], "", [],
        { recette: "compter", entrees: ["Événements", "Factions (événements) de"], tags: ["t1"] }).attente;
      const m = { type: "Faction", liens: [], encart: { lignes: [] }, ordre: null, fiches: 10 };
      const p = appliquerAttente(m, a, { t1: "Guerre" }).liens[0];
      console.log(p.nature, p.regle, typeLigne(p).texte);
      console.log(JSON.stringify(entreesCalcul({ recette: "compter", entrees: ["A", "", "B"] })));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], cwd=SRC, capture_output=True, text=True,
                            check=True).stdout.splitlines()
    assert sortie[0] == ('{"nom":"Région natale","type":"calcul","recette":"reprendre",'
                         '"entrees":["Naissance › Géographie"],"tags_calcul":[]}')
    assert sortie[1] == "Choisir ce que le calcul lit."
    assert sortie[2].startswith("calcul facultatif calcul · Compter · Événements + Factions (événements) de")
    assert sortie[3] == '["A","B"]'
