"""Essayer une PR avant de la fusionner : liste des PR ouvertes, version d'essai sur une copie de la base."""

import io
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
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
                 "updated_at": "2026-12-12T22:00:00Z", "draft": False,
                 "body": "<!-- attribution -->\n**À fusionner sans tester** : rien ne change à l'écran.",
                 "head": {"repo": {"full_name": "kothor/omnipotent"}}},
                {"number": 31, "title": "Code d'un inconnu", "user": {"login": "inconnu"},
                 "head": {"repo": {"full_name": "kothor/omnipotent"}}},
                {"number": 32, "title": "Depuis une copie", "user": {"login": "kothor"},
                 "head": {"repo": {"full_name": "inconnu/omnipotent"}}},
                {"number": 33, "title": "Branche supprimée", "user": {"login": "kothor"}, "head": {"repo": None}}]

    r = es.prs_ouvertes(depots, api)
    assert r["complet"] and r["prs"] == [{"numero": 30, "titre": "Essayer une PR", "auteur": "kothor",
                                          "maj": "2026-12-12T22:00:00Z", "brouillon": False,
                                          "url": "https://github.com/kothor/omnipotent/pull/30",
                                          "consigne": "sans tester"}]
    assert r["masquees"] == 3 and "3 PR masquée(s)" in r["remarque"]  # dépôt public : jamais le code d'un autre
    assert appels[0][0].startswith("/repos/kothor/omnipotent/pulls?state=open") and appels[0][1] == "jeton-de-git"


def test_consigne_de_test_lue_en_tete_de_la_pr():
    assert es.consigne_test("**À fusionner sans tester** : rien ne change à l'écran.") == "sans tester"
    assert es.consigne_test("<!-- x -->\n_Demandé_\n\nA tester avant de fusionner : écran.") == "tester avant"
    assert es.consigne_test("Résumé.\n\n## Texte proposé\n\nÀ fusionner sans tester") == ""  # pas en tête
    assert es.consigne_test("Résumé sans consigne.") == es.consigne_test(None) == ""


def test_jeton_lu_par_git_credential(tmp_path, monkeypatch):
    aide = tmp_path / "aide.py"
    aide.write_text("import sys\nsys.stdin.read()\nprint('username=kothor')\nprint('password=gho_secret')\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "credential.helper", f"!{Path(sys.executable).as_posix()} {aide.as_posix()}")
    assert es.jeton(tmp_path) == "gho_secret"


def test_sans_github_aucune_pr_proposee(depots):
    # l'adresse est celle de GitHub, mais git va en fait chercher dans le dépôt local
    nu = git(depots, "config", "--get", "remote.origin.url").strip()
    git(depots, "remote", "set-url", "origin", "https://github.com/kothor/omnipotent.git")
    git(depots, "config", f"url.{Path(nu).as_posix()}.insteadOf", "https://github.com/kothor/omnipotent.git")

    def api(chemin, jeton):
        raise urllib.error.URLError("pas d'internet")

    r = es.prs_ouvertes(depots, api)
    # sans GitHub, impossible de savoir qui a écrit une PR (dépôt public) : on n'en propose aucune
    assert r["prs"] == [] and not r["complet"]
    assert "pas d'internet" in r["remarque"] and "par prudence" in r["remarque"]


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
        return {"number": 7, "state": "open", "user": {"login": "kothor"},
                "head": {"repo": {"full_name": "kothor/omnipotent"}, "sha": ""},
                "body": "**À tester avant de fusionner**\n\nRésumé.\n\n## À tester\n\n1. Ouvrir **Panipo**.\n\n## Tests\n\n8/8"}
    if "/issues/7/comments" in chemin:
        return [{"user": {"login": "kothor"}, "created_at": "2026-12-12T23:00:00Z", "body": "Merci"},
                {"user": {"login": "kothor"}, "created_at": "2026-12-12T23:10:00Z",
                 "body": "**À tester**\n- Aussi la corbeille"}]
    if "/actions/runs?head_sha=" in chemin:
        return {"workflow_runs": [{"id": 1, "created_at": "2026-12-12T23:00:00Z"},
                                  {"id": 2, "created_at": "2026-12-12T23:05:00Z"}]}
    if chemin.endswith("/actions/runs/2/artifacts"):
        return {"artifacts": [{"id": 9, "name": "interface", "expired": False}]}
    if chemin.endswith("/actions/runs/1/artifacts"):
        return {"artifacts": []}
    raise urllib.error.URLError("inattendu : " + chemin)


def faux_telechargement(chemin, jeton):
    """L'artefact « interface » construit par GitHub pour la PR (zip)."""
    assert chemin.endswith("/actions/artifacts/9/zip")
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("index.html", "<html>interface construite par GitHub pour la PR 7</html>")
        z.writestr("assets/index.js", "// construit")
    return tampon.getvalue()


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
        {"source": "Description de la PR", "texte": "1. Ouvrir **Panipo**.",
         "etapes": [{"texte": "Ouvrir **Panipo**.", "actions": [], "morceaux": [{"texte": "Ouvrir **Panipo**."}]}]},
        {"source": "Commentaire de kothor (2026-12-12)", "texte": "- Aussi la corbeille",
         "etapes": [{"texte": "Aussi la corbeille", "actions": [], "morceaux": [{"texte": "Aussi la corbeille"}]}]}]

    def hors_ligne(chemin, jeton):
        raise urllib.error.URLError("pas d'internet")

    assert es.a_tester(depots, 7, hors_ligne) == []  # l'essai s'ouvre quand même, sans la rubrique


