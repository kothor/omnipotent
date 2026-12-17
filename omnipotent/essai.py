"""Essayer une demande de fusion (pull request) avant de la fusionner.

Depuis l'interface (bouton « Tests »), Kothor choisit une PR dans la liste des PR
ouvertes (ou « Ouvrir un environnement de test » : la version actuelle, sans PR, voir ``ENVIRONNEMENT_TEST``). omnipotent télécharge le code de cette PR dans ``essais/pr-N`` (à côté du code
normal, jamais à sa place), y recopie la base (copie légère : l'historique ancien en moins), et lance cette version sur un autre port, sans
dossier de données : elle ne synchronise rien et n'envoie rien. Ce qu'on y modifie reste dans la
copie, effacée à la fermeture de l'essai. La version normale continue de tourner pendant ce temps.

La liste vient de l'API de GitHub, avec les identifiants que git utilise déjà pour la
synchronisation (``git credential fill``) : pas de jeton à créer. Si GitHub ne répond pas,
repli sur ``git ls-remote`` (numéros seulement, PR déjà fusionnées retirées).
"""

import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import tomllib
import traceback
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from omnipotent.processus import CREATE_NO_WINDOW, lancer

PORT_ESSAI = 8766
# « Ouvrir un environnement de test » (panneau « Tests ») : la version actuelle d'omnipotent, sans PR, sur la même
# copie de la base qu'un essai de PR. Elle passe partout sous ce numéro (aucune PR ne porte le numéro 0).
ENVIRONNEMENT_TEST = 0
VARIABLE = "OMNIPOTENT_ESSAI"  # décrit l'essai à la version lancée (bandeau, bouton de retour)
_SANS_INVITE = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}


class ErreurEssai(Exception):
    pass


def nom_essai(numero) -> str:
    """« la PR #12 », ou « l'environnement de test » (numéro 0) : pour les messages et le journal."""
    return "l'environnement de test" if numero == ENVIRONNEMENT_TEST else f"la PR #{numero}"


def info_essai() -> dict | None:
    """Pour la version lancée en essai : numéro, titre et adresse de retour (sinon None)."""
    texte = os.environ.get(VARIABLE)
    if not texte:
        return None
    try:
        d = json.loads(texte)
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    # la rubrique « À tester » est lue par la version qui lance l'essai (souvent plus ancienne) : les étapes
    # sont recalculées ici, avec le code de la PR essayée, si elle ne les a pas données
    for r in d.get("a_tester") or []:
        if isinstance(r, dict) and not all("morceaux" in e for e in r.get("etapes") or [{}]):
            r["etapes"] = etapes(r.get("texte") or "")
    return d


def lieux_essai(racine: Path) -> tuple[Path, Path]:
    """Pour une version d'essai : (dossier de l'essai, dossier qui contient le code normal et ses voisins
    omnipotent-donnees et omnipotent-copies). L'essai d'une PR tourne avec son code dans ``essais/pr-N`` ;
    l'environnement de test, avec le code normal et sa base dans ``essais/test`` : la version qui lance l'essai
    donne les deux chemins (repli, si elle est plus ancienne : le code est dans ``essais/pr-N``)."""
    info = info_essai() or {}
    dossier = Path(info["dossier"]) if info.get("dossier") else Path(racine)
    normal = Path(info["code_normal"]) if info.get("code_normal") else Path(racine).parent.parent
    return dossier, normal.parent


def _git(code: Path, *args: str, entree: str | None = None, timeout: float = 120) -> str:
    r = lancer(["git", "-c", "core.autocrlf=false", *args], cwd=code, capture_output=True, text=True,
               encoding="utf-8", errors="replace", input=entree, timeout=timeout,
               env={**os.environ, **_SANS_INVITE})
    if r.returncode != 0:
        raise ErreurEssai(f"git {args[0]} : {(r.stderr or r.stdout).strip()}")
    return r.stdout


def depot_github(url: str) -> tuple[str, str] | None:
    """« https://github.com/kothor/omnipotent.git » → (« kothor », « omnipotent »)."""
    m = re.search(r"github\.com[/:]([^/]+)/([^/]+?)(?:\.git)?/?$", url.strip())
    return (m.group(1), m.group(2)) if m else None


_JETONS: dict[str, tuple[float, str | None]] = {}
DUREE_JETON = 120  # secondes : un essai demande le jeton plusieurs fois, git n'est appelé qu'une fois


def jeton(code: Path) -> str | None:
    """Le mot de passe (jeton) que git utilise pour github.com, sans rien demander à l'écran. Gardé deux minutes :
    sous Windows, chaque demande lance le gestionnaire d'identifiants de git (lent)."""
    cle = str(Path(code).resolve())
    if cle in _JETONS and time.monotonic() - _JETONS[cle][0] < DUREE_JETON:
        return _JETONS[cle][1]
    valeur = _jeton(code)
    _JETONS[cle] = (time.monotonic(), valeur)
    return valeur


def _jeton(code: Path) -> str | None:
    try:
        sortie = _git(code, "credential", "fill", entree="protocol=https\nhost=github.com\n\n", timeout=20)
    except (ErreurEssai, OSError, subprocess.TimeoutExpired):
        return None
    for ligne in sortie.splitlines():
        if ligne.startswith("password="):
            return ligne[len("password="):] or None
    return None


