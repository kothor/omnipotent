"""Synchronisation PC / cloud par le dépôt git des données (omnipotent-donnees).

- ``recuperer`` : récupère les derniers changements du dépôt de données, puis met à jour
  la base locale : seules les fiches dont le fichier a changé sont relues (tout est relu si
  les catalogues ont changé, ou si trop de fiches ont changé).
- ``envoyer`` : réécrit les fichiers des fiches modifiées dans la base locale, et s'il y a des
  changements, les enregistre (commit) et les envoie (push) avec un message.

Le repère ``<base>.version`` retient la version des données d'où vient la base, et le dernier
numéro d'historique à ce moment-là : ce qui vient après, ce sont les changements pas encore envoyés.

Règle d'usage : récupérer avant de travailler, envoyer après. Ne pas modifier la même fiche
aux deux endroits en même temps : git le signalerait comme conflit, et rien ne serait écrasé.
"""

import sqlite3
import subprocess
from pathlib import Path

from omnipotent.base import ouvrir
from omnipotent.donnees import CATALOGUES, Progres, _rien, ecrire, lire, mettre_a_jour

# au-delà, tout relire est plus rapide que de mettre à jour fiche par fiche
MAXIMUM_PARTIEL = 15000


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
    """Dernier numéro d'historique de la base : il ne fait que croître à chaque changement."""
    cx = ouvrir(base)
    n = cx.execute("SELECT coalesce(max(id), 0) FROM historique").fetchone()[0]
    cx.close()
    return n


def non_envoyes(base: str | Path) -> int:
    """Nombre de fiches changées dans la base depuis la dernière récupération ou le dernier envoi."""
    base = Path(base)
    if not base.exists():
        return 0
    _, dernier = _lire_repere(base)
    cx = ouvrir(base)
    n = cx.execute("SELECT count(DISTINCT ligne_id) FROM historique WHERE id > ?", (dernier or 0,)).fetchone()[0]
    cx.close()
    return n


def a_envoyer(donnees: str | Path, base: str | Path) -> bool:
    """Y a-t-il des changements pas encore envoyés (dans la base, ou déjà mis de côté dans les données) ?"""
    try:
        return non_envoyes(base) > 0 or _en_avance(Path(donnees))
    except ErreurSynchro:
        return False


def _ecrire_changes(donnees: Path, base: Path, progres: Progres = _rien) -> None:
    """Écrit les fichiers à partir de la base : seulement les fiches changées depuis le repère quand la base
    correspond à la version actuelle des données, sinon toutes (seuls les fichiers différents sont touchés)."""
    version, dernier = _lire_repere(base)
    cx = ouvrir(base)
    seulement = None
    if dernier is not None and version and version == _version(donnees):
        seulement = {r[0] for r in cx.execute("SELECT DISTINCT ligne_id FROM historique WHERE id > ?", (dernier,))}
    ecrire(cx, donnees, seulement, progres)
    cx.close()


def _lire_repere(base: Path) -> tuple[str, int | None]:
    lignes = _repere(base).read_text(encoding="utf-8").split() if _repere(base).exists() else []
    return (lignes[0] if lignes else ""), (int(lignes[1]) if len(lignes) > 1 else None)


def _ecrire_repere(donnees: Path, base: Path, version: str | None = None) -> None:
    """Retient la version des données d'où vient la base (par défaut, l'actuelle) et le dernier
    numéro d'historique, à partir duquel commencent les changements pas encore envoyés."""
    version = _version(donnees) if version is None else version
    _repere(base).write_text(f"{version}\n{_changements(base)}\n", encoding="utf-8")


def _enregistrer_changements_locaux(donnees: Path, base: Path) -> None:
    """Avant de récupérer : met de côté (commit local, sans envoi) ce que la base a de neuf, pour que
    la reconstruction ne l'efface pas. Le pull --rebase le rejoue ensuite par-dessus l'autre côté."""
    if not base.exists():
        return
    _, connus = _lire_repere(base)
    if connus is not None and connus == _changements(base):
        return
    _ecrire_changes(donnees, base)
    _git(donnees, "add", "-A")
    if not _ok(donnees, "diff", "--cached", "--quiet"):
        _git(donnees, "-c", "user.name=omnipotent", "-c", "user.email=omnipotent@localhost",
             "commit", "-q", "-m", "Changements locaux pas encore envoyés")


def _fichiers_changes(donnees: Path, avant: str) -> tuple[list[str], list[str], list[str]] | None:
    """Fiches ajoutées ou modifiées, fiches effacées et tables de catalogue changées, depuis la version
    ``avant`` ; None s'il faut tout relire (version inconnue, autres fichiers changés, trop de changements)."""
    if not avant or not _ok(donnees, "cat-file", "-e", f"{avant}^{{commit}}"):
        return None
    sortie = _git(donnees, "diff", "--name-status", "--no-renames", "-z", avant, "HEAD")
    morceaux = [m for m in sortie.split("\0") if m]
    modifies, supprimes, catalogues = [], [], []
    for statut, chemin in zip(morceaux[::2], morceaux[1::2], strict=True):
        if chemin.startswith("catalogues/") and chemin.endswith(".jsonl") and chemin[11:-6] in CATALOGUES:
            catalogues.append(chemin[11:-6])
            continue
        if not (chemin.startswith("objets/") and chemin.endswith(".json")):
            return None
        (supprimes if statut == "D" else modifies).append(chemin)
    if len(modifies) + len(supprimes) > MAXIMUM_PARTIEL:
        return None
    return modifies, supprimes, catalogues