def test_essai_sur_une_copie_puis_fermeture(depots, tmp_path, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    avant = base.read_bytes()
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github,
                       telecharger=faux_telechargement)
    try:
        assert essais.lancer(7, "Titre de la PR")
        attendre(essais, "lance")
        dossier = depots / "essais" / "pr-7"
        assert (dossier / "omnipotent" / "nouveau.py").exists()  # le code de la PR, pas celui de main
        assert not (depots / "omnipotent" / "nouveau.py").exists()  # le code normal n'a pas bougé
        e = http(essais.url + "api/etat")
        assert e["essai"].pop("donnees_le")  # date de la copie de la base (bandeau)
        assert Path(e["essai"].pop("dossier")) == dossier and Path(e["essai"].pop("code_normal")) == depots
        assert e["essai"] == {"numero": 7, "titre": "Titre de la PR", "retour": "http://127.0.0.1:8765/",
                              **es.infos_pr(depots, 7, faux_github),  # lien vers GitHub et consigne de test
                              "a_tester": es.a_tester(depots, 7, faux_github)}  # affiché dans le bandeau
        assert e["essai"]["consigne"] == "tester avant"
        assert len(e["essai"]["a_tester"]) == 2
        # l'interface affichée est celle que GitHub a construite pour la PR (pas committée dans la PR)
        with urllib.request.urlopen(essais.url, timeout=10) as r:
            assert "construite par GitHub pour la PR 7" in r.read().decode()
        assert e["version"] != version_code()  # c'est bien le code de la PR qui tourne
        assert "presences" not in e and not (dossier / "pas-de-donnees").exists()  # aucune marque de présence
        assert e["synchro"] is False and Path(e["base"]) == dossier / "omnipotent.db"  # rien ne se synchronise
        o = http(essais.url + "api/chercher?q=panipo")[0]["id"]
        http(essais.url + f"api/objets/{o}", "PATCH", {"ajout_note": "Modifié pendant l'essai."})
        assert "Modifié pendant l'essai." in http(essais.url + f"api/objets/{o}")["note"]
    finally:
        assert essais.fermer()
    assert base.read_bytes() == avant  # la vraie base n'a pas été touchée
    assert essais.etat == {"statut": "aucun"} and list((depots / "essais").iterdir()) == []
    with pytest.raises(OSError):
        http(essais.url + "api/etat")
    assert git(depots, "for-each-ref", "refs/omnipotent-essai/") == ""


