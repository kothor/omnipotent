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

import json
import sqlite3
from pathlib import Path

from omnipotent import fichiers, presence
from omnipotent.base import ouvrir
from omnipotent.donnees import CATALOGUES, Progres, _rien, chemin_objet, ecrire, lire, mettre_a_jour
from omnipotent.processus import lancer

# au-delà, tout relire est plus rapide que de mettre à jour fiche par fiche
MAXIMUM_PARTIEL = 15000


class ErreurSynchro(RuntimeError):
    pass


# Les fichiers de données sont écrits en fins de ligne « \n » partout : git ne doit jamais les convertir
# (sous Windows, core.autocrlf=true par défaut lui ferait voir des changements qui n'en sont pas).
_GIT = ["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false"]


def _git(dossier: Path, *args: str) -> str:
    r = lancer([*_GIT, "-C", str(dossier), *args], capture_output=True, text=True,
               encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise ErreurSynchro(f"git {' '.join(args)} a échoué :\n{r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def _ok(dossier: Path, *args: str) -> bool:
    return lancer([*_GIT, "-C", str(dossier), *args], capture_output=True).returncode == 0


def _branche(dossier: Path) -> str:
    return _git(dossier, "symbolic-ref", "--short", "HEAD")


def _a_une_origine(dossier: Path) -> bool:
    return _ok(dossier, "remote", "get-url", "origin")


def _branche_partagee(dossier: Path) -> str:
    """Branche principale du dépôt partagé, celle que tout le monde récupère. Lue dans la copie locale, sinon
    demandée au dépôt ; vide s'il n'y en a pas, ou si on ne peut pas savoir (dépôt encore vide, pas d'internet)."""
    if not _a_une_origine(dossier):
        return ""
    try:
        return _git(dossier, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD").removeprefix("origin/")
    except ErreurSynchro:
        pass
    try:
        reponse = _git(dossier, "ls-remote", "--symref", "origin", "HEAD")
    except ErreurSynchro:
        return ""
    for ligne in reponse.splitlines():
        if ligne.startswith("ref: refs/heads/"):
            return ligne.split("\t")[0].removeprefix("ref: refs/heads/")
    return ""


def _verifier_branche(donnees: Path) -> None:
    """Refuse d'envoyer ailleurs que sur la branche partagée : l'envoi réussirait, mais personne ne le recevrait
    en synchronisant (six envois égarés le 23/12). Rien n'est écrit, les changements restent dans la base."""
    partagee = _branche_partagee(donnees)
    if not partagee or _branche(donnees) == partagee:
        return
    raise ErreurSynchro(
        f"Rien n'a été envoyé : le dossier des données est sur la branche « {_branche(donnees)} », et non sur celle "
        f"que tout le monde récupère (« {partagee} »). Les changements restent dans la base.\n"
        f"Pour y revenir, dans {donnees} : « git fetch origin {partagee} », puis « git -c core.autocrlf=false "
        f"checkout -B {partagee} origin/{partagee} » ; ensuite « recuperer », puis « envoyer » à nouveau.")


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


def _enregistrements_en_avance(dossier: Path) -> list[str]:
    """Messages des enregistrements (commits) locaux pas encore envoyés, sauf ceux qui ne touchent que
    les marques de présence : elles partent d'elles-mêmes (en quittant) et ne sont pas des changements."""
    if not _en_avance(dossier):
        return []
    branche = _branche(dossier)
    if not _ok(dossier, "rev-parse", "--verify", "-q", f"origin/{branche}"):
        return ["(rien n'a encore été envoyé)"]
    sortie = _git(dossier, "log", "--format=\x01%s", "--name-only", f"origin/{branche}..HEAD")
    messages = []
    for bloc in sortie.split("\x01")[1:]:
        message, *fichiers = [ligne for ligne in bloc.splitlines() if ligne.strip()]
        if any(not f.startswith(presence.DOSSIER + "/") for f in fichiers):
            messages.append(message)
    return messages


def fiches_non_envoyees(base: str | Path, limite: int = 5) -> list[str]:
    """Noms des fiches changées dans la base et pas encore envoyées (les plus récentes d'abord)."""
    base = Path(base)
    if not base.exists():
        return []
    _, dernier = _lire_repere(base)
    cx = ouvrir(base)
    ids = [r[0] for r in cx.execute("SELECT ligne_id FROM historique WHERE id > ? GROUP BY ligne_id "
                                    "ORDER BY max(id) DESC LIMIT ?", (dernier or 0, limite))]
    noms = []
    for ident in ids:
        r = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id", (ident,)).fetchone()
        t = cx.execute("SELECT ty.code FROM objet o JOIN type ty ON ty.objet_id = o.type_id WHERE o.id=?",
                       (ident,)).fetchone()
        noms.append(f"{r[0] if r else ident}" + (f" ({t[0]})" if t else ""))
    cx.close()
    return noms


def en_attente(donnees: str | Path, base: str | Path) -> dict:
    """Ce qui n'est pas encore envoyé, pour le dire en clair : fiches changées dans la base, et
    enregistrements locaux (hors marques de présence). ``texte`` est vide s'il n'y a rien."""
    try:
        n = non_envoyes(base)
        enregistrements = _enregistrements_en_avance(Path(donnees))
    except ErreurSynchro:
        return {"fiches": 0, "noms": [], "enregistrements": [], "texte": ""}
    noms = fiches_non_envoyees(base) if n else []
    morceaux = []
    if n:
        morceaux.append(f"{n} fiche{'s' if n > 1 else ''} modifiée{'s' if n > 1 else ''} : " + ", ".join(noms)
                        + (", …" if n > len(noms) else ""))
    if enregistrements:
        morceaux.append("déjà enregistré mais pas envoyé : " + " ; ".join(f"« {m} »" for m in enregistrements[:3])
                        + (" ; …" if len(enregistrements) > 3 else ""))
    return {"fiches": n, "noms": noms, "enregistrements": enregistrements, "texte": " — ".join(morceaux)}


def a_envoyer(donnees: str | Path, base: str | Path) -> bool:
    """Y a-t-il des changements pas encore envoyés (dans la base, ou déjà mis de côté dans les données) ?
    Les marques de présence seules ne comptent pas."""
    return bool(en_attente(donnees, base)["texte"])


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


def _ids_changes(base: Path, dernier: int | None) -> set[str]:
    """Fiches changées dans la base après le numéro d'historique ``dernier``."""
    cx = ouvrir(base)
    ids = {r[0] for r in cx.execute("SELECT DISTINCT ligne_id FROM historique WHERE id > ?", (dernier or 0,))}
    cx.close()
    return ids


# dossiers que la base réécrit (les fichiers joints et les marques de présence n'en sont pas)
_DOSSIERS_DE_LA_BASE = ("objets", "catalogues", "historique", "propositions")


def _poser_changements(donnees: Path, base: Path, progres: Progres = _rien) -> bool:
    """Écrit dans le dossier des données (sans enregistrer) ce que la base a de neuf.

    Si le dossier n'est plus sur la version d'où vient la base (il a avancé : ``git checkout origin/main``,
    envoi d'un autre fil…), réécrire les fiches à partir de la base remettrait les anciennes versions des
    fiches changées par d'autres. Les changements de la base sont alors écrits sur SA version, puis rejoués
    par git par-dessus la version actuelle : seules ses propres fiches changent, et si quelqu'un d'autre a
    changé la même fiche, c'est un conflit (refusé, rien n'est écrasé ni perdu). Renvoie True dans ce cas :
    la base, elle, reste sur sa version (elle ne contient pas ce que les autres ont changé depuis)."""
    version, dernier = _lire_repere(base)
    if (dernier is None or not version or version == _version(donnees)
            or not _ok(donnees, "cat-file", "-e", f"{version}^{{commit}}")):
        _ecrire_changes(donnees, base, progres)
        return False
    if _changements_hors_fichiers_neufs(donnees):
        raise ErreurSynchro("Le dossier des données contient des changements pas encore enregistrés : rien n'a "
                            "été fait (les changements de la base sont gardés).")
    ids = _ids_changes(base, dernier)
    retour = _git(donnees, "symbolic-ref", "-q", "--short", "HEAD") if _ok(
        donnees, "symbolic-ref", "-q", "HEAD") else _version(donnees)
    commit = ""
    _git(donnees, "checkout", "-q", "--detach", version)
    try:
        cx = ouvrir(base)
        try:
            ecrire(cx, donnees, ids, progres)
        finally:
            cx.close()
        _git(donnees, "add", "-A", "--", *_DOSSIERS_DE_LA_BASE)
        if not _ok(donnees, "diff", "--cached", "--quiet"):
            _git(donnees, "-c", "user.name=omnipotent", "-c", "user.email=omnipotent@localhost",
                 "commit", "-q", "-m", "Changements de la base, écrits sur sa version d'origine")
            commit = _version(donnees)
    finally:
        _ok(donnees, "reset", "-q", "--hard")
        _ok(donnees, "clean", "-fdq", "--", *_DOSSIERS_DE_LA_BASE)
        _git(donnees, "checkout", "-q", retour)
    if commit and not _ok(donnees, "cherry-pick", "--no-commit", commit):
        _ok(donnees, "cherry-pick", "--quit")
        _ok(donnees, "reset", "-q", "--hard")
        _ok(donnees, "clean", "-fdq", "--", *_DOSSIERS_DE_LA_BASE)
        raise ErreurSynchro("Conflit : une fiche changée dans cette base a aussi été changée par quelqu'un d'autre "
                            "depuis. Rien n'a été écrasé, et les changements restent dans la base ; il faut choisir "
                            "quelle version garder (demander à Claude).")
    return True


def _apres_enregistrement(donnees: Path, base: Path, sur_l_origine: bool) -> None:
    """Avance le repère après un enregistrement des changements de la base. Si la base n'était pas sur la
    version actuelle des données (``sur_l_origine``), elle garde sa version d'origine : la prochaine
    récupération relira ce que d'autres ont changé depuis, au lieu de croire la base à jour."""
    _ecrire_repere(donnees, base, _lire_repere(base)[0] if sur_l_origine else None)


def _verifier_fiches_attendues(donnees: Path, base: Path, tout_remplacer: bool = False) -> None:
    """Refuse d'enregistrer des fiches que la base n'a pas changées.

    Garde-fou : réécrire une fiche qu'on n'a pas touchée, c'est remettre l'ancienne version d'une fiche
    changée par quelqu'un d'autre (base périmée). Rien n'est perdu : les fichiers sont remis comme avant,
    les changements restent dans la base. ``tout_remplacer`` : voulu (réimport…), on laisse passer."""
    if tout_remplacer or not base.exists():
        return
    _, dernier = _lire_repere(base)
    if dernier is None:
        return  # base sans repère (import tout neuf) : elle remplace tout, c'est son rôle
    attendues = {chemin_objet(donnees, i).relative_to(donnees).as_posix() for i in _ids_changes(base, dernier)}
    fiches = [c for c in _git(donnees, "diff", "--cached", "--name-only", "--no-renames", "-z", "--", "objets")
              .split("\0") if c]
    en_trop = [c for c in fiches if c not in attendues]
    if not en_trop:
        return
    noms = []
    cx = ouvrir(base)
    for chemin in en_trop[:5]:
        try:
            ident = json.loads((donnees / chemin).read_text(encoding="utf-8"))["objet"]["id"]
        except (OSError, ValueError, KeyError, TypeError):
            noms.append(chemin)
            continue
        r = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id", (ident,)).fetchone()
        noms.append(r[0] if r else ident)
    cx.close()
    _git(donnees, "reset", "-q", "--hard", "HEAD")
    _ok(donnees, "clean", "-fdq", "--", *_DOSSIERS_DE_LA_BASE)
    raise ErreurSynchro(
        f"Refusé : cet envoi réécrirait {len(en_trop)} fiche{'s' if len(en_trop) > 1 else ''} que cette base n'a pas "
        f"changée{'s' if len(en_trop) > 1 else ''} ({', '.join(noms)}{', …' if len(en_trop) > len(noms) else ''}) : "
        "la base est sans doute périmée, et cela remettrait d'anciennes versions par-dessus le travail d'autres. "
        "Rien n'a été envoyé ni perdu ; les changements restent dans la base. Si c'est voulu (base qui doit "
        "remplacer toutes les données) : --remplacer-tout.")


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
    _poser_changements(donnees, base)
    _git(donnees, "add", "-A")
    _verifier_fiches_attendues(donnees, base)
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
        if chemin.startswith((presence.DOSSIER + "/", fichiers.DOSSIER + "/")):
            continue  # marques de présence, fichiers joints (images…) : pas dans la base
        if chemin.startswith("catalogues/") and chemin.endswith(".jsonl") and chemin[11:-6] in CATALOGUES:
            catalogues.append(chemin[11:-6])
            continue
        if not (chemin.startswith("objets/") and chemin.endswith(".json")):
            return None
        (supprimes if statut == "D" else modifies).append(chemin)
    if len(modifies) + len(supprimes) > MAXIMUM_PARTIEL:
        return None
    return modifies, supprimes, catalogues


def _changements_hors_fichiers_neufs(donnees: Path) -> list[str]:
    """Changements du dossier des données pas encore enregistrés, sauf les fichiers joints neufs : une
    image jointe dans l'interface y est écrite tout de suite, et part avec le prochain envoi de sa fiche."""
    lignes = _git(donnees, "status", "--porcelain", "--untracked-files=all").splitlines()
    return [x for x in lignes if not (x.startswith("?? ") and x[3:].startswith(fichiers.DOSSIER + "/"))]


def recuperer(donnees: str | Path, base: str | Path, progres: Progres = _rien) -> bool:
    """Récupère et met la base à jour si besoin. Renvoie True si la base a changé.

    Les changements faits dans la base mais pas encore envoyés sont gardés. ``progres(étape, fait, total)``
    est appelé au fil de l'eau, pour afficher l'avancement."""
    donnees, base = Path(donnees), Path(base)
    progres("Vérification des données locales", 0, 0)
    if _changements_hors_fichiers_neufs(donnees):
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
        if changes is not None and not any(changes):
            _ecrire_repere(donnees, base)  # seulement des marques de présence : la base n'a pas changé
            return False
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


ENVOI_MASSIF = 500  # au-delà, un envoi depuis la ligne de commande s'arrête et demande confirmation


def _verifier_ampleur(donnees: Path, maximum: int | None) -> None:
    """Refuse un envoi qui toucherait plus de ``maximum`` fiches (None : pas de limite).

    Garde-fou : un envoi massif force une relecture complète sur l'autre poste, et il est rarement voulu
    (dossier des données sur une autre branche, base reconstruite…). Rien n'est perdu : les fichiers sont
    remis comme avant, les changements restent dans la base."""
    if maximum is None:
        return
    fiches = [c for c in _git(donnees, "diff", "--cached", "--name-only", "--no-renames", "-z").split("\0")
              if c.startswith("objets/")]
    if len(fiches) <= maximum:
        return
    _git(donnees, "reset", "-q", "--hard", "HEAD")
    _ok(donnees, "clean", "-fdq", "--", "objets", "catalogues", "historique", "propositions")
    raise ErreurSynchro(f"Cet envoi modifierait {len(fiches)} fiches (plus de {maximum}) : ce n'est sans doute pas "
                        "voulu (dossier des données sur une autre branche, base reconstruite…). Rien n'a été envoyé "
                        "et les changements restent dans la base. Pour envoyer quand même : --massif.")


def envoyer(donnees: str | Path, base: str | Path, message: str, auteur: str = "Kothor",
            poste: str | None = None, maximum: int | None = None, tout_remplacer: bool = False,
            bilan: dict | None = None) -> bool:
    """Écrit les fichiers, puis commit et push s'il y a des changements. Renvoie True si envoyé.
    ``poste`` : sa marque de présence, s'il en a une, est remise à l'heure au passage. ``maximum`` : nombre
    de fiches au-delà duquel l'envoi est refusé (garde-fou de la ligne de commande). ``tout_remplacer`` : laisser
    la base réécrire des fiches qu'elle n'a pas changées (voulu : réimport…). ``bilan`` : rempli avec le compte
    rendu de l'envoi (voir ``bilan_envoi``)."""
    donnees, base = Path(donnees), Path(base)
    _verifier_branche(donnees)
    attendues = non_envoyes(base) + len(_fiches_deja_enregistrees(donnees))
    sur_l_origine = _poser_changements(donnees, base)
    _git(donnees, "add", "-A")
    _verifier_fiches_attendues(donnees, base, tout_remplacer)
    _verifier_ampleur(donnees, maximum)
    if not _ok(donnees, "diff", "--cached", "--quiet"):  # vrais changements seulement
        if presence.rafraichir(donnees, poste):
            _git(donnees, "add", "-A")
        _git(donnees, "-c", f"user.name={auteur}", "-c", "user.email=omnipotent@localhost",
             "commit", "-q", "-m", message)
    elif not _en_avance(donnees):
        return False
    distant = _distant_connu(donnees)
    if _a_une_origine(donnees):
        try:
            _git(donnees, "push", "-q", "-u", "origin", _branche(donnees))
        except ErreurSynchro as e:
            raise ErreurSynchro("L'envoi a été refusé : l'autre côté a envoyé des changements entre-temps. "
                                "Lancer « recuperer », puis « envoyer » à nouveau.\n" + str(e)) from e
    _apres_enregistrement(donnees, base, sur_l_origine)
    if bilan is not None:
        bilan.update(bilan_envoi(donnees, base, distant, attendues))
    return True


def _fiches_deja_enregistrees(donnees: Path) -> list[str]:
    """Fichiers de fiches des enregistrements locaux pas encore envoyés (récupération avec des changements…)."""
    distant = _distant_connu(donnees)
    if not distant or not _en_avance(donnees):
        return []
    return [c for c in _git(donnees, "diff", "--name-only", "--no-renames", "-z", distant, "HEAD", "--", "objets")
            .split("\0") if c]


def _distant_connu(donnees: Path) -> str:
    """Dernière version connue du dépôt partagé (avant un envoi) ; vide s'il n'y en a pas."""
    if not _a_une_origine(donnees) or not _ok(donnees, "symbolic-ref", "-q", "HEAD"):
        return ""
    ref = f"origin/{_branche(donnees)}"
    return _git(donnees, "rev-parse", ref) if _ok(donnees, "rev-parse", "--verify", "-q", ref) else ""


def bilan_envoi(donnees: str | Path, base: str | Path, avant: str, attendues: int) -> dict:
    """Compte rendu d'un envoi, vérifié sur ce qui est parti : fiches touchées depuis la version ``avant``
    du dépôt partagé (leurs noms, au plus 10), nombre ``attendues`` (fiches changées dans la base), et si le
    dépôt partagé a bien reçu cette version (``verifie``). ``texte`` : le tout en une phrase."""
    donnees, base = Path(donnees), Path(base)
    version = _version(donnees)
    args = ["diff", "--name-only", "--no-renames", "-z", avant, version, "--", "objets"] if avant else \
        ["ls-tree", "-r", "--name-only", "-z", version, "--", "objets"]
    fiches = [c for c in _git(donnees, *args).split("\0") if c]
    noms = []
    if fiches and base.exists():
        cx = ouvrir(base)
        for chemin in fiches[:10]:
            try:
                ident = json.loads(_git(donnees, "show", f"{version}:{chemin}"))["objet"]["id"]
            except (ErreurSynchro, ValueError, KeyError, TypeError):
                noms.append(f"{chemin} (effacée)")
                continue
            r = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id",
                           (ident,)).fetchone()
            noms.append(r[0] if r else ident)
        cx.close()
    verifie = None
    if _a_une_origine(donnees):
        sortie = _git(donnees, "ls-remote", "origin", f"refs/heads/{_branche(donnees)}")
        verifie = sortie.split()[0] == version if sortie else False
    n = len(fiches)
    texte = (f"{n} fiche{'s' if n > 1 else ''} envoyée{'s' if n > 1 else ''} ({attendues} changée"
             f"{'s' if attendues > 1 else ''} dans la base)")
    if noms:
        texte += " : " + ", ".join(noms) + (", …" if n > len(noms) else "")
    texte += f". Version {version[:10]}"
    texte += {True: ", bien reçue par le dépôt partagé.", False: " : PAS retrouvée sur le dépôt partagé !",
              None: " (pas de dépôt partagé)."}[verifie]
    return {"fiches": n, "attendues": attendues, "noms": noms, "version": version, "verifie": verifie,
            "texte": texte}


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


def enregistrer_localement(donnees: str | Path, base: str | Path, auteur: str = "Kothor", message: str | None = None,
                           progres: Progres = _rien, poste: str | None = None, maximum: int | None = None,
                           tout_remplacer: bool = False) -> bool:
    """Enregistre (commit, sans envoi) les changements de la base pas encore envoyés, sous le bon auteur et
    avec le bon message (par défaut, la liste des fiches changées). Renvoie True si un enregistrement a été fait.
    Ensuite, la version actuelle des données contient tout ce que la base a de neuf (copie de sauvegarde…)."""
    donnees, base = Path(donnees), Path(base)
    if not (base.exists() and non_envoyes(base)):
        return False
    message = message or message_automatique(base)
    progres("Enregistrement des changements", 0, 0)
    avant = _version(donnees)
    sur_l_origine = _poser_changements(donnees, base)
    _git(donnees, "add", "-A")
    _verifier_fiches_attendues(donnees, base, tout_remplacer)
    _verifier_ampleur(donnees, maximum)
    if _ok(donnees, "diff", "--cached", "--quiet"):
        return False
    if presence.rafraichir(donnees, poste):  # signe de vie, dans un envoi qui a lieu de toute façon
        _git(donnees, "add", "-A")
    _git(donnees, "-c", f"user.name={auteur}", "-c", "user.email=omnipotent@localhost",
         "commit", "-q", "-m", message)
    if sur_l_origine or _lire_repere(base)[0] == avant:
        # la base correspond exactement à cette nouvelle version (sauf, si elle était sur une version plus
        # ancienne, ce que d'autres ont changé depuis, qu'elle relira à la prochaine récupération)
        _apres_enregistrement(donnees, base, sur_l_origine)
    return True


def synchroniser(donnees: str | Path, base: str | Path, auteur: str = "Kothor", message: str | None = None,
                 progres: Progres = _rien, poste: str | None = None, maximum: int | None = None,
                 tout_remplacer: bool = False) -> dict:
    """Récupère puis envoie, en une fois : ce que fait le bouton « Synchroniser » (et la sauvegarde
    automatique). Le message, s'il n'est pas donné, est écrit à partir des fiches changées."""
    donnees, base = Path(donnees), Path(base)
    _verifier_branche(donnees)
    message = message or message_automatique(base) if base.exists() else (message or "Synchronisation")
    enregistrer_localement(donnees, base, auteur, message, progres, poste, maximum, tout_remplacer)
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


# présence -----------------------------------------------------------------------------------------

def _enregistrer_annexe(donnees: Path, base: Path, fichier: Path, message: str, auteur: str) -> bool:
    """Enregistre (commit) le seul fichier donné, hors base, puis l'envoie si possible. Renvoie True
    si c'est envoyé ; sinon il partira avec la prochaine synchronisation.

    Le repère de la base est avancé à la nouvelle version (la base y correspond toujours : le fichier
    n'en fait pas partie), en gardant le compte des changements pas encore envoyés."""
    relatif = fichier.relative_to(donnees).as_posix()
    _git(donnees, "add", "-A", "--", relatif)
    if _ok(donnees, "diff", "--cached", "--quiet", "--", relatif):
        return False
    avant = _version(donnees)
    _git(donnees, "-c", f"user.name={auteur}", "-c", "user.email=omnipotent@localhost",
         "commit", "-q", "-m", message, "--", relatif)
    if base.exists():
        version, dernier = _lire_repere(base)
        if version == avant and dernier is not None:
            _repere(base).write_text(f"{_version(donnees)}\n{dernier}\n", encoding="utf-8")
    if not _a_une_origine(donnees):
        return False
    if _ok(donnees, "push", "-q", "-u", "origin", _branche(donnees)):
        return True
    # l'autre côté a envoyé entre-temps : on récupère (ce qui rejoue ce changement par-dessus), et on réessaie
    try:
        if base.exists():
            recuperer(donnees, base)
        else:
            _git(donnees, "pull", "-q", "--rebase", "origin", _branche(donnees))
    except ErreurSynchro:
        _ok(donnees, "rebase", "--abort")
        return False
    return _ok(donnees, "push", "-q", "-u", "origin", _branche(donnees))


def poser_presence(donnees: str | Path, base: str | Path, poste: str, qui: str) -> dict:
    """Pose la marque « <qui> travaille <sur le PC / dans le cloud> depuis … » et l'envoie."""
    donnees, base = Path(donnees), Path(base)
    m = presence.marque(poste, qui)
    f = presence.ecrire(donnees, m)
    envoye = _enregistrer_annexe(donnees, base, f, f"{presence.libelle(m)} (début)", qui)
    return {**presence.completer(m), "envoye": envoye}


def retirer_presence(donnees: str | Path, base: str | Path, poste: str, qui: str = "omnipotent") -> bool:
    """Retire la marque du poste (fin de session) et l'envoie. Renvoie False s'il n'y en avait pas."""
    donnees, base = Path(donnees), Path(base)
    f = presence.chemin(donnees, poste)
    if not f.exists():
        return False
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        m = {"poste": poste, "qui": qui}
    f.unlink()
    _enregistrer_annexe(donnees, base, f, f"{presence.libelle(m)} : fin", m.get("qui") or qui)
    return True


def presences(donnees: str | Path, distant: bool = False) -> list[dict]:
    """Marques de présence. ``distant`` : telles qu'elles sont sur le dépôt partagé en ce moment (un
    simple téléchargement, sans rien changer aux fichiers ni à la base) ; sans internet, celles du
    dossier local."""
    donnees = Path(donnees)
    if distant and _a_une_origine(donnees) and _ok(donnees, "symbolic-ref", "-q", "HEAD"):
        branche = _branche(donnees)
        _ok(donnees, "fetch", "-q", "origin", branche)  # sans internet : la dernière copie connue
        ref = f"origin/{branche}"
        if _ok(donnees, "rev-parse", "--verify", "-q", ref):
            try:
                noms = _git(donnees, "ls-tree", "--name-only", f"{ref}:{presence.DOSSIER}").split()
            except ErreurSynchro:
                noms = []  # pas encore de dossier de présence
            return presence.lire_textes({n[:-5]: _git(donnees, "show", f"{ref}:{presence.DOSSIER}/{n}")
                                         for n in noms if n.endswith(".json")})
    dossier = donnees / presence.DOSSIER
    textes = {f.stem: f.read_text(encoding="utf-8") for f in sorted(dossier.glob("*.json"))} if dossier.exists() else {}
    return presence.lire_textes(textes)


def raison_echec(message: str) -> str:
    """Raison courte et lisible d'un échec de synchronisation (le message complet reste disponible)."""
    bas = message.lower()
    if message.startswith("Conflit"):
        return "Conflit : la même fiche a été modifiée des deux côtés (rien n'est perdu ; demander à Claude)."
    reseau = ("could not resolve host", "unable to access", "failed to connect", "connection timed out",
              "network is unreachable", "could not read from remote", "connexion", "timed out")
    if any(r in bas for r in reseau):
        return "Pas d'internet, ou GitHub injoignable : nouvel essai à la prochaine synchronisation."
    if "authentication" in bas or "permission denied" in bas or "403" in bas:
        return "Accès à GitHub refusé (identifiants à vérifier)."
    if "refusé" in bas or "rejected" in bas:
        return "Envoi refusé : l'autre côté a envoyé des changements entre-temps ; resynchroniser."
    return message.strip().splitlines()[0] if message.strip() else "Erreur inconnue"
