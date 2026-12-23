"""Un envoi depuis une autre branche que celle du dépôt partagé est refusé : il réussissait, disait « bien reçue par
le dépôt partagé », et personne ne le voyait en synchronisant (six envois égarés le 23/12)."""

import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import ErreurSynchro, envoyer, non_envoyes, raison_echec, recuperer, synchroniser

ICI = Path(__file__).parent


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


# « partage » : la branche principale n'a pas à s'appeler « main », c'est le dépôt qui dit laquelle c'est
@pytest.fixture(params=["main", "partage"])
def postes(tmp_path, request):
    git("init", "-q", "--bare", "-b", request.param, str(tmp_path / "depot.git"))
    git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / "pc"))
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    assert envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")  # dépôt encore vide : accepté
    # fins de ligne gardées telles quelles : sous Windows, git les convertirait en copiant les fichiers
    git("-c", "core.autocrlf=false", "clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / "cloud"))
    git("checkout", "-q", "-b", "claude/un-fil", cwd=tmp_path / "cloud")
    recuperer(tmp_path / "cloud", tmp_path / "cloud.db")
    return tmp_path, request.param


def _modifier(base, texte="Paragraphe écrit sur la mauvaise branche."):
    cx = ouvrir(base)
    objet = cx.execute("SELECT objet_id FROM nom WHERE sorte='principal' ORDER BY objet_id LIMIT 1").fetchone()[0]
    ed.Edition(cx, "Claude").modifier(objet, ajout_note=texte)
    cx.close()
    return objet


def _note(base, objet):
    cx = ouvrir(base)
    note = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (objet,)).fetchone()[0]
    cx.close()
    return note


@pytest.mark.parametrize("origine_connue", [True, False])
@pytest.mark.parametrize("envoi", [envoyer, synchroniser])
def test_refuse_puis_accepte_une_fois_revenu(postes, envoi, origine_connue):
    t, partagee = postes
    if not origine_connue:  # copie du cloud : elle ne sait pas d'elle-même quelle est la branche principale
        git("remote", "set-head", "origin", "--delete", cwd=t / "cloud")
    objet = _modifier(t / "cloud.db")
    avant = git("rev-parse", "HEAD", cwd=t / "cloud")
    with pytest.raises(ErreurSynchro, match="claude/un-fil") as e:
        envoi(t / "cloud", t / "cloud.db", message="égaré", auteur="Claude")
    assert f"« {partagee} »" in str(e.value)
    assert raison_echec(str(e.value)).startswith("Rien n'a été envoyé")  # ce que montre l'interface
    # rien d'enregistré, rien d'envoyé, rien de perdu
    assert git("rev-parse", "HEAD", cwd=t / "cloud") == avant
    assert git("status", "--porcelain", cwd=t / "cloud") == ""
    assert "claude/un-fil" not in git("ls-remote", "--heads", "origin", cwd=t / "cloud")
    assert non_envoyes(t / "cloud.db") == 1
    # la marche à suivre du message : le changement arrive sur l'autre poste
    git("fetch", "-q", "origin", partagee, cwd=t / "cloud")
    git("-c", "core.autocrlf=false", "checkout", "-q", "-B", partagee, f"origin/{partagee}", cwd=t / "cloud")
    recuperer(t / "cloud", t / "cloud.db")
    assert envoyer(t / "cloud", t / "cloud.db", "retrouvé", auteur="Claude")
    recuperer(t / "pc", t / "pc.db")
    assert "mauvaise branche" in _note(t / "pc.db", objet)


def test_ligne_de_commande(postes, capsys):
    t, _ = postes
    _modifier(t / "cloud.db")
    args = ["--donnees", str(t / "cloud"), "--base", str(t / "cloud.db")]
    assert main([*args, "envoyer", "égaré", "--auteur", "Claude"]) == 1
    sortie = capsys.readouterr()
    assert "Rien n'a été envoyé" in sortie.err
    assert "bien reçue" not in sortie.out


def test_sans_internet_les_changements_sont_quand_meme_enregistres(postes):
    """Le dépôt injoignable ne dit pas quelle est sa branche : la sauvegarde locale se fait comme avant."""
    t, _ = postes
    assert not git("for-each-ref", "refs/remotes/origin/HEAD", cwd=t / "pc")  # copie faite quand le dépôt était vide
    _modifier(t / "pc.db")
    avant = git("rev-parse", "HEAD", cwd=t / "pc")
    (t / "depot.git").rename(t / "injoignable.git")
    with pytest.raises(ErreurSynchro) as e:
        synchroniser(t / "pc", t / "pc.db", "Kothor")
    assert "branche «" not in str(e.value)
    assert git("rev-parse", "HEAD", cwd=t / "pc") != avant
    (t / "injoignable.git").rename(t / "depot.git")
    assert synchroniser(t / "pc", t / "pc.db", "Kothor")["envoye"]
