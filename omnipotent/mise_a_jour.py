"""Mise à jour du code d'omnipotent depuis l'interface, sans quitter ni relancer à la main.

Après chaque synchronisation, la version normale (installée avec git) regarde sur GitHub si ``main`` a
avancé (une PR fusionnée). Si oui, l'interface l'annonce, avec les PR arrivées et ce qui pourrait gêner.
« Mettre à jour » (ou « Synchroniser », quand rien ne gêne) avance le code (``git merge --ff-only``), puis
lance en arrière-plan la nouvelle version, qui arrête l'ancienne (le lanceur le fait déjà quand
l'empreinte du code a changé) ; la page se recharge seule quand l'empreinte du serveur change.

L'interface construite (``omnipotent/statique``) est rangée dans ``main`` par l'action « Après fusion »,
une minute ou deux après la fusion : tant qu'une modification de ``interface/`` n'est pas encore construite,
la mise à jour attend (« en préparation »), pour ne pas mêler le nouveau code et l'ancienne interface.
"""

import hashlib
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from omnipotent.processus import CREATE_NO_WINDOW, lancer

DOSSIER = Path(__file__).parent
STATIQUE = DOSSIER / "statique"
# sous Windows, la nouvelle version doit survivre à l'ancienne, qui la lance puis s'arrête
DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP = 0x00000008, 0x00000200
FUSION = re.compile(r"^Merge pull request #(\d+)")


class ErreurMiseAJour(Exception):
    pass


def version_code(dossier: Path = DOSSIER) -> str:
    """Empreinte du code installé (Python + interface construite).

    Un serveur lancé avant une mise à jour garde l'ancienne empreinte : le lanceur la compare à
    celle des fichiers sur le disque et redémarre le serveur quand elles diffèrent.
    """
    h = hashlib.sha256()
    fichiers = sorted(dossier.rglob("*.py")) + [dossier / "statique" / "index.html"]
    for f in fichiers:
        if f.is_file() and "__pycache__" not in f.parts:
            h.update(f.relative_to(dossier).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:12]