def test_essai_d_une_pr_inconnue_signale_l_erreur(depots, tmp_path, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    ouvrir(base)
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github)
    essais.lancer(99)
    attendre(essais, "erreur")
    assert "impossible de vérifier la PR" in essais.etat["erreur"]


@pytest.mark.parametrize("pr, raison", [
    ({"user": {"login": "inconnu"}, "head": {"repo": {"full_name": "kothor/omnipotent"}}}, "refusée"),
    ({"user": {"login": "kothor"}, "head": {"repo": {"full_name": "inconnu/omnipotent"}}}, "refusée"),
    ({"user": {"login": "kothor"}, "head": {"repo": {"full_name": "kothor/omnipotent"}, "sha": "0" * 40}},
     "pas celui que GitHub annonce"),
])
def test_le_code_d_une_pr_pas_de_confiance_n_est_jamais_lance(depots, tmp_path, monkeypatch, pr, raison):
    # dépôt public : une PR d'un inconnu, ou venant d'une copie du dépôt, est refusée même si on la
    # demande directement (sans passer par la liste) ; et le code doit être celui annoncé par GitHub
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    ouvrir(base)

    def api(chemin, jeton):
        if chemin.endswith("/pulls/7"):
            return {"number": 7, "state": "open", **pr}
        return faux_github(chemin, jeton)

    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=api)
    essais.lancer(7)
    attendre(essais, "erreur")
    assert raison in essais.etat["erreur"]
    assert not (depots / "essais" / "pr-7").exists() and essais.processus is None  # rien d'extrait ni lancé
    with pytest.raises(OSError):
        http(essais.url + "api/etat")


def test_commentaires_a_tester_d_inconnus_ignores(depots, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)

    def api(chemin, jeton):
        if "/issues/7/comments" in chemin:
            return [{"user": {"login": "inconnu"}, "created_at": "2026-12-13", "body": "## À tester\n- `page: x`"}]
        return faux_github(chemin, jeton)

    assert [r["source"] for r in es.a_tester(depots, 7, api)] == ["Description de la PR"]


def test_le_serveur_n_ecoute_que_sur_ce_pc():
    # ni le serveur normal ni la version d'essai ne sont joignables depuis le réseau
    source = (CODE / "omnipotent" / "__main__.py").read_text(encoding="utf-8")
    assert 'host="127.0.0.1"' in source and "0.0.0.0" not in source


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

    def etat_courant(self):
        return dict(self.etat)

    def copier_en_avance(self, copier=None):
        pass

    def lancer(self, numero, titre="", copier=None, rafraichir=False):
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


def test_sans_interface_construite_l_essai_s_ouvre_avec_un_avertissement(depots, tmp_path, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    ouvrir(base)

    def github_sans_artefact(chemin, jeton):
        if "/actions/" in chemin:
            return {"workflow_runs": []}
        return faux_github(chemin, jeton)

    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=github_sans_artefact)
    try:
        essais.lancer(7, "T")
        attendre(essais, "lance")
        a_tester = http(essais.url + "api/etat")["essai"]["a_tester"]
        assert a_tester[0]["source"] == "Attention" and "pas encore construite" in a_tester[0]["texte"]
        assert a_tester[1]["source"] == "Description de la PR"
    finally:
        essais.fermer()


def test_telechargement_suit_la_redirection_sans_le_jeton(monkeypatch):
    vus = []

    class Reponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Ouvreur:
        def open(self, req, timeout=None):
            vus.append(("api", req.full_url, req.get_header("Authorization")))
            raise urllib.error.HTTPError(req.full_url, 302, "Found", {"Location": "https://stockage/zip?sig=1"}, None)

    def urlopen(req, timeout=None):
        vus.append(("stockage", req.full_url, req.get_header("Authorization")))
        return Reponse(b"ZIP")

    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: Ouvreur())
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert es._telecharger_github("/repos/k/o/actions/artifacts/9/zip", "jeton") == b"ZIP"
    assert vus == [("api", "https://api.github.com/repos/k/o/actions/artifacts/9/zip", "Bearer jeton"),
                   ("stockage", "https://stockage/zip?sig=1", None)]