def recuperer(donnees: str | Path, base: str | Path, progres: Progres = _rien) -> bool:
    """Récupère et met la base à jour si besoin. Renvoie True si la base a changé.

    Les changements faits dans la base mais pas encore envoyés sont gardés. ``progres(étape, fait, total)``
    est appelé au fil de l'eau, pour afficher l'avancement."""
    donnees, base = Path(donnees), Path(base)
    progres("Vérification des données locales", 0, 0)
    if _git(donnees, "status", "--porcelain"):
        raise ErreurSynchro("Le dossier des données contient des changements non envoyés : lancer d'abord "
                            "« envoyer », ou les annuler.")
    avant = _lire_repere(base)[0] if base.exists() else ""
    _enregistrer_changements_locaux(donnees, base)
    if _a_une_origine(donnees):
        progres("Téléchargement des changements", 0, 0)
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
    if base.exists() and avant == _version(donnees):
        _ecrire_repere(donnees, base)
        return False
    if not (donnees / "objets").exists():
        ouvrir(base).close()  # dépôt encore vide : base vide
    else:
        changes = _fichiers_changes(donnees, avant) if base.exists() else None
        if changes is not None:
            progres("Mise à jour des fiches", 0, len(changes[0]) + len(changes[1]))
            cx = ouvrir(base)
            try:
                mettre_a_jour(cx, donnees, changes[0], changes[1], progres=progres, catalogues=changes[2])
            except sqlite3.Error:
                changes = None  # incohérence inattendue : on relit tout
            finally:
                cx.close()
        if changes is None:
            lire(donnees, base, progres).close()
    _ecrire_repere(donnees, base)
    return True


def envoyer(donnees: str | Path, base: str | Path, message: str, auteur: str = "Kothor") -> bool:
    """Écrit les fichiers, puis commit et push s'il y a des changements. Renvoie True si envoyé."""
    donnees, base = Path(donnees), Path(base)
    _ecrire_changes(donnees, base)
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


def message_automatique(base: str | Path) -> str:
    """Décrit les changements pas encore envoyés : « 2 fiches : Nestor Makhno, Test »."""
    base = Path(base)
    _, dernier = _lire_repere(base)
    cx = ouvrir(base)
    ids = [r[0] for r in cx.execute("SELECT ligne_id FROM historique WHERE id > ? GROUP BY ligne_id "
                                    "ORDER BY max(id)", (dernier or 0,))]
    noms = []
    for ident in ids[:5]:
        r = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id", (ident,)).fetchone()
        noms.append(r[0] if r else ident)
    cx.close()
    if not ids:
        return "Synchronisation"
    suite = ", …" if len(ids) > len(noms) else ""
    return f"{len(ids)} fiche{'s' if len(ids) > 1 else ''} : {', '.join(noms)}{suite}"


def synchroniser(donnees: str | Path, base: str | Path, auteur: str = "Kothor", message: str | None = None,
                 progres: Progres = _rien) -> dict:
    """Récupère puis envoie, en une fois : ce que fait le bouton « Synchroniser » (et la sauvegarde
    automatique). Le message, s'il n'est pas donné, est écrit à partir des fiches changées."""
    donnees, base = Path(donnees), Path(base)
    message = message or message_automatique(base) if base.exists() else (message or "Synchronisation")
    if base.exists() and non_envoyes(base):
        # les changements locaux sont enregistrés (commit) sous le bon auteur et avec le bon message
        progres("Enregistrement des changements", 0, 0)
        avant = _version(donnees)
        _ecrire_changes(donnees, base)
        _git(donnees, "add", "-A")
        if not _ok(donnees, "diff", "--cached", "--quiet"):
            _git(donnees, "-c", f"user.name={auteur}", "-c", "user.email=omnipotent@localhost",
                 "commit", "-q", "-m", message)
            if _lire_repere(base)[0] == avant:
                # la base correspond exactement à cette nouvelle version : rien à relire de ce côté
                _ecrire_repere(donnees, base)
    for essai in range(2):
        recupere = recuperer(donnees, base, progres)
        if not _en_avance(donnees) or not _a_une_origine(donnees):
            return {"recupere": recupere, "envoye": False, "message": message}
        progres("Envoi des changements", 0, 0)
        try:
            _git(donnees, "push", "-q", "-u", "origin", _branche(donnees))
            return {"recupere": recupere, "envoye": True, "message": message}
        except ErreurSynchro:
            if essai:  # l'autre côté a encore envoyé entre-temps : un second tour, puis on abandonne
                raise
    raise AssertionError("inaccessible")