def _api_github(chemin: str, jeton_: str | None, timeout: float = 15):
    req = urllib.request.Request("https://api.github.com" + chemin, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "omnipotent",
        **({"Authorization": f"Bearer {jeton_}"} if jeton_ else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # la redirection arrive comme une erreur 302, avec l'adresse dans « Location »


def _telecharger_github(chemin: str, jeton_: str | None, timeout: float = 60) -> bytes:
    """Télécharge un fichier de l'API (artefact) : GitHub redirige vers une adresse signée, à appeler
    sans le jeton."""
    req = urllib.request.Request("https://api.github.com" + chemin, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "omnipotent",
        **({"Authorization": f"Bearer {jeton_}"} if jeton_ else {})})
    try:
        with urllib.request.build_opener(_SansRedirection).open(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308) or not e.headers.get("Location"):
            raise
        adresse = e.headers["Location"]
    with urllib.request.urlopen(urllib.request.Request(adresse, headers={"User-Agent": "omnipotent"}),
                                timeout=timeout) as r:
        return r.read()


def interface_construite(code: Path, sha: str, api=None, telecharger=None) -> bytes | None:
    """L'interface construite par GitHub pour ce commit (artefact « interface » des vérifications de la
    PR), en zip ; None si elle n'existe pas (encore) ou si GitHub ne répond pas."""
    api, telecharger = api or _api_github, telecharger or _telecharger_github
    try:
        depot = depot_github(_git(Path(code), "config", "--get", "remote.origin.url"))
        if not depot:
            return None
        j = jeton(Path(code))
        runs = api(f"/repos/{depot[0]}/{depot[1]}/actions/runs?head_sha={sha}&per_page=20", j)
        for run in sorted(runs.get("workflow_runs", []), key=lambda r: r.get("created_at", ""), reverse=True):
            artefacts = api(f"/repos/{depot[0]}/{depot[1]}/actions/runs/{run['id']}/artifacts", j)
            for a in artefacts.get("artifacts", []):
                if a.get("name") == "interface" and not a.get("expired"):
                    return telecharger(f"/repos/{depot[0]}/{depot[1]}/actions/artifacts/{a['id']}/zip", j)
    except (ErreurEssai, urllib.error.URLError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return None


# Le dépôt est public : n'importe qui peut ouvrir une PR (depuis une copie du dépôt, « fork »). Essayer une
# PR lance son code sur le PC : seules les PR de confiance sont proposées et acceptées, c'est-à-dire
# écrites par ces comptes ET dont la branche est dans le dépôt lui-même (pas dans une copie).
AUTEURS_DE_CONFIANCE = {"kothor", "claude", "claude[bot]"}


def de_confiance(pr: dict, depot: tuple[str, str]) -> bool:
    """La PR (réponse de l'API GitHub) vient-elle d'un auteur de confiance, depuis le dépôt lui-même ?"""
    auteur = ((pr.get("user") or {}).get("login") or "").lower()
    branche = ((pr.get("head") or {}).get("repo") or {}).get("full_name") or ""
    return auteur in AUTEURS_DE_CONFIANCE and branche.lower() == f"{depot[0]}/{depot[1]}".lower()


def prs_ouvertes(code: Path, api=_api_github) -> dict:
    """{"prs": [{numero, titre, auteur, maj, brouillon}], "complet": bool, "remarque": str}.

    Seulement les PR de confiance (voir ``de_confiance``). Sans réponse de GitHub, aucune : on ne peut
    pas savoir d'où vient une PR, donc on n'en propose pas."""
    code = Path(code)
    depot = depot_github(_git(code, "config", "--get", "remote.origin.url").strip())
    if not depot:
        return {"prs": [], "complet": False, "remarque": "le dépôt d'origine n'est pas sur GitHub."}
    try:
        liste = api(f"/repos/{depot[0]}/{depot[1]}/pulls?state=open&per_page=50&sort=created&direction=desc",
                    jeton(code))
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as e:
        return {"prs": [], "complet": False, "remarque": (
            f"GitHub n'a pas donné la liste ({e}). Sans elle, impossible de vérifier qui a écrit les PR : "
            "par prudence, aucune n'est proposée. Réessaie quand la connexion revient.")}
    sures = [p for p in liste if de_confiance(p, depot)]
    masquees = len(liste) - len(sures)
    return {"complet": True, "masquees": masquees,
            "remarque": (f"{masquees} PR masquée(s) : écrite(s) par quelqu'un d'autre que Kothor ou Claude, "
                         "ou venant d'une copie du dépôt. Leur code ne sera pas lancé sur ce PC.") if masquees else "",
            "prs": [{"numero": p["number"], "titre": p["title"], "auteur": (p.get("user") or {}).get("login", ""),
                     "maj": p.get("updated_at", ""), "brouillon": bool(p.get("draft")),
                     "url": adresse_pr(depot, p["number"]), "consigne": consigne_test(p.get("body"))}
                    for p in sures]}


def adresse_pr(depot: tuple[str, str], numero: int) -> str:
    """La page de la PR sur GitHub (description, fichiers changés, bouton de fusion)."""
    return f"https://github.com/{depot[0]}/{depot[1]}/pull/{int(numero)}"


_SANS_TESTER = re.compile(r"[àa]\s+fusionner\s+sans\s+tester", re.IGNORECASE)
_TESTER_AVANT = re.compile(r"[àa]\s+tester\s+avant", re.IGNORECASE)


def consigne_test(texte: str | None) -> str:
    """Ce que la PR dit en tête : « sans tester » (à fusionner sans tester), « tester avant » (à tester avant
    de fusionner) ou "" (rien dit). Seul le début compte, avant le premier titre (« ## … ») : plus bas, les
    mêmes mots peuvent apparaître dans une autre rubrique."""
    debut = re.split(r"^\s{0,3}#{1,6}\s", re.sub(r"<!--.*?-->", "", texte or "", flags=re.DOTALL),
                     maxsplit=1, flags=re.MULTILINE)[0]
    if _TESTER_AVANT.search(debut):
        return "tester avant"
    if _SANS_TESTER.search(debut):
        return "sans tester"
    return ""


def infos_pr(code: Path, numero: int, api=None) -> dict:
    """Adresse GitHub de la PR et sa consigne de test (vide si GitHub ne répond pas)."""
    api = api or _api_github
    try:
        depot = depot_github(_git(Path(code), "config", "--get", "remote.origin.url"))
        if not depot:
            return {"url": "", "consigne": ""}
        pr = api(f"/repos/{depot[0]}/{depot[1]}/pulls/{numero}", jeton(Path(code)))
        return {"url": adresse_pr(depot, numero), "consigne": consigne_test(pr.get("body"))}
    except (ErreurEssai, urllib.error.URLError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"url": "", "consigne": ""}


def verifier_pr(code: Path, numero: int, api=_api_github) -> str:
    """Vérifie juste avant l'essai que la PR est de confiance ; renvoie le commit (sha) attendu."""
    depot = depot_github(_git(Path(code), "config", "--get", "remote.origin.url").strip())
    if not depot:
        raise ErreurEssai("le dépôt d'origine n'est pas sur GitHub : impossible de vérifier la PR")
    try:
        pr = api(f"/repos/{depot[0]}/{depot[1]}/pulls/{numero}", jeton(Path(code)))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ErreurEssai(f"GitHub ne répond pas ({e}) : impossible de vérifier la PR, essai annulé") from e
    if not de_confiance(pr, depot):
        raise ErreurEssai(f"PR #{numero} refusée : elle n'a pas été écrite par Kothor ou Claude dans ce dépôt. "
                          "Son code n'est pas lancé sur ce PC.")
    if pr.get("state") != "open":
        raise ErreurEssai(f"la PR #{numero} n'est plus ouverte")
    return (pr.get("head") or {}).get("sha") or ""


_TITRE = re.compile(r"^\s{0,3}(#{1,6})\s*(.*?)\s*#*\s*$")
_A_TESTER = re.compile(r"^(?:\*\*)?\s*[àa]\s+tester\s*(?:\*\*)?\s*:?\s*$", re.IGNORECASE)


def section_a_tester(texte: str | None) -> str:
    """La rubrique « À tester » d'un texte Markdown (titre « ## À tester » ou ligne « **À tester** »),
    jusqu'au titre suivant ; chaîne vide s'il n'y en a pas."""
    lignes = (texte or "").replace("\r\n", "\n").split("\n")
    debut = niveau = None
    for i, ligne in enumerate(lignes):
        m = _TITRE.match(ligne)
        if debut is None:
            if m and _A_TESTER.match(m.group(2)):
                debut, niveau = i + 1, len(m.group(1))
            elif not m and _A_TESTER.match(ligne.strip()):
                debut, niveau = i + 1, 7  # ligne en gras : s'arrête au premier titre
        elif m and len(m.group(1)) <= niveau:
            return "\n".join(lignes[debut:i]).strip()
    return "\n".join(lignes[debut:]).strip() if debut is not None else ""


VERBES = ("ouvrir", "liste", "chercher", "cliquer", "filtrer", "page")
_ACTION = re.compile(r"`\s*(" + "|".join(VERBES) + r")\s*:\s*([^`]*?)\s*`", re.IGNORECASE)
_ETAPE = re.compile(r"^\s{0,3}(?:[-*]|\d+[.)])\s+(.*)$")


def etapes(section: str) -> list[dict]:
    """Les étapes (éléments de liste) d'une rubrique « À tester », avec leurs actions entre accents graves,
    dans l'ordre : « Ouvrir les factions `liste: Faction`, filtrer `filtrer: Nom = anarch` » →
    ``actions`` = [{"verbe": "liste", "argument": "Faction"}, {"verbe": "filtrer", "argument": "Nom = anarch"}]
    et ``morceaux`` = le texte de l'étape coupé autour des actions, laissées à leur place :
    [{"texte": "Ouvrir les factions "}, {"action": 0}, {"texte": ", filtrer "}, {"action": 1}].
    L'interface affiche chaque action comme un lien qui la joue. ``texte`` = l'étape sans ses actions.
    Une étape sans action (à regarder) a ``actions`` vide et un seul morceau de texte."""
    brutes: list[str] = []
    for ligne in (section or "").split("\n"):
        if m := _ETAPE.match(ligne):
            brutes.append(m.group(1).strip())
        elif brutes and ligne.startswith("   ") and ligne.strip():  # suite de l'étape précédente
            brutes[-1] += " " + ligne.strip()
    res = []
    for brute in brutes:
        actions, morceaux, debut = [], [], 0
        for a in _ACTION.finditer(brute):
            if brute[debut:a.start()]:
                morceaux.append({"texte": brute[debut:a.start()]})
            morceaux.append({"action": len(actions)})
            actions.append({"verbe": a.group(1).lower(), "argument": a.group(2)})
            debut = a.end()
        if brute[debut:]:
            morceaux.append({"texte": brute[debut:]})
        texte = re.sub(r"\s+([,.)])", r"\1", re.sub(r"\s{2,}", " ", _ACTION.sub("", brute))).strip()
        res.append({"texte": texte.rstrip(" ,;") if actions else texte, "actions": actions, "morceaux": morceaux})
    return res


def a_tester(code: Path, numero: int, api=None) -> list[dict]:
    """Rubriques « À tester » de la PR : sa description, puis ses commentaires qui en ont une
    (du plus ancien au plus récent). Liste vide si GitHub ne répond pas."""
    api = api or _api_github
    try:
        depot = depot_github(_git(Path(code), "config", "--get", "remote.origin.url"))
        if not depot:
            return []
        j = jeton(Path(code))
        pr = api(f"/repos/{depot[0]}/{depot[1]}/pulls/{numero}", j)
        res = []
        if t := section_a_tester(pr.get("body")):
            res.append({"source": "Description de la PR", "texte": t, "etapes": etapes(t)})
        for c in api(f"/repos/{depot[0]}/{depot[1]}/issues/{numero}/comments?per_page=100", j):
            if ((c.get("user") or {}).get("login") or "").lower() not in AUTEURS_DE_CONFIANCE:
                continue  # dépôt public : un commentaire d'inconnu n'est pas affiché
            if t := section_a_tester(c.get("body")):
                qui = (c.get("user") or {}).get("login", "?")
                res.append({"source": f"Commentaire de {qui} ({(c.get('created_at') or '')[:10]})", "texte": t,
                            "etapes": etapes(t)})
        return res
    except (ErreurEssai, urllib.error.URLError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def dependances(pyproject: Path) -> list[str]:
    try:
        return sorted(tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"].get("dependencies", []))
    except (OSError, ValueError, KeyError):
        return []


HISTORIQUE_ESSAI = 2000  # changements de l'historique gardés dans la copie d'essai (les plus récents)


def copier_base(source: Path, cible: Path, historique: int | None = None, complete: bool = False) -> None:
    """Copie cohérente de la base pour un essai, même ouverte ailleurs.

    Copie « légère » : toutes les tables (fiches, liens, recherche…) mais seulement les ``historique``
    derniers changements de l'historique (``HISTORIQUE_ESSAI`` par défaut), qui pèse à lui seul les deux tiers de la base (chaque modification
    y garde la fiche entière, avant et après). Bien moins à écrire puis à effacer sur le disque.
    ``complete=True`` : copie complète, page à page."""
    source, cible = Path(source), Path(cible)
    cible.parent.mkdir(parents=True, exist_ok=True)
    for f in (cible, cible.with_name(cible.name + "-wal"), cible.with_name(cible.name + "-shm")):
        f.unlink(missing_ok=True)
    if complete:
        src = sqlite3.connect(source)
        dst = sqlite3.connect(cible)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return
    dst = sqlite3.connect(cible, isolation_level=None)
    try:
        dst.execute("PRAGMA journal_mode=OFF")  # copie neuve : rien à protéger pendant l'écriture
        dst.execute("PRAGMA synchronous=OFF")
        dst.execute("ATTACH DATABASE ? AS s", (str(source),))
        dst.execute("BEGIN")  # une seule lecture de la source : une copie cohérente
        objets = dst.execute("SELECT type, name, sql FROM s.sqlite_master WHERE sql IS NOT NULL "
                             "ORDER BY rowid").fetchall()
        virtuelles = [n for t, n, q in objets if t == "table" and q.upper().startswith("CREATE VIRTUAL")]

        def ombre(nom: str) -> bool:  # table interne d'une table virtuelle (index de la recherche)
            return any(nom.startswith(v + "_") for v in virtuelles)

        tables = [n for t, n, q in objets if t == "table" and n not in virtuelles and not n.startswith("sqlite_")]
        for t, n, q in objets:  # les tables virtuelles créent elles-mêmes leurs tables internes
            if t == "table" and not n.startswith("sqlite_") and not ombre(n):
                dst.execute(q)
        for n in tables:
            nom = n.replace('"', '""')
            if ombre(n):
                dst.execute(f'DELETE FROM main."{nom}"')
            if n == "historique":
                dst.execute("INSERT INTO main.historique SELECT * FROM s.historique ORDER BY id DESC LIMIT ?",
                            (max(0, int(HISTORIQUE_ESSAI if historique is None else historique)),))
            else:
                dst.execute(f'INSERT INTO main."{nom}" SELECT * FROM s."{nom}"')
        speciales = {n for (n,) in dst.execute("SELECT name FROM s.sqlite_master WHERE name LIKE 'sqlite_%'")}
        if "sqlite_sequence" in speciales:
            dst.execute("DELETE FROM main.sqlite_sequence")
            dst.execute("INSERT INTO main.sqlite_sequence SELECT * FROM s.sqlite_sequence")
        for t, n, q in objets:  # index et déclencheurs après les données (plus rapide, et rien ne se déclenche)
            if t in ("index", "trigger", "view"):
                dst.execute(q)
        if "sqlite_stat1" in speciales:
            dst.execute("ANALYZE sqlite_schema")
            dst.execute("DELETE FROM main.sqlite_stat1")
            dst.execute("INSERT INTO main.sqlite_stat1 SELECT * FROM s.sqlite_stat1")
        version = dst.execute("PRAGMA s.user_version").fetchone()[0]
        dst.execute(f"PRAGMA main.user_version={int(version)}")
        dst.execute("COMMIT")
        dst.execute("DETACH DATABASE s")
        dst.execute("PRAGMA journal_mode=WAL")
    finally:
        dst.close()


def _annexes(base: Path) -> list[Path]:
    return [base.with_name(base.name + "-wal"), base.with_name(base.name + "-shm")]


def _wal_non_vide(base: Path) -> bool:
    """Des changements restés dans le journal (-wal) : la base a été modifiée (ou l'essai a été coupé net)."""
    wal = _annexes(base)[0]
    return wal.exists() and wal.stat().st_size > 0


def _deplacer(source: Path, cible: Path) -> None:
    """Déplace un fichier (instantané sur le même disque) ; sous Windows, il peut rester verrouillé un instant."""
    for i in range(10):
        try:
            source.replace(cible)
            return
        except PermissionError:
            if i == 9:
                raise
            time.sleep(0.5)


def _noter(texte: str) -> None:
    """Une ligne dans le journal de la version normale (omnipotent.log) : une écriture qui échoue n'arrête rien."""
    try:
        print(texte, flush=True)
    except Exception:  # noqa: BLE001, S110 — le journal n'est qu'une aide
        pass


def _python_de(venv: Path) -> Path:
    if sys.platform == "win32":
        return venv / "Scripts" / ("pythonw.exe" if (venv / "Scripts" / "pythonw.exe").exists() else "python.exe")
    return venv / "bin" / "python"


def _effacer(dossier: Path) -> None:
    for _ in range(10):  # sous Windows, les fichiers peuvent rester verrouillés un instant après l'arrêt
        shutil.rmtree(dossier, ignore_errors=True)
        if not dossier.exists():
            return
        time.sleep(0.5)


# une préparation plus longue que ça : le journal de la version normale note où elle en est (pile du fil)
ALERTE_PREPARATION = 60.0


class Essais:
    """Prépare, lance et ferme la version d'essai d'une PR (une seule à la fois)."""

    def __init__(self, code: Path, base: Path, url_principale: str, port: int = PORT_ESSAI,
                 python: str | None = None, api=_api_github, telecharger=_telecharger_github):
        self.code = Path(code)
        self.base = Path(base)
        self.dossier = self.code / "essais"
        self.url_principale = url_principale
        self.port = port
        self.python = python or sys.executable
        self.api = api
        self.telecharger = telecharger
        self.verrou = threading.Lock()
        self.processus: subprocess.Popen | None = None
        self.etat: dict = {"statut": "aucun"}  # aucun | preparation | lance | erreur
        self.durees: list[tuple[str, float]] = []  # (étape, secondes) de la dernière préparation
        self._etape_en_cours: tuple[str, float] | None = None
        # copie de la base gardée d'un essai à l'autre (tant que l'essai n'y a rien changé), avec sa date
        self.gardee = self.dossier / "base-gardee.db"
        self._infos_gardee = self.dossier / "base-gardee.json"
        self._copie_en_avance: threading.Thread | None = None
        self._fil: threading.Thread | None = None  # fil de la préparation en cours

    def _numero_en_marche(self) -> int | None:
        """Numéro de la PR de la version d'essai qui répond sur le port de l'essai, ou None."""
        if not self._repond():
            return None
        try:
            with urllib.request.urlopen(self.url + "api/etat", timeout=5) as r:
                essai = json.load(r).get("essai") or {}
            return int(essai["numero"]) if isinstance(essai, dict) and essai.get("numero") is not None else None
        except (OSError, ValueError, AttributeError, TypeError, KeyError):
            return None

    def etat_courant(self) -> dict:
        """État montré dans l'interface. Une préparation qui ne finit pas proprement ne bloque jamais le panneau :
        si la version d'essai de la PR répond déjà, elle est ouverte ; si la préparation s'est arrêtée net (sans
        noter ni « lancé » ni « erreur »), c'est une erreur, avec le détail dans omnipotent.log."""
        etat = dict(self.etat)
        if etat.get("statut") != "preparation":
            return etat
        fil, numero = self._fil, etat.get("numero")
        nouveau = None
        if fil is not None and not fil.is_alive():
            nouveau = {"statut": "erreur", "numero": numero, "titre": etat.get("titre", ""), "erreur": (
                "La préparation de l'essai s'est arrêtée sans message (le détail est dans omnipotent.log, à côté "
                "du code). Relance l'essai.")}
        elif self.processus is not None and numero is not None and self._numero_en_marche() == numero:
            nouveau = {"statut": "lance", "numero": numero, "titre": etat.get("titre", ""), "url": self.url}
        if nouveau is None:
            return etat
        with self.verrou:
            if self.etat.get("statut") == "preparation" and self.etat.get("numero") == numero:
                self.etat = nouveau
            return dict(self.etat)

    def retrouver(self) -> bool:
        """Au démarrage de la version normale : un essai lancé avant (omnipotent a redémarré pendant ou après sa
        préparation) tourne-t-il encore ? Si oui, il est repris : bouton « Essai en cours », fermeture possible."""
        if self.etat["statut"] != "aucun" or not self._repond():
            return False
        try:
            with urllib.request.urlopen(self.url + "api/etat", timeout=5) as r:
                essai = json.load(r).get("essai") or {}
        except (OSError, ValueError, AttributeError):
            return False
        if not isinstance(essai, dict) or essai.get("numero") is None:
            return False
        with self.verrou:
            if self.etat["statut"] == "aucun":
                self.etat = {"statut": "lance", "numero": essai["numero"], "titre": essai.get("titre", ""),
                             "url": self.url}
        return True

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def lister(self) -> dict:
        return prs_ouvertes(self.code, self.api)

    # copie gardée ---------------------------------------------------------------------------------
    def date_gardee(self) -> str | None:
        """Date (ISO) de la copie gardée, si elle est là et utilisable ; sinon None."""
        try:
            infos = json.loads(self._infos_gardee.read_text(encoding="utf-8"))
            st = self.gardee.stat()
        except (OSError, ValueError):
            return None
        if (st.st_size, st.st_mtime_ns) != (infos.get("taille"), infos.get("modifiee")) or _wal_non_vide(self.gardee):
            return None
        return infos.get("copiee_le")

    def _noter_gardee(self, chemin: Path, copiee_le: str) -> None:
        st = chemin.stat()
        (chemin.parent / "base-essai.json").write_text(json.dumps(
            {"copiee_le": copiee_le, "taille": st.st_size, "modifiee": st.st_mtime_ns}), encoding="utf-8")

    def _oublier_gardee(self) -> None:
        for f in (self.gardee, self._infos_gardee, *_annexes(self.gardee)):
            f.unlink(missing_ok=True)

    def copier_en_avance(self, copier=None) -> bool:
        """Dès que la liste des PR s'ouvre : prépare la copie gardée en arrière-plan s'il n'y en a pas, pour que
        l'essai choisi démarre sans attendre la copie. Renvoie True si une copie a été lancée."""
        with self.verrou:
            if self.etat["statut"] in ("preparation", "lance") or self.date_gardee() is not None or (
                    self._copie_en_avance is not None and self._copie_en_avance.is_alive()):
                return False
            self._copie_en_avance = threading.Thread(target=self._copier_gardee, args=(copier or copier_base,),
                                                     daemon=True)
            self._copie_en_avance.start()
        return True

    def _copier_gardee(self, copier) -> None:
        provisoire = self.dossier / "base-en-copie.db"
        try:
            self.dossier.mkdir(parents=True, exist_ok=True)
            self._oublier_gardee()
            le = datetime.now().astimezone().isoformat(timespec="seconds")
            copier(self.base, provisoire)
            provisoire.replace(self.gardee)
            st = self.gardee.stat()
            self._infos_gardee.write_text(json.dumps({"copiee_le": le, "taille": st.st_size,
                                                      "modifiee": st.st_mtime_ns}), encoding="utf-8")
        except Exception:  # noqa: BLE001 — l'essai refera la copie lui-même
            for f in (provisoire, *_annexes(provisoire)):
                f.unlink(missing_ok=True)

    def _prendre_base(self, cible: Path, copier, rafraichir: bool) -> str:
        """Met la base de l'essai en place : la copie gardée si elle est utilisable (déplacée, instantané), sinon
        une copie neuve. Renvoie sa date (ISO)."""
        if self._copie_en_avance is not None:
            self._etape("Copie de ta base (commencée à l'ouverture de la liste)")
            self._copie_en_avance.join()
            self._copie_en_avance = None
        le = None if rafraichir else self.date_gardee()
        if le is not None:
            self._etape("Reprise de la copie de ta base du dernier essai")
            _deplacer(self.gardee, cible)
            self._infos_gardee.unlink(missing_ok=True)
        else:
            self._etape("Copie de ta base (tes vraies données ne sont pas touchées)")
            self._oublier_gardee()
            le = datetime.now().astimezone().isoformat(timespec="seconds")
            copier(self.base, cible)
        self._noter_gardee(cible, le)
        return le

    def _garder_base(self, dossier: Path) -> None:
        """À la fermeture : la base de l'essai est gardée pour le prochain, si l'essai n'y a rien changé."""
        base, infos = dossier / "omnipotent.db", dossier / "base-essai.json"
        try:
            i = json.loads(infos.read_text(encoding="utf-8"))
            st = base.stat()
        except (OSError, ValueError):
            return
        if (st.st_size, st.st_mtime_ns) != (i.get("taille"), i.get("modifiee")) or _wal_non_vide(base):
            return  # l'essai a écrit dedans : copie neuve au prochain essai
        try:
            self._oublier_gardee()
            _deplacer(base, self.gardee)
            for f in _annexes(base):
                f.unlink(missing_ok=True)
            self._infos_gardee.write_text(json.dumps(i), encoding="utf-8")
        except OSError:
            self._oublier_gardee()

    def lancer(self, numero: int, titre: str = "", copier=None, attente: float = 90, rafraichir: bool = False) -> bool:
        """Prépare et lance l'essai en arrière-plan (avancement dans ``etat``). ``copier`` : fonction
        qui fait la copie de la base (par défaut ``copier_base`` ; l'interface l'appelle hors synchronisation).
        ``rafraichir`` : copie neuve de la base, même si celle du dernier essai est gardée (bouton « Mettre à jour
        les données »)."""
        with self.verrou:
            if self.etat["statut"] == "preparation":
                return False
            self.etat = {"statut": "preparation", "numero": numero, "titre": titre, "etape": "Démarrage"}
            self._fil = threading.Thread(target=self._preparer, daemon=True,
                                         args=(int(numero), titre, copier or copier_base, attente, rafraichir))
            self._fil.start()
        return True

    def _etape(self, texte: str) -> None:
        """Passe à l'étape suivante, en notant la durée de la précédente."""
        maintenant = time.monotonic()
        if self._etape_en_cours is not None:
            self.durees.append((self._etape_en_cours[0], maintenant - self._etape_en_cours[1]))
        self._etape_en_cours = (texte, maintenant)
        self.etat["etape"] = texte

    def _noter_durees(self, numero: int, issue: str) -> None:
        """Durée de chaque étape de la préparation, dans le journal de la version normale (omnipotent.log, à
        côté du code) : il reste après la fermeture de l'essai, pour voir ce qui est lent sur le PC."""
        if self._etape_en_cours is not None:
            self.durees.append((self._etape_en_cours[0], time.monotonic() - self._etape_en_cours[1]))
            self._etape_en_cours = None
        lignes = [f"Essai de {nom_essai(numero)} ({issue}) : préparé en {sum(d for _, d in self.durees):.1f} s"]
        lignes += [f"  {d:6.1f} s  {texte}" for texte, d in self.durees]
        _noter("\n".join(lignes))

    def _noter_blocage(self, fil: int, numero: int) -> None:
        """La préparation dure plus que prévu : où en est-elle ? (pile du fil, dans omnipotent.log)"""
        if self.etat.get("statut") != "preparation":
            return
        pile = sys._current_frames().get(fil)
        _noter(f"Essai de {nom_essai(numero)} : préparation encore en cours après {ALERTE_PREPARATION:.0f} s, à l'étape "
               f"« {self.etat.get('etape', '')} ». Où elle en est :\n"
               + ("".join(traceback.format_stack(pile)) if pile is not None else "(fil introuvable)"))

    def _preparer(self, numero: int, titre: str, copier, attente: float, rafraichir: bool = False) -> None:
        alerte = threading.Timer(ALERTE_PREPARATION, self._noter_blocage, args=(threading.get_ident(), numero))
        alerte.daemon = True
        alerte.start()
        try:
            self._preparer_etapes(numero, titre, copier, attente, rafraichir)
        except BaseException:  # noqa: BLE001 — imprévu jusque dans la gestion des erreurs : panneau jamais bloqué
            _noter(f"Essai de {nom_essai(numero)} : préparation arrêtée net\n{traceback.format_exc()}")
        finally:
            alerte.cancel()
            with self.verrou:
                if self.etat.get("statut") == "preparation":
                    self.etat = {"statut": "erreur", "numero": numero, "titre": titre, "erreur": (
                        "La préparation de l'essai s'est arrêtée sans message (le détail est dans omnipotent.log, "
                        "à côté du code). Relance l'essai.")}

    def _preparer_etapes(self, numero: int, titre: str, copier, attente: float, rafraichir: bool = False) -> None:
        self.durees, self._etape_en_cours = [], None
        try:
            self._etape("Arrêt d'un essai précédent")
            self.fermer(garder_etat=True)
            if numero == ENVIRONNEMENT_TEST:
                self._preparer_test(copier, attente, rafraichir)
                return
            dossier = self.dossier / f"pr-{numero}"
            self._etape(f"Vérification de la PR #{numero} (qui l'a écrite)")
            attendu = verifier_pr(self.code, numero, self.api)
            # lectures GitHub en même temps que le reste (téléchargement, copie) : chacune attend le réseau
            taches = ThreadPoolExecutor(max_workers=3)
            lecture_infos = taches.submit(infos_pr, self.code, numero, self.api)
            lecture_a_tester = taches.submit(a_tester, self.code, numero, self.api)
            self._etape(f"Téléchargement du code de la PR #{numero}")
            _git(self.code, "fetch", "-q", "origin", f"+refs/pull/{numero}/head:refs/omnipotent-essai/pr-{numero}")
            recu = _git(self.code, "rev-parse", f"refs/omnipotent-essai/pr-{numero}").strip()
            if attendu and recu != attendu:
                raise ErreurEssai("le code téléchargé n'est pas celui que GitHub annonce pour la PR (elle vient "
                                  "peut-être de changer) : réessayer")
            lecture_interface = taches.submit(interface_construite, self.code, recu, self.api, self.telecharger)
            taches.shutdown(wait=False)
            archive = self.dossier / f"pr-{numero}.zip"
            self.dossier.mkdir(parents=True, exist_ok=True)
            _git(self.code, "archive", "--format=zip", "-o", str(archive), f"refs/omnipotent-essai/pr-{numero}")
            with zipfile.ZipFile(archive) as z:
                z.extractall(dossier)
            archive.unlink(missing_ok=True)
            # l'interface construite n'est pas dans les PR (construite après la fusion) : on prend celle que
            # GitHub a construite pendant les vérifications de la PR
            self._etape("Téléchargement de l'interface de la PR (construite par GitHub)")
            zip_interface = lecture_interface.result()
            avertissements = []
            if zip_interface:
                statique = dossier / "omnipotent" / "statique"
                _effacer(statique)
                with zipfile.ZipFile(io.BytesIO(zip_interface)) as z:
                    z.extractall(statique)
            else:
                avertissements.append({"source": "Attention", "texte": (
                    "L'interface de cette PR n'est pas encore construite par GitHub (vérifications en cours, ou "
                    "pas de connexion) : c'est l'interface d'avant qui s'affiche, avec le code de la PR. "
                    "Ferme l'essai et réessaie dans quelques minutes si la PR change l'interface.")})
            python = self.python
            if dependances(dossier / "pyproject.toml") != dependances(self.code / "pyproject.toml"):
                self._etape("Installation des composants demandés par la PR (une à deux minutes)")
                venv = dossier / ".venv"
                lancer([self.python, "-m", "venv", str(venv)], check=True, capture_output=True, timeout=300)
                pip = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
                lancer([str(pip), "-m", "pip", "install", "-q", *dependances(dossier / "pyproject.toml")],
                       check=True, capture_output=True, timeout=600)
                python = str(_python_de(venv))
            donnees_le = self._prendre_base(dossier / "omnipotent.db", copier, rafraichir)
            self._etape("Lecture de ce qui est à tester (GitHub)")
            info = {"numero": numero, "titre": titre, "retour": self.url_principale, "donnees_le": donnees_le,
                    **lecture_infos.result(), "a_tester": avertissements + lecture_a_tester.result()}
            self._demarrer(dossier, dossier, python, info, attente)
        except Exception as e:  # noqa: BLE001 — affiché tel quel dans l'interface
            self._noter_durees(numero, "erreur")
            self.fermer(garder_etat=True)
            self.etat = {"statut": "erreur", "numero": numero, "titre": titre, "erreur": str(e)}

    def _preparer_test(self, copier, attente: float, rafraichir: bool) -> None:
        """L'environnement de test : le code de la version normale (rien à télécharger, son interface), sur une
        copie de la base dans ``essais/test``."""
        dossier = self.dossier / "test"
        dossier.mkdir(parents=True, exist_ok=True)
        donnees_le = self._prendre_base(dossier / "omnipotent.db", copier, rafraichir)
        info = {"numero": ENVIRONNEMENT_TEST, "titre": "", "retour": self.url_principale, "donnees_le": donnees_le,
                "a_tester": []}
        self._demarrer(dossier, self.code, self.python, info, attente)

    def _demarrer(self, dossier: Path, code: Path, python: str, info: dict, attente: float) -> None:
        """Lance la version d'essai (code ``code``, base et journal dans ``dossier``) et attend qu'elle réponde."""
        numero, titre = info["numero"], info.get("titre", "")
        info = {**info, "dossier": str(dossier), "code_normal": str(self.code)}
        self._etape("Lancement de la version d'essai")
        # PYTHONUNBUFFERED : le journal de la version d'essai s'écrit au fil de l'eau (sinon il reste vide
        # tant qu'elle tourne, et on ne voit pas où elle en est)
        env = {**os.environ, VARIABLE: json.dumps(info, ensure_ascii=False), "PYTHONPATH": str(code),
               "PYTHONUNBUFFERED": "1"}
        options = {"creationflags": CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        # messages et erreurs de la version d'essai : dans son omnipotent.log (lu si elle s'arrête)
        journal = open(dossier / "omnipotent.log", "a", encoding="utf-8")  # noqa: SIM115
        self.processus = subprocess.Popen(
            [python, "-m", "omnipotent", "--base", str(dossier / "omnipotent.db"),
             "--donnees", str(dossier / "pas-de-donnees"), "interface", "--port", str(self.port),
             "--sans-navigateur", "--sauvegarde-auto", "0"],
            cwd=dossier, env=env, stdin=subprocess.DEVNULL, stdout=journal, stderr=subprocess.STDOUT,
            **options)
        journal.close()  # la version d'essai garde le sien
        fin = time.monotonic() + attente
        while time.monotonic() < fin:
            if self.processus.poll() is not None:
                raise ErreurEssai("la version d'essai s'est arrêtée au démarrage" + self._fin_journal(dossier))
            if self._repond():
                self._noter_durees(numero, "lancé")
                self.etat = {"statut": "lance", "numero": numero, "titre": titre, "url": self.url}
                return
            time.sleep(0.2)
        raise ErreurEssai("la version d'essai ne répond pas" + self._fin_journal(dossier))

    @staticmethod
    def _fin_journal(dossier: Path) -> str:
        journal = dossier / "omnipotent.log"
        if journal.exists():
            lignes = journal.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-6:]
            if lignes:
                return " :\n" + "\n".join(lignes)
        return ""

    def _port_ouvert(self) -> bool:
        """Quelque chose écoute-t-il sur le port de l'essai ? Réponse en 0,25 s au plus : sous Windows, une
        connexion refusée sur ce PC met sinon 2 s à échouer (chaque essai perdait ainsi 4 s avant de commencer,
        et jusqu'à 2 s de plus pour voir la version d'essai démarrer)."""
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=0.25):
                return True
        except OSError:
            return False

    def _repond(self) -> bool:
        if not self._port_ouvert():
            return False
        try:
            with urllib.request.urlopen(self.url + "api/etat", timeout=2) as r:
                return r.status == 200
        except (OSError, ValueError):
            return False

    def fermer(self, garder_etat: bool = False) -> bool:
        """Arrête la version d'essai et efface sa copie. Renvoie True s'il y avait un essai."""
        debut = time.monotonic()
        en_marche = self._repond()
        y_avait = self.processus is not None or en_marche
        if en_marche:
            try:
                urllib.request.urlopen(urllib.request.Request(self.url + "api/arreter", method="POST"), timeout=5)
            except OSError:
                pass
        if self.processus is not None:
            try:
                self.processus.wait(timeout=30 if en_marche else 0.1)  # pas encore à l'écoute : arrêtée net
            except subprocess.TimeoutExpired:
                self.processus.kill()
                self.processus.wait(timeout=10)
            self.processus = None
        if self.dossier.exists():
            for d in self.dossier.iterdir():
                if d.is_dir():
                    self._garder_base(d)  # copie de la base gardée pour le prochain essai, si inchangée
                    _effacer(d)
                elif d not in (self.gardee, self._infos_gardee) and not d.name.startswith("base-en-copie"):
                    d.unlink(missing_ok=True)  # (une copie en avance en cours n'est pas touchée)
        try:
            for ref in _git(self.code, "for-each-ref", "--format=%(refname)", "refs/omnipotent-essai/").split():
                _git(self.code, "update-ref", "-d", ref)
        except (ErreurEssai, OSError):
            pass
        if y_avait:
            _noter(f"Essai fermé et sa copie effacée en {time.monotonic() - debut:.1f} s")
        if not garder_etat:
            self.etat = {"statut": "aucun"}
        return y_avait