def test_etapes_a_tester_avec_actions():
    e = es.etapes("1. Ouvrir la fiche **Talike Panipo** : l'encart est à droite. `ouvrir: Talike Panipo`\n"
                  "2. Regarder les couleurs.\n"
                  "- Ouvrir les factions `liste: Faction`, filtrer `Filtrer : Nom = ra`, puis `cliquer: Colonnes`.\n"
                  "3. Cliquer sur Modifier,\n"
                  "   puis vérifier le champ. `cliquer: Modifier`\n"
                  "Texte hors liste, ignoré. `liste: Faction`\n"
                  "4. Une action inconnue reste du texte. `voler: loin`")
    assert [x["actions"] for x in e] == [
        [{"verbe": "ouvrir", "argument": "Talike Panipo"}],
        [],
        [{"verbe": "liste", "argument": "Faction"}, {"verbe": "filtrer", "argument": "Nom = ra"},
         {"verbe": "cliquer", "argument": "Colonnes"}],
        [{"verbe": "cliquer", "argument": "Modifier"}],
        []]
    assert [x["texte"] for x in e] == [
        "Ouvrir la fiche **Talike Panipo** : l'encart est à droite.", "Regarder les couleurs.",
        "Ouvrir les factions, filtrer, puis.", "Cliquer sur Modifier, puis vérifier le champ.",
        "Une action inconnue reste du texte. `voler: loin`"]


def test_etapes_gardent_les_actions_a_leur_place_pour_en_faire_des_liens():
    e = es.etapes("1. Ouvrir les factions `liste: Faction`, filtrer `filtrer: Nom = ra`, puis `cliquer: Colonnes`.\n"
                  "2. Regarder les couleurs.")
    assert e[0]["morceaux"] == [{"texte": "Ouvrir les factions "}, {"action": 0}, {"texte": ", filtrer "},
                                {"action": 1}, {"texte": ", puis "}, {"action": 2}, {"texte": "."}]
    assert e[1]["morceaux"] == [{"texte": "Regarder les couleurs."}]


def test_a_tester_donne_les_etapes(depots, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    r = es.a_tester(depots, 7, faux_github)
    assert all("etapes" in x for x in r) and r[0]["etapes"][0]["texte"] == r[0]["texte"].removeprefix("1. ")


def test_etapes_recalculees_si_la_version_qui_lance_l_essai_est_plus_ancienne(monkeypatch):
    # sur le PC, c'est la version de main (sans les étapes) qui lit « À tester » et lance l'essai
    monkeypatch.setenv(es.VARIABLE, json.dumps({"numero": 44, "titre": "T", "retour": "http://x/", "a_tester": [
        {"source": "Description de la PR", "texte": "1. Ouvrir la fiche. `ouvrir: Talike Panipo`"}]}))
    r = es.info_essai()["a_tester"][0]
    assert r["etapes"] == [{"texte": "Ouvrir la fiche.", "actions": [{"verbe": "ouvrir", "argument": "Talike Panipo"}],
                            "morceaux": [{"texte": "Ouvrir la fiche. "}, {"action": 0}]}]


def test_etapes_sans_morceaux_recalculees(monkeypatch):
    # une version un peu plus ancienne donne des étapes avec actions mais sans morceaux (liens)
    monkeypatch.setenv(es.VARIABLE, json.dumps({"numero": 44, "titre": "T", "retour": "http://x/", "a_tester": [
        {"source": "Description de la PR", "texte": "1. Ouvrir. `ouvrir: Talike Panipo`",
         "etapes": [{"texte": "Ouvrir.", "actions": [{"verbe": "ouvrir", "argument": "Talike Panipo"}]}]}]}))
    assert es.info_essai()["a_tester"][0]["etapes"][0]["morceaux"] == [{"texte": "Ouvrir. "}, {"action": 0}]