def _git(code: Path, *args: str, timeout: float = 120) -> str:
    r = lancer(["git", *args], cwd=code, capture_output=True, text=True, encoding="utf-8",
               errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise ErreurMiseAJour(f"git {args[0]} : {(r.stderr or r.stdout).strip()}")
    return r.stdout


def _ok(code: Path, *args: str) -> bool:
    return lancer(["git", *args], cwd=code, capture_output=True, timeout=60).returncode == 0


def prs_arrivees(code: Path, depuis: str = "HEAD", jusqua: str = "origin/main") -> list[dict]:
    """PR fusionnées entre deux versions (les plus récentes d'abord) : numéro et titre, lus dans les
    commits de fusion de GitHub (« Merge pull request #N from … », titre de la PR en dessous)."""
    sortie = _git(code, "log", "--merges", "--first-parent", "--format=%s%x1f%b%x1e", f"{depuis}..{jusqua}")
    prs = []
    for bloc in sortie.split("\x1e"):
        if "\x1f" not in bloc:
            continue
        sujet, corps = bloc.strip().split("\x1f", 1)
        m = FUSION.match(sujet)
        if m:
            titre = next((ligne.strip() for ligne in corps.splitlines() if ligne.strip()), "")
            prs.append({"numero": int(m.group(1)), "titre": titre})
    return prs


def interface_en_preparation(code: Path, jusqua: str = "origin/main") -> bool:
    """True si ``interface/`` a changé depuis la dernière interface construite rangée dans ``main``
    (l'action « Après fusion » n'est pas encore passée)."""
    construite = _git(code, "log", "-1", "--format=%H", jusqua, "--", "omnipotent/statique").strip()
    if not construite:
        return False
    return bool(_git(code, "log", "-1", "--format=%H", f"{construite}..{jusqua}", "--", "interface").strip())


class MiseAJour:
    """État de la mise à jour du code (pour /api/etat) et opérations : regarder, appliquer, relancer.

    ``commande`` : de quoi relancer la même interface (mêmes dossiers, même port…), sans navigateur ;
    ``lancer_processus`` : lance cette commande en arrière-plan (remplacé dans les tests)."""

    def __init__(self, code: Path, commande: list[str], lancer_processus=None, version: str | None = None):
        self.code = Path(code)
        self.commande = list(commande)
        self.lancer_processus = lancer_processus or lancer_en_arriere_plan
        self.version = version or version_code(self.code / "omnipotent")
        self.verrou = threading.Lock()
        self.etat: dict = {"disponible": False, "prs": [], "changements": 0, "composants": False,
                           "en_preparation": False, "erreur": "", "relance": False}

    def regarder(self, telecharger: bool = True) -> dict:
        """Télécharge ``main`` depuis GitHub (sans rien changer au code) et dit ce qui arriverait.

        Une erreur (pas d'internet, code changé sur ce PC) ne gêne pas la synchronisation : elle est
        seulement notée dans ``etat["erreur"]``."""
        with self.verrou:
            etat = {"disponible": False, "prs": [], "changements": 0, "composants": False,
                    "en_preparation": False, "erreur": "", "relance": self.etat.get("relance", False)}
            try:
                if telecharger:
                    _git(self.code, "fetch", "-q", "origin", "main", timeout=60)
                etat["changements"] = int(_git(self.code, "rev-list", "--count", "HEAD..origin/main").strip())
                if etat["changements"]:
                    etat["prs"] = prs_arrivees(self.code)
                    etat["composants"] = not _ok(self.code, "diff", "--quiet", "HEAD", "origin/main", "--",
                                                 "pyproject.toml")
                    etat["en_preparation"] = interface_en_preparation(self.code)
                    etat["erreur"] = self._empechement()
                    etat["disponible"] = not etat["erreur"]
            except (ErreurMiseAJour, OSError, subprocess.SubprocessError, ValueError) as e:
                etat["erreur"] = str(e)
            self.etat = etat
            return etat

    def _empechement(self) -> str:
        """Ce qui empêche d'avancer le code sans rien perdre (dit en clair), ou « »."""
        branche = _git(self.code, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if branche != "main":
            return f"le code de ce PC n'est pas sur « main » (branche « {branche} ») : mise à jour impossible d'ici"
        if not _ok(self.code, "merge-base", "--is-ancestor", "HEAD", "origin/main"):
            return "le code de ce PC a des changements à lui : mise à jour impossible d'ici"
        changes = _git(self.code, "status", "--porcelain", "--untracked-files=no").strip()
        if changes:
            noms = ", ".join(ligne[3:] for ligne in changes.splitlines()[:3])
            return f"des fichiers du code ont été modifiés sur ce PC ({noms}) : mise à jour impossible d'ici"
        return ""

    def risques(self, essais=None) -> list[str]:
        """Ce qui pourrait poser problème si on met à jour maintenant (côté serveur ; l'interface ajoute
        les fiches en cours de modification, qu'elle seule connaît)."""
        r = []
        if essais is not None and essais.etat.get("statut") in ("preparation", "lance"):
            from omnipotent.essai import ENVIRONNEMENT_TEST
            numero = essais.etat.get("numero")
            r.append(("l'environnement de test" if numero == ENVIRONNEMENT_TEST else f"un essai de la PR #{numero}")
                     + " est ouvert : il sera fermé")
        if self.etat.get("composants"):
            r.append("de nouveaux composants doivent être installés : omnipotent se fermera environ une minute, "
                     "et il faut internet pour les télécharger")
        return r

    def appliquer(self, progres=lambda *_: None) -> dict:
        """Avance le code sur ``origin/main`` (déjà téléchargé par ``regarder``), puis lance la nouvelle
        version si l'empreinte du code a changé. Renvoie ce qui a été fait."""
        etat = self.etat
        if etat.get("en_preparation"):
            raise ErreurMiseAJour("la nouvelle version est encore en préparation sur GitHub (interface en "
                                  "construction) : réessayer dans quelques minutes")
        if etat.get("erreur"):
            raise ErreurMiseAJour(etat["erreur"])
        if not etat.get("changements"):
            raise ErreurMiseAJour("pas de nouvelle version")
        progres("Mise à jour du code", 0, 0)
        _git(self.code, "merge", "--ff-only", "-q", "origin/main")
        relance = etat.get("composants") or version_code(self.code / "omnipotent") != self.version
        if relance:
            progres("Nouvelle version d'omnipotent : redémarrage…", 0, 0)
            commande = [x for x in self.commande if x != "--installer-composants"]
            if etat.get("composants"):
                commande.append("--installer-composants")
            self.lancer_processus(commande, self.code)
        self.etat = {**etat, "disponible": False, "changements": 0, "relance": relance}
        return {"code": "relance" if relance else "a-jour", "prs": etat.get("prs", [])}


def au_lancement(code: Path, attente: float = 180, pause: float = 10, afficher=print,
                 dormir=time.sleep) -> dict:
    """À l'ouverture par le raccourci (``omnipotent.bat``, avant de lancer l'interface) : prend toute seule la
    nouvelle version, avec les mêmes vérifications que le bouton « Mettre à jour » (Kothor, 17/12 : l'encadré
    ne sert que quand omnipotent est déjà ouvert).

    Juste après une fusion, GitHub construit l'interface (« en préparation ») : on attend qu'elle soit prête,
    ``attente`` secondes au plus, en regardant toutes les ``pause`` secondes. Toute gêne (pas d'internet, code
    changé sur ce PC, construction trop longue) est dite, et omnipotent s'ouvre avec la version actuelle."""
    m = MiseAJour(code, [], lancer_processus=lambda *_: None, version="-")

    def regarder() -> tuple[dict, bool]:
        etat = m.regarder()
        # le « git pull » du lanceur a peut-être déjà pris la fusion sans son interface : on regarde main
        # elle-même, pas seulement ce qui manque à ce PC
        try:
            return etat, not etat["erreur"] and interface_en_preparation(code)
        except (ErreurMiseAJour, OSError, subprocess.SubprocessError):
            return etat, False

    etat, preparation = regarder()
    for _ in range(int(attente // pause)):
        if not preparation:
            break
        afficher("Nouvelle version en préparation sur GitHub : on attend qu'elle soit prête…")
        dormir(pause)
        etat, preparation = regarder()
    if preparation:
        raison = "la nouvelle version n'est pas encore prête sur GitHub"
        afficher(f"Code non mis à jour ({raison}) : on continue avec la version actuelle.")
        return {"code": "erreur", "erreur": raison, "prs": []}
    if not etat["changements"]:
        return {"code": "a-jour", "prs": []}
    if etat["erreur"]:
        raison = etat["erreur"]
        afficher(f"Code non mis à jour ({raison}) : on continue avec la version actuelle.")
        return {"code": "erreur", "erreur": raison, "prs": []}
    try:
        _git(code, "merge", "--ff-only", "-q", "origin/main")
    except (ErreurMiseAJour, OSError, subprocess.SubprocessError) as e:
        afficher(f"Code non mis à jour ({e}) : on continue avec la version actuelle.")
        return {"code": "erreur", "erreur": str(e), "prs": []}
    for pr in etat["prs"]:
        afficher(f"Nouveau : PR #{pr['numero']} {pr['titre']}")
    return {"code": "mis-a-jour", "prs": etat["prs"]}


def lancer_en_arriere_plan(commande: list[str], dossier: Path) -> subprocess.Popen:
    """Lance la nouvelle version, détachée : elle continue quand l'ancienne s'arrête."""
    options: dict = {"cwd": dossier, "stdin": subprocess.DEVNULL, "close_fds": True}
    if sys.platform == "win32":
        options["creationflags"] = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    else:
        options["start_new_session"] = True
    return subprocess.Popen(commande, **options)


def installer_composants(code: Path) -> bool:
    """``pip install -e .`` (après l'arrêt de l'ancienne version, qui tient ses fichiers ouverts sous Windows)."""
    python = Path(sys.executable)
    console = python.with_name("python.exe")  # pythonw.exe n'a pas de console, pip marche mieux avec python.exe
    if python.name.lower() == "pythonw.exe" and console.is_file():
        python = console
    r = lancer([str(python), "-m", "pip", "install", "-q", "-e", "."], cwd=code, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"Installation des composants impossible : {(r.stderr or r.stdout).strip()}", flush=True)
    return r.returncode == 0
