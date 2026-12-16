"""Mise à jour du code depuis l'interface : après « Synchroniser », une PR fusionnée sur GitHub est annoncée
(« Nouvelle version d'omnipotent disponible »), prise (git merge --ff-only), et la nouvelle version est
relancée en arrière-plan ; la page se recharge seule. Ce qui pourrait gêner est annoncé avant."""

import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.mise_a_jour import ErreurMiseAJour, MiseAJour
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import envoyer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


def git(dossier, *args) -> str:
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          cwd=dossier, check=True, capture_output=True, text=True).stdout


def ecrire(dossier: Path, chemin: str, texte: str) -> None:
    f = dossier / chemin
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(texte, encoding="utf-8")


def fusionner_pr(dev: Path, numero: int, titre: str, fichiers: dict[str, str]) -> None:
    """Comme le bouton vert de GitHub : une branche, puis « Merge pull request #N » dans main, envoyé."""
    git(dev, "checkout", "-q", "-b", f"pr-{numero}")
    for chemin, texte in fichiers.items():
        ecrire(dev, chemin, texte)
    git(dev, "add", "-A")
    git(dev, "commit", "-q", "-m", titre)
    git(dev, "checkout", "-q", "main")
    git(dev, "merge", "-q", "--no-ff", f"pr-{numero}", "-m",
        f"Merge pull request #{numero} from kothor/claude/pr-{numero}\n\n{titre}")
    git(dev, "push", "-q", "origin", "main")


def construire_interface(dev: Path, texte: str) -> None:
    """Comme l'action « Après fusion » : l'interface construite rangée dans main."""
    ecrire(dev, "omnipotent/statique/index.html", texte)
    git(dev, "add", "-A")
    git(dev, "commit", "-q", "-m", "Interface construite et journal rangé (automatique, après fusion)")
    git(dev, "push", "-q", "origin", "main")


@pytest.fixture
def depots(tmp_path):
    """GitHub (dépôt nu), un poste de développement, et le dossier du code sur le PC de Kothor."""
    github, dev, pc = tmp_path / "github.git", tmp_path / "dev", tmp_path / "pc"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(github))
    git(tmp_path, "clone", "-q", str(github), str(dev))
    git(dev, "checkout", "-q", "-B", "main")
    ecrire(dev, "omnipotent/__init__.py", "")
    ecrire(dev, "omnipotent/coeur.py", "VERSION = 1\n")
    ecrire(dev, "omnipotent/statique/index.html", "<p>interface 1</p>")
    ecrire(dev, "interface/src/App.svelte", "<p>1</p>")
    ecrire(dev, "pyproject.toml", "[project]\nname = 'x'\n")
    git(dev, "add", "-A")
    git(dev, "commit", "-q", "-m", "début")
    git(dev, "push", "-q", "-u", "origin", "main")
    git(tmp_path, "clone", "-q", str(github), str(pc))
    return SimpleNamespace(github=github, dev=dev, pc=pc, tmp=tmp_path)


class Lanceur:
    """Remplace le lancement en arrière-plan de la nouvelle version : note la commande."""

    def __init__(self):
        self.lancees = []

    def __call__(self, commande, dossier):
        self.lancees.append((list(commande), Path(dossier)))


def maj(depots, lanceur=None) -> MiseAJour:
    return MiseAJour(depots.pc, ["python", "-m", "omnipotent", "interface", "--sans-navigateur"],
                     lancer_processus=lanceur or Lanceur())


def tete(dossier: Path, ref: str = "HEAD") -> str:
    return git(dossier, "rev-parse", ref).strip()


def test_une_pr_fusionnee_est_annoncee_sans_toucher_au_code(depots):
    m = maj(depots)
    assert m.regarder()["disponible"] is False  # rien de neuf
    avant = tete(depots.pc)
    fusionner_pr(depots.dev, 117, "Recharger l'appli après une mise à jour", {"omnipotent/coeur.py": "VERSION = 2\n"})
    fusionner_pr(depots.dev, 118, "Frise", {"omnipotent/frise.py": "X = 1\n"})
    e = m.regarder()
    assert e["disponible"] is True and e["changements"] == 4 and e["erreur"] == ""
    assert e["prs"] == [{"numero": 118, "titre": "Frise"},
                        {"numero": 117, "titre": "Recharger l'appli après une mise à jour"}]
    assert e["composants"] is False and e["en_preparation"] is False
    assert tete(depots.pc) == avant  # seulement téléchargé : le code du PC n'a pas bougé


def test_appliquer_avance_le_code_et_relance_la_nouvelle_version(depots):
    lanceur = Lanceur()
    m = maj(depots, lanceur)
    fusionner_pr(depots.dev, 117, "Recharger l'appli", {"omnipotent/coeur.py": "VERSION = 2\n"})
    m.regarder()
    r = m.appliquer()
    assert r["code"] == "relance" and [p["numero"] for p in r["prs"]] == [117]
    assert tete(depots.pc) == tete(depots.github, "main")
    assert (depots.pc / "omnipotent" / "coeur.py").read_text(encoding="utf-8") == "VERSION = 2\n"
    assert lanceur.lancees == [(["python", "-m", "omnipotent", "interface", "--sans-navigateur"], depots.pc)]
    assert m.etat["disponible"] is False and m.etat["relance"] is True


