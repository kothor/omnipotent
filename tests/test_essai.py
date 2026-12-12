"""Essayer une PR avant de la fusionner : liste des PR ouvertes, version d'essai sur une copie de la base."""

import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import essai as es
from omnipotent.api import creer_app, version_code
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
CODE = ICI.parent


def git(dossier, *args):
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t",
                           *args], cwd=dossier, check=True, capture_output=True, text=True).stdout


def port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def depots(tmp_path):
    """Un « GitHub » local (dépôt nu) avec main, une PR fusionnée (#1) et une PR ouverte (#7) qui
    contient le code actuel ; et le dossier du code de Kothor, cloné depuis lui."""
    travail = tmp_path / "travail"
    travail.mkdir()
    shutil.copytree(CODE / "omnipotent", travail / "omnipotent",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(CODE / "pyproject.toml", travail / "pyproject.toml")
    git(travail, "init", "-q", "-b", "main")
    git(travail, "add", "-A")
    git(travail, "commit", "-q", "-m", "main")
    nu = tmp_path / "github.git"
    git(tmp_path, "init", "-q", "--bare", str(nu))
    git(travail, "push", "-q", str(nu), "main", "main:refs/pull/1/head")
    (travail / "omnipotent" / "nouveau.py").write_text("# changement de la PR 7\n", encoding="utf-8")
    git(travail, "add", "-A")
    git(travail, "commit", "-q", "-m", "PR 7")
    git(travail, "push", "-q", str(nu), "HEAD:refs/pull/7/head")
    code = tmp_path / "omnipotent"
    git(tmp_path, "clone", "-q", str(nu), str(code))
    return code


def test_depot_github():
    assert es.depot_github("https://github.com/kothor/omnipotent.git") == ("kothor", "omnipotent")
    assert es.depot_github("git@github.com:kothor/omnipotent.git") == ("kothor", "omnipotent")
    assert es.depot_github("https://github.com/kothor/omnipotent") == ("kothor", "omnipotent")
    assert es.depot_github("/tmp/depot.git") is None


def test_liste_depuis_github_avec_les_identifiants_de_git(depots, monkeypatch):
    git(depots, "remote", "set-url", "origin", "https://github.com/kothor/omnipotent.git")
    monkeypatch.setattr(es, "jeton", lambda code: "jeton-de-git")
    appels = []

    def api(chemin, jeton):
        appels.append((chemin, jeton))
        return [{"number": 30, "title": "Essayer une PR", "user": {"login": "kothor"},
                 "updated_at": "2026-12-12T22:00:00Z", "draft": False}]

    r = es.prs_ouvertes(depots, api)
    assert r["complet"] and r["prs"] == [{"numero": 30, "titre": "Essayer une PR", "auteur": "kothor",
                                          "maj": "2026-12-12T22:00:00Z", "brouillon": False}]
    assert appels[0][0].startswith("/repos/kothor/omnipotent/pulls?state=open") and appels[0][1] == "jeton-de-git"


def test_jeton_lu_par_git_credential(tmp_path, monkeypatch):
    aide = tmp_path / "aide.py"
    aide.write_text("import sys\nsys.stdin.read()\nprint('username=kothor')\nprint('password=gho_secret')\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "credential.helper", f"!{Path(sys.executable).as_posix()} {aide.as_posix()}")
    assert es.jeton(tmp_path) == "gho_secret"


def test_repli_sans_github_retire_les_pr_fusionnees(depots):
    # l'adresse est celle de GitHub, mais git va en fait chercher dans le dépôt local
    nu = git(depots, "config", "--get", "remote.origin.url").strip()
    git(depots, "remote", "set-url", "origin", "https://github.com/kothor/omnipotent.git")
    git(depots, "config", f"url.{Path(nu).as_posix()}.insteadOf", "https://github.com/kothor/omnipotent.git")

    def api(chemin, jeton):
        raise urllib.error.URLError("pas d'internet")

    r = es.prs_ouvertes(depots, api)
    assert [p["numero"] for p in r["prs"]] == [7]  # la #1 est déjà dans main
    assert not r["complet"] and "pas d'internet" in r["remarque"]


def attendre(essais, statut, delai=120):
    fin = time.monotonic() + delai
    while essais.etat["statut"] not in (statut, "erreur") and time.monotonic() < fin:
        time.sleep(0.3)
    assert essais.etat["statut"] == statut, essais.etat


def http(url, methode="GET", corps=None):
    req = urllib.request.Request(url, method=methode, data=json.dumps(corps).encode() if corps else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def adresse_github(depots):
    """L'adresse est celle de GitHub, mais git va en fait chercher dans le dépôt local."""
    nu = git(depots, "config", "--get", "remote.origin.url").strip()
    git(depots, "remote", "set-url", "origin", "https://github.com/kothor/omnipotent.git")
    git(depots, "config", f"url.{Path(nu).as_posix()}.insteadOf", "https://github.com/kothor/omnipotent.git")


def faux_github(chemin, jeton):
    if chemin.endswith("/pulls/7"):
        return {"number": 7, "body": "Résumé.\n\n## À tester\n\n1. Ouvrir **Makhno**.\n\n## Tests\n\n8/8"}
    if "/issues/7/comments" in chemin:
        return [{"user": {"login": "kothor"}, "created_at": "2026-12-12T23:00:00Z", "body": "Merci"},
                {"user": {"login": "kothor"}, "created_at": "2026-12-12T23:10:00Z",
                 "body": "**À tester**\n- Aussi la corbeille"}]
    raise urllib.error.URLError("inattendu : " + chemin)


def test_section_a_tester():
    assert es.section_a_tester("x\n## À tester\n1. Un\n2. Deux\n\n## Texte proposé\nfin") == "1. Un\n2. Deux"
    assert es.section_a_tester("### a tester :\n- Un\n#### sous-titre gardé\n- Deux\n## Fin") == \
        "- Un\n#### sous-titre gardé\n- Deux"
    assert es.section_a_tester("**À tester**\r\n- Un\r\n## Fin") == "- Un"
    assert es.section_a_tester("## À tester\n- Jusqu'au bout") == "- Jusqu'au bout"
    assert es.section_a_tester("Rien à tester ici") == "" and es.section_a_tester(None) == ""


def test_a_tester_lu_dans_la_description_et_les_commentaires(depots, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    assert es.a_tester(depots, 7, faux_github) == [
        {"source": "Description de la PR", "texte": "1. Ouvrir **Makhno**."},
        {"source": "Commentaire de kothor (2026-12-12)", "texte": "- Aussi la corbeille"}]

    def hors_ligne(chemin, jeton):
        raise urllib.error.URLError("pas d'internet")

    assert es.a_tester(depots, 7, hors_ligne) == []  # l'essai s'ouvre quand même, sans la rubrique


def test_essai_sur_une_copie_puis_fermeture(depots, tmp_path, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    avant = base.read_bytes()
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github)
    try:
        assert essais.lancer(7, "Titre de la PR")
        attendre(essais, "lance")
        dossier = depots / "essais" / "pr-7"
        assert (dossier / "omnipotent" / "nouveau.py").exists()  # le code de la PR, pas celui de main
        assert not (depots / "omnipotent" / "nouveau.py").exists()  # le code normal n'a pas bougé
        e = http(essais.url + "api/etat")
        assert e["essai"] == {"numero": 7, "titre": "Titre de la PR", "retour": "http://127.0.0.1:8765/",
                              "a_tester": es.a_tester(depots, 7, faux_github)}  # affiché dans le bandeau
        assert len(e["essai"]["a_tester"]) == 2
        assert e["version"] != version_code()  # c'est bien le code de la PR qui tourne
        assert e["synchro"] is False and Path(e["base"]) == dossier / "omnipotent.db"  # rien ne se synchronise
        o = http(essais.url + "api/chercher?q=makhno")[0]["id"]
        http(essais.url + f"api/objets/{o}", "PATCH", {"ajout_note": "Modifié pendant l'essai."})
        assert "Modifié pendant l'essai." in http(essais.url + f"api/objets/{o}")["note"]
    finally:
        assert essais.fermer()
    assert base.read_bytes() == avant  # la vraie base n'a pas été touchée
    assert essais.etat == {"statut": "aucun"} and list((depots / "essais").iterdir()) == []
    with pytest.raises(OSError):
        http(essais.url + "api/etat")
    assert git(depots, "for-each-ref", "refs/omnipotent-essai/") == ""


def test_essai_d_une_pr_inconnue_signale_l_erreur(depots, tmp_path):
    base = tmp_path / "vraie.db"
    ouvrir(base)
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre())
    essais.lancer(99)
    attendre(essais, "erreur")
    assert "pull/99" in essais.etat["erreur"]


def test_bandeau_seulement_dans_la_version_d_essai(tmp_path, monkeypatch):
    base = tmp_path / "b.db"
    ouvrir(base)
    normal = TestClient(creer_app(base))
    assert normal.get("/api/etat").json()["essai"] is None
    assert normal.post("/api/essais/fermer").status_code == 400  # pas de gestion d'essai : message clair
    monkeypatch.setenv(es.VARIABLE, json.dumps({"numero": 5, "titre": "T", "retour": "http://x/"}))
    assert TestClient(creer_app(base)).get("/api/etat").json()["essai"]["numero"] == 5


class FauxEssais:
    def __init__(self):
        self.etat = {"statut": "aucun"}
        self.fermes = 0
        self.lances = []

    def lister(self):
        return {"prs": [{"numero": 3, "titre": "x"}], "complet": True, "remarque": ""}

    def lancer(self, numero, titre="", copier=None):
        self.lances.append((numero, titre, copier))
        return True

    def fermer(self):
        self.fermes += 1
        return True


def test_api_des_essais_et_quitter_ferme_l_essai(tmp_path):
    base = tmp_path / "b.db"
    ouvrir(base)
    faux = FauxEssais()
    arrets = []
    c = TestClient(creer_app(base, essais=faux, arreter=lambda: arrets.append(1)))
    assert c.get("/api/etat").json()["essais"] == {"statut": "aucun"}
    assert c.get("/api/essais/prs").json()["prs"][0]["numero"] == 3
    assert c.post("/api/essais/lancer", json={"numero": 3, "titre": "x"}).json() == {"lance": True}
    _, _, copier = faux.lances[0]
    copier(base, tmp_path / "copie.db")  # copie faite hors synchronisation
    assert ouvrir(tmp_path / "copie.db").execute("PRAGMA user_version").fetchone()[0] > 0
    c.post("/api/arreter")
    from tests.test_api import _attendre_que
    _attendre_que(lambda: arrets == [1])  # le ménage de fin se fait juste après la réponse
    assert faux.fermes == 1
