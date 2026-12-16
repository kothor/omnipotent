"""Valeurs partagées (Kothor, 16/12) : une valeur (Date, Fin, En cours, url…) est définie une fois, avec son nom
général et son type, puis réutilisée par les modèles. Tout modèle peut la recevoir (comme un classement) ; son
nom dans un modèle peut différer ; deux modèles ne peuvent pas lui donner deux types."""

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


def test_une_definition_par_valeur_reprise_des_champs(cx):
    lignes = cx.execute("SELECT code, nature FROM valeur_def").fetchall()
    codes = [c.casefold() for c, _ in lignes]
    assert len(codes) == len(set(codes))
    assert dict(lignes)["début"] == "date"
    champs = {c.casefold() for (c,) in cx.execute("SELECT code FROM champ")}
    assert champs <= set(codes)  # chaque champ d'un modèle a sa valeur


def test_tout_modele_recoit_une_valeur_par_sa_regle(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_valeur("Population", "nombre", "Population")
    assert _prop(modeles.modele(cx, "Faction"), "champ:Population")["fiches"] == 0  # proposée, comme un axe
    e.regler_liens("Faction", {"champ:Population": "facultatif"})
    assert cx.execute("SELECT nature FROM champ WHERE code='Population' AND type_id='type:Faction'").fetchone()[0] \
        == "nombre"
    f = e.creer("Faction", "Faction peuplée", champs={"Population": "1200"})
    assert ed.fiche(cx, f)["champs"]
    page = objets.valeur(cx, "Population")
    assert [m["type"] for m in page["modeles"]] == ["Faction"] and page["fiches"] == 1


def test_une_valeur_d_un_autre_modele_se_saisit_sans_la_recreer(cx):
    e = ed.Edition(cx, "Kothor")
    e.modifier("Talike Panipo", champs={"url": "https://exemple.org/talike"})  # url : déclarée pour Source
    assert cx.execute("SELECT count(*) FROM valeur_def WHERE code='url'").fetchone()[0] == 1
    assert "Personnage" in [m["type"] for m in objets.valeur(cx, "url")["modeles"]]


def test_un_seul_type_par_valeur(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="de type date"):
        e.creer_champ("Faction", "début", "texte")
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.creer_valeur("début", "texte")


def test_nom_general_et_nom_dans_un_modele(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_valeur("pop", "nombre")
    e.renommer_valeur("pop", "Population")
    assert _prop(modeles.modele(cx, "Faction"), "champ:pop")["libelle"] == "Population"
    e.renommer_champ("Événement", "début", "Date")
    assert _prop(modeles.modele(cx, "Événement"), "champ:début")["libelle"] == "Date"
    general = objets.valeur(cx, "début")["libelle"]
    assert general != "Date" and _prop(modeles.modele(cx, "Faction"), "champ:début")["libelle"] == general


def test_rangees_dans_les_catalogues_et_relues(cx, tmp_path):
    ed.Edition(cx, "Kothor").creer_valeur("Population", "nombre")
    cx.commit()
    dossier = tmp_path / "donnees"
    donnees.ecrire(cx, dossier)
    lignes = [json.loads(x) for x in (dossier / "catalogues" / "valeur_def.jsonl").read_text().splitlines()]
    assert {"code": "Population", "id": "vd:Population", "libelle": "Population", "nature": "nombre",
            "unite": None, "calcul": None} in lignes  # calcul : seulement pour une valeur calculée
    relue = donnees.lire(dossier)
    assert relue.execute("SELECT nature FROM valeur_def WHERE code='Population'").fetchone()[0] == "nombre"
    # données d'avant (sans valeur_def.jsonl) : les valeurs sont reprises des champs
    (dossier / "catalogues" / "valeur_def.jsonl").unlink()
    ancienne = donnees.lire(dossier)
    assert ancienne.execute("SELECT nature FROM valeur_def WHERE code='début'").fetchone()[0] == "date"


def test_commande_valeur(cx, tmp_path):
    cx.commit()
    base = cx.execute("PRAGMA database_list").fetchone()[2]
    cx.close()

    def lancer(*args):
        return subprocess.run([sys.executable, "-m", "omnipotent", "--base", base, "--donnees", str(tmp_path / "rien"),
                               *args], capture_output=True, text=True, check=False)
    r = lancer("valeur", "Population", "--creer", "nombre")
    assert r.returncode == 0, r.stderr
    assert "Valeur créée" in r.stdout and "Déclarée sur aucun modèle" in r.stdout
    r = lancer("valeur")
    assert "Population (Population) : nombre, 0 modèle(s)" in r.stdout
    r = lancer("valeur", "début")
    assert "Événement" in r.stdout and "date" in r.stdout