def test_rien_a_recharger_quand_le_code_lance_ne_change_pas(depots):
    lanceur = Lanceur()
    m = maj(depots, lanceur)
    fusionner_pr(depots.dev, 119, "Documentation", {"docs/aide.md": "aide\n"})
    m.regarder()
    assert m.appliquer()["code"] == "a-jour"
    assert lanceur.lancees == [] and tete(depots.pc) == tete(depots.github, "main")


def test_attend_que_github_ait_construit_l_interface(depots):
    m = maj(depots)
    fusionner_pr(depots.dev, 120, "Nouvel écran", {"interface/src/App.svelte": "<p>2</p>"})
    e = m.regarder()
    assert e["en_preparation"] is True
    with pytest.raises(ErreurMiseAJour, match="en préparation"):
        m.appliquer()
    construire_interface(depots.dev, "<p>interface 2</p>")
    assert m.regarder()["en_preparation"] is False
    assert m.appliquer()["code"] == "relance"
    assert (depots.pc / "omnipotent" / "statique" / "index.html").read_text(encoding="utf-8") == "<p>interface 2</p>"


def test_nouveaux_composants_annonces_puis_installes_apres_l_arret(depots):
    lanceur = Lanceur()
    m = maj(depots, lanceur)
    fusionner_pr(depots.dev, 121, "Nouvelle dépendance", {"pyproject.toml": "[project]\nname = 'y'\n"})
    assert m.regarder()["composants"] is True
    assert any("composants" in r for r in m.risques())
    m.appliquer()
    assert lanceur.lancees[0][0][-1] == "--installer-composants"


def test_un_essai_ouvert_est_un_risque():
    m = MiseAJour(ICI.parent, ["x"], lancer_processus=Lanceur(), version="v")
    assert m.risques(SimpleNamespace(etat={"statut": "aucun"})) == []
    assert m.risques(SimpleNamespace(etat={"statut": "lance", "numero": 112})) == [
        "un essai de la PR #112 est ouvert : il sera fermé"]


def test_code_modifie_sur_le_pc_empeche_la_mise_a_jour(depots):
    m = maj(depots)
    fusionner_pr(depots.dev, 122, "Correctif", {"omnipotent/coeur.py": "VERSION = 3\n"})
    ecrire(depots.pc, "omnipotent/coeur.py", "VERSION = 'à moi'\n")
    e = m.regarder()
    assert e["disponible"] is False and "modifiés sur ce PC" in e["erreur"] and "coeur.py" in e["erreur"]
    with pytest.raises(ErreurMiseAJour):
        m.appliquer()


def test_pas_d_internet_ne_gene_pas(depots):
    m = maj(depots)
    git(depots.pc, "remote", "set-url", "origin", str(depots.tmp / "introuvable.git"))
    e = m.regarder()
    assert e["disponible"] is False and e["erreur"].startswith("git fetch")


# par l'API (boutons « Synchroniser » et « Mettre à jour ») ----------------------------------------------------

@pytest.fixture
def appli(depots):
    """Interface avec des données synchronisées, et la mise à jour du code branchée sur les dépôts de test."""
    t = depots.tmp
    git(t, "init", "-q", "--bare", "-b", "main", str(t / "donnees.git"))
    git(t, "clone", "-q", str(t / "donnees.git"), str(t / "donnees"))
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "donnees", t / "pc.db", "Import initial")
    lanceur = Lanceur()
    m = maj(depots, lanceur)
    essais = SimpleNamespace(etat={"statut": "aucun"}, fermer=lambda: True)
    essais.etat_courant = lambda: dict(essais.etat)
    client = TestClient(creer_app(t / "pc.db", t / "donnees", mise_a_jour=m, essais=essais))
    return SimpleNamespace(client=client, lanceur=lanceur, essais=essais, maj=m)


def attendre(client) -> dict:
    for _ in range(300):
        etat = client.get("/api/etat").json()
        if not etat["travail"]["en_cours"]:
            return etat
        time.sleep(0.05)
    raise AssertionError("synchronisation sans fin")


