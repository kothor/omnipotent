"""Panneau « Tests » : « Ouvrir un environnement de test » lance la version actuelle d'omnipotent (sans PR, rien à
télécharger) sur une copie de la base, comme un essai de PR (Kothor, 17/12)."""

import json
import urllib.error
from pathlib import Path

from omnipotent import essai as es
from omnipotent.base import ouvrir
from omnipotent.mise_a_jour import MiseAJour
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from tests.test_essai import ICI, adresse_github, attendre, git, http, port_libre
from tests.test_essai import depots as _depots

depots = _depots  # la fixture des dépôts « GitHub » de test_essai


def sans_github(chemin, jeton):
    raise urllib.error.URLError("l'environnement de test ne doit rien demander à GitHub : " + chemin)


def sans_telechargement(chemin, jeton):
    raise AssertionError("l'environnement de test ne télécharge rien : " + chemin)


def test_environnement_de_test_version_actuelle_sur_une_copie(depots, tmp_path, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    avant = base.read_bytes()
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=sans_github,
                       telecharger=sans_telechargement)
    try:
        assert essais.lancer(es.ENVIRONNEMENT_TEST)
        attendre(essais, "lance")
        assert essais.etat["numero"] == 0
        dossier = depots / "essais" / "test"
        e = http(essais.url + "api/etat")
        assert e["essai"]["numero"] == 0 and e["essai"]["a_tester"] == [] and e["essai"]["donnees_le"]
        assert Path(e["essai"]["dossier"]) == dossier and Path(e["essai"]["code_normal"]) == depots
        assert Path(e["base"]) == dossier / "omnipotent.db" and e["synchro"] is False  # copie, rien ne se synchronise
        assert not (dossier / "omnipotent").exists()  # aucun code téléchargé : c'est le code normal qui tourne
        assert git(depots, "for-each-ref", "refs/omnipotent-essai/") == ""
        assert not (depots / "copies-temoins").exists()  # rien d'écrit dans le dossier du code normal
        o = http(essais.url + "api/chercher?q=panipo")[0]["id"]
        http(essais.url + f"api/objets/{o}", "PATCH", {"ajout_note": "Modifié dans le test."})
        # la version normale redémarre : elle retrouve l'environnement de test qui tourne encore
        autre = es.Essais(depots, base, "http://127.0.0.1:8765/", port=essais.port, api=sans_github)
        assert autre.retrouver() and autre.etat["numero"] == 0
        assert essais._numero_en_marche() == 0
    finally:
        assert essais.fermer()
    assert base.read_bytes() == avant  # la vraie base n'a pas été touchée
    assert [d for d in (depots / "essais").iterdir() if d.is_dir()] == []


def test_lieux_d_une_version_d_essai(tmp_path, monkeypatch):
    code = tmp_path / "dossier" / "omnipotent"
    # essai d'une PR lancé par une version plus ancienne : le code est dans essais/pr-N
    monkeypatch.setenv(es.VARIABLE, json.dumps({"numero": 7}))
    assert es.lieux_essai(code / "essais" / "pr-7") == (code / "essais" / "pr-7", tmp_path / "dossier")
    # environnement de test : le code normal tourne, base et copies témoins dans essais/test
    monkeypatch.setenv(es.VARIABLE, json.dumps({"numero": 0, "dossier": str(code / "essais" / "test"),
                                                "code_normal": str(code)}))
    assert es.lieux_essai(code) == (code / "essais" / "test", tmp_path / "dossier")


def test_noms_et_risque_de_mise_a_jour(tmp_path):
    assert es.nom_essai(0) == "l'environnement de test" and es.nom_essai(12) == "la PR #12"

    class Faux:
        def __init__(self, numero):
            self.etat = {"statut": "lance", "numero": numero}

    m = MiseAJour(tmp_path, ["x"], version="v")
    assert m.risques(Faux(0)) == ["l'environnement de test est ouvert : il sera fermé"]
    assert m.risques(Faux(12)) == ["un essai de la PR #12 est ouvert : il sera fermé"]
