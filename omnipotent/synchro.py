"""Synchronisation PC / cloud par le dépôt git des données (omnipotent-donnees).

- ``recuperer`` : récupère les derniers changements du dépôt de données, puis reconstruit
  la base locale si les fichiers ont changé depuis la dernière reconstruction.
- ``envoyer`` : réécrit les fichiers à partir de la base locale, et s'il y a des changements,
  les enregistre (commit) et les envoie (push) avec un message.

Règle d'usage : récupérer avant de travailler, envoyer après. Ne pas modifier la même fiche
aux deux endroits en même temps : git le signalerait comme conflit, et rien ne serait écrasé.
"""

import subprocess
from pathlib import Path

from omnipotent.base import ouvrir
from omnipotent.donnees import ecrire, lire


class ErreurSynchro(RuntimeError):
    pass


# Les fichiers de données sont écrits en fins de ligne « \n » partout : git ne doit jamais les convertir
# (sous Windows, core.autocrlf=true par défaut lui ferait voir des changements qui n'en sont pas).
_GIT = ["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false"]


def _git(dossier: Path, *args: str) -> str:
    r = subprocess.run([*_GIT, "-C", str(dossier), *args], check=False, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise ErreurSynchro(f"git {' '.join(args)} a échoué :\n{r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def _ok(dossier: Path, *args: str) -> bool:
    return subprocess.run([*_GIT, "-C", str(dossier), *args], check=False, capture_output=True).returncode == 0


def _branche(dossier: Path) -> str:
    return _git(dossier, "symbolic-ref", "--short", "HEAD")


def _a_une_origine(dossier: Path) -> bool:
    return _ok(dossier, "remote", "get-url", "origin")


def _en_avance(dossier: Path) -> bool:
    """Des changements déjà enregistrés localement n'ont pas encore été envoyés."""
    if not _a_une_origine(dossier) or not _ok(dossier, "rev-parse", "--verify", "HEAD"):
        return False
    branche = _branche(dossier)
    if not _ok(dossier, "rev-parse", "--verify", f"origin/{branche}"):
        return True
    return _git(dossier, "rev-list", "--count", f"origin/{branche}..HEAD") != "0"


def _version(dossier: Path) -> str:
    return _git(dossier, "rev-parse", "HEAD") if _ok(dossier, "rev-parse", "--verify", "HEAD") else ""


def _repere(base: Path) -> Path:
    return base.with_name(base.name + ".version")


def _changements(base: Path) -> int:
    """Nombre de lignes d'historique de la base : il ne fait que croître à chaque changement."""
    cx = ouvrir(base)
    n = cx.execute("SELECT count(*) FROM historique").fetchone()[0]
    cx.close()
    return n


def _lire_repere(base: Path) -> tuple[str, int | None]:
    lignes = _repere(base).read_text(encoding="utf-8").split() if _repere(base).exists() else []
    return (lignes[0] if lignes else ""), (int(lignes[1]) if len(lignes) > 1 else None)


def _ecrire_repere(donnees: Path, base: Path) -> None:
    _repere(base).write_text(f"{_version(donnees)}\n{_changements(base)}\n", encoding="utf-8")


def _enregistrer_changements_locaux(donnees: Path, base: Path) -> None:
    """Avant de récupérer : met de côté (commit local, sans envoi) ce que la base a de neuf, pour que
    la reconstruction ne l'efface pas. Le pull --rebase le rejoue ensuite par-dessus l'autre côté."""
    if not base.exists():
        return
    _, connus = _lire_repere(base)
    if connus is not None and connus == _changements(base):
        return
    cx = ouvrir(base)
    ecrire(cx, donnees)
    cx.close()
    _git(donnees, "add", "-A")
    if not _ok(donnees, "diff", "--cached", "--quiet"):
        _git(donnees, "-c", "user.name=omnipotent", "-c", "user.email=omnipotent@localhost",
             "commit", "-q", "-m", "Changements locaux pas encore envoyés")


def recuperer(donnees: str | Path, base: str | Path) -> bool:
    """Récupère et reconstruit si besoin. Renvoie True si la base a été reconstruite.

    Les changements faits dans la base mais pas encore envoyés sont gardés."""
    donnees, base = Path(donnees), Path(base)
    if _git(donnees, "status", "--porcelain"):
        raise ErreurSynchro("Le dossier des données contient des changements non envoyés : lancer d'abord "
                            "« envoyer », ou les annuler.")
    _enregistrer_changements_locaux(donnees, base)
    if _a_une_origine(donnees):
        branche = _branche(donnees)
        if _git(donnees, "ls-remote", "--heads", "origin", branche):
            try:
                # rejoue par-dessus les éventuels changements locaux déjà enregistrés mais pas envoyés
                _git(donnees, "-c", "user.name=omnipotent", "-c", "user.email=omnipotent@localhost",
                     "pull", "-q", "--rebase", "origin", branche)
            except ErreurSynchro as e:
                _ok(donnees, "rebase", "--abort")
                raise ErreurSynchro(
                    "Conflit : la même fiche a été modifiée des deux côtés. Rien n'a été perdu ni écrasé ; "
                    "il faut choisir quelle version garder (demander à Claude).\n" + str(e)) from e
    if base.exists() and _lire_repere(base)[0] == _version(donnees):
        _ecrire_repere(donnees, base)
        return False
    if not (donnees / "objets").exists():
        ouvrir(base).close()  # dépôt encore vide : base vide
    else:
        lire(donnees, base).close()
    _ecrire_repere(donnees, base)
    return True


def envoyer(donnees: str | Path, base: str | Path, message: str, auteur: str = "Kothor") -> bool:
    """Écrit les fichiers, puis commit et push s'il y a des changements. Renvoie True si envoyé."""
    donnees, base = Path(donnees), Path(base)
    cx = ouvrir(base)
    ecrire(cx, donnees)
    cx.close()
    _git(donnees, "add", "-A")
    if not _ok(donnees, "diff", "--cached", "--quiet"):  # vrais changements seulement
        _git(donnees, "-c", f"user.name={auteur}", "-c", "user.email=omnipotent@localhost",
             "commit", "-q", "-m", message)
    elif not _en_avance(donnees):
        return False
    if _a_une_origine(donnees):
        try:
            _git(donnees, "push", "-q", "-u", "origin", _branche(donnees))
        except ErreurSynchro as e:
            raise ErreurSynchro("L'envoi a été refusé : l'autre côté a envoyé des changements entre-temps. "
                                "Lancer « recuperer », puis « envoyer » à nouveau.\n" + str(e)) from e
    _ecrire_repere(donnees, base)
    return True