def test_synchroniser_a_la_main_annonce_seulement_puis_bouton_mettre_a_jour(depots, appli):
    """Jamais de mise à jour toute seule, même par « Synchroniser » à la main sans rien qui gêne (Kothor, 15/12) :
    l'encadré et son bouton « Mettre à jour » apparaissent systématiquement."""
    fusionner_pr(depots.dev, 117, "Recharger l'appli", {"omnipotent/coeur.py": "VERSION = 2\n"})
    avant = tete(depots.pc)
    assert appli.client.post("/api/synchro", json={"mettre_a_jour": True}).json() == {"lance": True}
    etat = attendre(appli.client)
    assert "mise_a_jour" not in etat["travail"]["resultat"]
    assert etat["mise_a_jour"]["disponible"] is True and etat["mise_a_jour"]["risques"] == []
    assert tete(depots.pc) == avant and appli.lanceur.lancees == []
    assert appli.client.post("/api/mise-a-jour", json={}).json() == {"lance": True}  # le bouton
    etat = attendre(appli.client)
    assert etat["travail"]["resultat"]["mise_a_jour"]["code"] == "relance"
    assert len(appli.lanceur.lancees) == 1 and tete(depots.pc) == tete(depots.github, "main")


def test_synchronisation_automatique_ou_fiche_en_cours_seulement_annoncee(depots, appli):
    fusionner_pr(depots.dev, 117, "Recharger l'appli", {"omnipotent/coeur.py": "VERSION = 2\n"})
    avant = tete(depots.pc)
    appli.client.post("/api/synchro")  # sans mettre_a_jour : automatique, ou une fiche en cours de modification
    etat = attendre(appli.client)
    assert "mise_a_jour" not in etat["travail"]["resultat"]
    assert etat["mise_a_jour"]["disponible"] is True and etat["mise_a_jour"]["prs"][0]["numero"] == 117
    assert etat["mise_a_jour"]["risques"] == []
    assert tete(depots.pc) == avant and appli.lanceur.lancees == []


def test_risque_annonce_puis_mise_a_jour_confirmee(depots, appli):
    fusionner_pr(depots.dev, 117, "Recharger l'appli", {"omnipotent/coeur.py": "VERSION = 2\n"})
    appli.essais.etat = {"statut": "lance", "numero": 112}
    appli.client.post("/api/synchro", json={"mettre_a_jour": True})
    etat = attendre(appli.client)
    assert "mise_a_jour" not in etat["travail"]["resultat"]  # un essai est ouvert : seulement annoncée
    assert etat["mise_a_jour"]["risques"] == ["un essai de la PR #112 est ouvert : il sera fermé"]
    r = appli.client.post("/api/mise-a-jour", json={})
    assert r.status_code == 400 and "essai de la PR #112" in r.json()["detail"]
    assert appli.client.post("/api/mise-a-jour", json={"forcer": True}).json() == {"lance": True}
    etat = attendre(appli.client)
    assert etat["travail"]["resultat"]["mise_a_jour"]["code"] == "relance"
    assert len(appli.lanceur.lancees) == 1


def test_mise_a_jour_en_preparation_dite_en_clair(depots, appli):
    fusionner_pr(depots.dev, 120, "Nouvel écran", {"interface/src/App.svelte": "<p>2</p>"})
    appli.client.post("/api/mise-a-jour", json={"forcer": True})
    etat = attendre(appli.client)
    assert "en préparation" in etat["travail"]["resultat"]["mise_a_jour"]["erreur"]
    assert appli.lanceur.lancees == []


def test_le_lanceur_relance_la_meme_interface_sans_navigateur(tmp_path, monkeypatch):
    """La nouvelle version est lancée avec les mêmes options que l'ancienne (dossiers, port…)."""
    import uvicorn

    from omnipotent import __main__ as principal
    from omnipotent import api

    vu = {}

    def creer(*args, **kwargs):
        vu.update(kwargs)
        return api.FastAPI()

    monkeypatch.setattr(api, "creer_app", creer)
    monkeypatch.setattr(principal, "_serveur_lance", lambda url: None)
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: None)
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: None)
    args = ["--donnees", str(tmp_path / "d"), "--base", str(tmp_path / "b.db"), "interface", "--port", "8799",
            "--sans-navigateur"]
    assert principal.main(args) == 0
    assert vu["mise_a_jour"].commande == [sys.executable, "-m", "omnipotent", *args]
    vu.clear()
    principal.main(args[:-1])
    assert vu["mise_a_jour"].commande == [sys.executable, "-m", "omnipotent", *args]  # --sans-navigateur ajouté


def test_interface_annonce_avertit_confirme_et_recharge():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "Nouvelle version d'omnipotent disponible" in app and "⬆ Mettre à jour" in app
    assert "Mettre à jour maintenant pose problème" in app and "Mettre à jour quand même ?" in app
    assert "Nouvelle version d'omnipotent : redémarrage…" in app and "location.reload()" in app
    assert "api.synchroniser()" in app and "api.synchroniser(!" not in app  # jamais de mise à jour sans le bouton
    api_js = (SRC / "api.js").read_text(encoding="utf-8")
    assert '"/api/mise-a-jour"' in api_js and "mettre_a_jour" not in api_js
    for ecran in ("Fiche.svelte", "Nouveau.svelte", "Modele.svelte"):  # modifications en cours : avertissement
        assert "signalerEdition(" in (SRC / ecran).read_text(encoding="utf-8"), ecran
