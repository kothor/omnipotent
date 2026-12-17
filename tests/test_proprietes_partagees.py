"""Propriétés partagées (Kothor, 17/12) : une propriété (Date, Fin, En cours, url…) est définie une fois, avec son
nom général et son type, puis réutilisée par les modèles. Tout modèle peut la recevoir (ajoutée dans un bloc de
la page Modèle) ; son nom dans un modèle peut différer (« Date » sur Événement) ; deux modèles ne peuvent pas lui
donner deux types ; un modèle peut prendre sa propre propriété à la place d'une partagée (« Type de ticket »)."""

import json
import subprocess
import sys

import pytest

from omnipotent import donnees, modeles
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.edition import objets
from tests.test_divergence import _preparer


@pytest.fixture
def cx(tmp_path):
    return _preparer(ouvrir(tmp_path / "o.db"))


def _prop(m, cle):
    return next(x for x in m["liens"] if x["lien"] == cle)


def test_une_definition_par_propriete_reprise_des_champs(cx):
    lignes = cx.execute("SELECT code, nature FROM propriete").fetchall()
    codes = [c.casefold() for c, _ in lignes]
    assert len(codes) == len(set(codes))
    assert dict(lignes)["début"] == "date"
    champs = {c.casefold() for (c,) in cx.execute("SELECT code FROM champ")}
    assert champs <= set(codes)  # chaque champ d'un modèle a sa valeur


def test_tout_modele_recoit_une_propriete_par_sa_regle(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_propriete("Population", "nombre", "Population")
    assert _prop(modeles.modele(cx, "Faction"), "champ:Population")["fiches"] == 0  # proposée, comme un axe
    e.regler_liens("Faction", {"champ:Population": "facultatif"})
    assert cx.execute("SELECT nature FROM champ WHERE code='Population' AND type_id='type:Faction'").fetchone()[0] \
        == "nombre"
    f = e.creer("Faction", "Faction peuplée", champs={"Population": "1200"})
    assert ed.fiche(cx, f)["champs"]
    page = objets.valeur(cx, "Population")
    assert [m["type"] for m in page["modeles"]] == ["Faction"] and page["fiches"] == 1


def test_une_propriete_d_un_autre_modele_se_saisit_sans_la_recreer(cx):
    e = ed.Edition(cx, "Kothor")
    e.modifier("Talike Panipo", champs={"url": "https://exemple.org/talike"})  # url : déclarée pour Source
    assert cx.execute("SELECT count(*) FROM propriete WHERE code='url'").fetchone()[0] == 1
    assert "Personnage" in [m["type"] for m in objets.valeur(cx, "url")["modeles"]]


def test_un_seul_type_par_propriete(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="de type date"):
        e.creer_champ("Faction", "début", "texte")
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.creer_propriete("début", "texte")


def test_nom_general_et_nom_dans_un_modele(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_propriete("pop", "nombre", "Population")
    assert _prop(modeles.modele(cx, "Faction"), "champ:pop")["libelle"] == "Population"
    e.renommer_champ("Événement", "début", "Date")
    assert _prop(modeles.modele(cx, "Événement"), "champ:début")["libelle"] == "Date"
    general = objets.valeur(cx, "début")["libelle"]
    assert general != "Date" and _prop(modeles.modele(cx, "Faction"), "champ:début")["libelle"] == general


def test_facultative_ajoutee_sur_un_modele_y_est_declaree(cx):
    """« facultatif » n'est plus enregistré comme règle (17/12) : ajouter la propriété dans le bloc Facultatives
    la déclare quand même sur le modèle, ses fiches peuvent la saisir."""
    e = ed.Edition(cx, "Kothor")
    e.creer_propriete("Superficie", "nombre")
    e.regler_liens("Lieu", {"champ:Superficie": "facultatif"})
    assert cx.execute("SELECT 1 FROM champ WHERE code='Superficie' AND type_id='type:Lieu'").fetchone()
    assert not cx.execute("SELECT 1 FROM regle_propriete WHERE code='Superficie'").fetchone()


def test_separer_une_propriete_de_meme_nom(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_champ("Faction", "Catégorie", "texte")
    e.creer_champ("Lieu", "Catégorie", "texte")
    f = e.creer("Faction", "Faction typée", champs={"Catégorie": "parti"})
    e.regler_liens("Faction", {"champ:Catégorie": "obligatoire"})
    e.separer_propriete("Faction", "Catégorie", "Catégorie de faction")
    assert ed.fiche(cx, f)["champs"][0]["valeur"] == "parti"
    assert _prop(modeles.modele(cx, "Faction"), "champ:Catégorie de faction")["regle"] == "obligatoire"
    assert [m["type"] for m in objets.valeur(cx, "Catégorie")["modeles"]] == ["Lieu"]
    assert [m["type"] for m in objets.valeur(cx, "Catégorie de faction")["modeles"]] == ["Faction"]
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.separer_propriete("Lieu", "Catégorie", "Catégorie de faction")
    e.regler_liens("Faction", {"champ:Catégorie": "facultatif"})  # la partagée revient : pas de collision d'identifiant
    assert len(objets.valeur(cx, "Catégorie")["modeles"]) == 2


def test_rangees_dans_les_catalogues_et_relues(cx, tmp_path):
    ed.Edition(cx, "Kothor").creer_propriete("Population", "nombre")
    cx.commit()
    dossier = tmp_path / "donnees"
    donnees.ecrire(cx, dossier)
    lignes = [json.loads(x) for x in (dossier / "catalogues" / "propriete.jsonl").read_text().splitlines()]
    assert {"code": "Population", "id": "pr:Population", "libelle": "Population", "nature": "nombre",
            "unite": None} in lignes
    relue = donnees.lire(dossier)
    assert relue.execute("SELECT nature FROM propriete WHERE code='Population'").fetchone()[0] == "nombre"
    # données d'avant (sans propriete.jsonl) : les valeurs sont reprises des champs
    (dossier / "catalogues" / "propriete.jsonl").unlink()
    ancienne = donnees.lire(dossier)
    assert ancienne.execute("SELECT nature FROM propriete WHERE code='début'").fetchone()[0] == "date"


def test_commande_propriete(cx, tmp_path):
    cx.commit()
    base = cx.execute("PRAGMA database_list").fetchone()[2]
    cx.close()

    def lancer(*args):
        return subprocess.run([sys.executable, "-m", "omnipotent", "--base", base, "--donnees", str(tmp_path / "rien"),
                               *args], capture_output=True, text=True, check=False)
    r = lancer("propriete", "Population", "--creer", "nombre")
    assert r.returncode == 0, r.stderr
    assert "Propriété créée" in r.stdout and "Déclarée sur aucun modèle" in r.stdout
    r = lancer("propriete")
    assert "Population (Population) : nombre, 0 modèle(s)" in r.stdout
    r = lancer("propriete", "début")
    assert "Événement" in r.stdout and "date" in r.stdout
