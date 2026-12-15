"""Copies de sauvegarde datées des données (étape 12 du plan).

Une copie est un fichier zip daté, rangé hors de git dans le dossier ``omnipotent-copies``, à côté de
``omnipotent`` et ``omnipotent-donnees`` : ``copie-2026-12-13_175502.zip``. Elle contient toutes les fiches,
les catalogues, l'historique et les fichiers joints (images), tels qu'enregistrés dans les données, plus
``copie.json`` (date, raison, nombre de fiches, version des données). Les marques de présence n'y sont pas.

- **Quand** : une fois par jour, au premier lancement de l'interface (après la récupération) ; à la demande
  (bouton « Faire une copie maintenant », commande ``copie``) ; et toujours juste avant une restauration.
- **Combien** (choix de Kothor, limites écrites en dur) : les 6 plus récentes quotidiennes plus une par semaine
  sur les 4 semaines d'avant, les 5 plus récentes à la demande, les 5 plus récentes avant une restauration :
  20 au plus ; dès qu'une copie est faite, la plus ancienne de la même sorte est effacée. On compte les copies, pas le calendrier : après deux mois sans lancer omnipotent, les
  anciennes copies restent.
- **Nom** (Kothor, 15/12) : une copie peut recevoir un nom, à part de sa date (fichier ``<copie>.nom`` à côté
  du zip). Une copie nommée est **gardée** : le ménage ne l'efface jamais et elle ne compte pas dans les plafonds
  ci-dessus ; mais on n'en garde que ``NOMMEES`` à la fois (en dur, pour ne jamais remplir le disque). Retirer
  le nom la rend au ménage. Une copie peut aussi être supprimée à la main (``supprimer``).
- **Restaurer** : remet les données dans l'état de la copie, en ne
  réécrivant que ce qui diffère, met la base à jour et enregistre le tout comme un changement (commit), que la
  synchronisation suivante envoie. Une copie de l'état d'avant est faite
  d'abord : une restauration s'annule en restaurant cette copie-là.

Dans une **version d'essai** (« Essayer une PR »), pas de dossier de données : la page des copies travaille
sur des **copies témoins** (``preparer_temoins``) rangées dans le dossier de l'essai, avec la date, la raison,
le nombre de fiches et le nom des vraies copies mais sans les fiches. On peut y essayer nommer, supprimer et
« Faire une copie maintenant » sans jamais toucher les vraies copies ; restaurer y est refusé.

Les changements de la base pas encore envoyés sont enregistrés (commit local) avant la copie, pour qu'elle
les contienne. Le zip est produit par ``git archive`` à partir de cet enregistrement : la copie est cohérente
même si une modification arrive pendant qu'elle s'écrit.
"""

import json
import re
import sqlite3
import struct
import zipfile
import zlib
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from omnipotent import fichiers, presence
from omnipotent.base import ouvrir
from omnipotent.donnees import CATALOGUES, Progres, _rien, lire, mettre_a_jour
from omnipotent.synchro import (
    MAXIMUM_PARTIEL,
    _changements_hors_fichiers_neufs,
    _ecrire_repere,
    _git,
    _ok,
    _version,
    enregistrer_localement,
)

DOSSIER = "omnipotent-copies"
# limites écrites en dur (choix de Kothor : un défaut ne doit jamais pouvoir remplir le disque de copies)
PAR_SORTE = {"quotidienne": 6, "à la demande": 5, "avant une restauration": 5}  # les plus récentes de chaque sorte
SEMAINES = 4  # en plus, des quotidiennes plus anciennes : la plus récente de chacune des 4 semaines d'avant
NOMMEES = 10  # copies nommées (gardées hors ménage) en même temps, au plus
LONGUEUR_NOM = 80
MANIFESTE = "copie.json"
TEMOINS = "copies-temoins"  # dossier des copies témoins d'une version d'essai
NOM = re.compile(r"^copie-(\d{4}-\d{2}-\d{2})_(\d{6})\.zip$")
# ce qu'une restauration remet d'accord avec la copie (les fichiers joints, jamais modifiés une fois écrits,
# sont seulement complétés ; les marques de présence ne bougent pas)
REMPLACES = ("objets", "catalogues", "historique", "propositions")


class ErreurCopie(RuntimeError):
    pass


def dossier_par_defaut(donnees: str | Path) -> Path:
    """``omnipotent-copies``, à côté du dossier des données (dans le dossier dédié, hors git)."""
    return Path(donnees).resolve().parent / DOSSIER


def _maintenant() -> datetime:
    return datetime.now().astimezone()


def _date_du_nom(nom: str) -> datetime | None:
    m = NOM.match(nom)
    # heure locale, telle qu'écrite dans le nom
    return datetime.fromisoformat(f"{m[1]}T{m[2][:2]}:{m[2][2:4]}:{m[2][4:]}") if m else None


def faire_copie(donnees: str | Path, base: str | Path, dossier: str | Path, raison: str = "à la demande",
                auteur: str = "Kothor", maintenant: datetime | None = None, progres: Progres = _rien,
                verrou=None, titre: str = "") -> dict:
    """Fait une copie datée des données (avec les changements de la base pas encore envoyés). Renvoie sa
    description (comme ``lister``). ``titre`` : nom donné à la copie (voir ``nommer``). ``verrou`` : tenu seulement le temps d'enregistrer les changements (dans
    l'interface, pour ne pas croiser une synchronisation) ; l'écriture du zip, plus longue, se fait sans."""
    donnees, dossier = Path(donnees), Path(dossier)
    if not (donnees / ".git").exists():
        raise ErreurCopie(f"{donnees} n'est pas un dossier de données synchronisé (git) : copie impossible")
    with verrou if verrou is not None else nullcontext():
        enregistrer_localement(donnees, base, auteur, progres=progres)
        version = _version(donnees)
    titre = verifier_titre(dossier, titre) if titre else ""
    if not version:
        raise ErreurCopie("les données sont vides : rien à copier")
    progres("Copie de sauvegarde", 0, 0)
    quand = (maintenant or _maintenant()).replace(microsecond=0)
    dossier.mkdir(parents=True, exist_ok=True)
    while (dossier / f"copie-{quand:%Y-%m-%d_%H%M%S}.zip").exists():
        quand += timedelta(seconds=1)  # deux copies dans la même seconde : jamais l'une sur l'autre
    nom = f"copie-{quand:%Y-%m-%d_%H%M%S}.zip"
    cible = dossier / nom
    partielle = dossier / (nom + ".partielle")
    try:
        _git(donnees, "archive", "--format=zip", "-o", str(partielle.resolve()), version,
             "--", ".", f":(exclude){presence.DOSSIER}")
        with zipfile.ZipFile(partielle) as z:
            fiches = sum(1 for n in z.namelist() if n.startswith("objets/") and n.endswith(".json"))
        manifeste = {"le": quand.isoformat(), "raison": raison, "fiches": fiches, "version": version}
        with zipfile.ZipFile(partielle, "a", zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFESTE, json.dumps(manifeste, ensure_ascii=False, indent=1))
        partielle.replace(cible)
    finally:
        partielle.unlink(missing_ok=True)
    if titre:
        _fichier_titre(cible).write_text(titre, encoding="utf-8")
    return _decrire(cible)


def _ecrire_temoin(cible: Path, manifeste: dict) -> None:
    with zipfile.ZipFile(cible, "w") as z:
        z.writestr(MANIFESTE, json.dumps({**manifeste, "temoin": True}, ensure_ascii=False, indent=1))


def preparer_temoins(temoins: str | Path, vraies: str | Path) -> Path:
    """Pour une version d'essai : le dossier ``temoins`` reçoit une copie témoin (sans les fiches) de chaque
    vraie copie de ``vraies``, avec son nom. Les vraies copies ne sont que lues. Déjà préparé : laissé tel quel
    (ce qu'on a essayé dans la version d'essai reste jusqu'à sa fermeture)."""
    temoins = Path(temoins)
    if temoins.is_dir():
        return temoins
    partiel = temoins.with_name(temoins.name + ".partiel")
    partiel.mkdir(parents=True, exist_ok=True)
    for c in lister(vraies):
        _ecrire_temoin(partiel / c["nom"], {"le": c["le"], "raison": c["raison"], "fiches": c["fiches"],
                                            "taille": c["taille"]})
        if c["titre"]:
            _fichier_titre(partiel / c["nom"]).write_text(c["titre"], encoding="utf-8")
    partiel.replace(temoins)
    return temoins


def faire_temoin(dossier: str | Path, raison: str = "à la demande", titre: str = "",
                 fiches: int | None = None, maintenant: datetime | None = None) -> dict:
    """Comme ``faire_copie``, dans une version d'essai : une copie témoin (sans les fiches), puis ménage."""
    dossier = Path(dossier)
    titre = verifier_titre(dossier, titre) if titre else ""
    quand = (maintenant or _maintenant()).replace(microsecond=0)
    dossier.mkdir(parents=True, exist_ok=True)
    while (dossier / f"copie-{quand:%Y-%m-%d_%H%M%S}.zip").exists():
        quand += timedelta(seconds=1)
    cible = dossier / f"copie-{quand:%Y-%m-%d_%H%M%S}.zip"
    _ecrire_temoin(cible, {"le": quand.isoformat(), "raison": raison, "fiches": fiches})
    if titre:
        _fichier_titre(cible).write_text(titre, encoding="utf-8")
    nettoyer(dossier)
    return _decrire(cible)


def _fichier_titre(copie: Path) -> Path:
    return copie.with_name(copie.name + ".nom")


def _lire_titre(copie: Path) -> str:
    try:
        return _fichier_titre(copie).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def verifier_titre(dossier: Path, titre: str, sauf: str = "") -> str:
    """Le nom nettoyé (espaces, longueur) ; refus si ``NOMMEES`` copies ont déjà un nom (sauf ``sauf``)."""
    titre = " ".join(titre.split())
    if len(titre) > LONGUEUR_NOM:
        raise ErreurCopie(f"nom trop long ({len(titre)} caractères, {LONGUEUR_NOM} au plus)")
    nommees = [c for c in lister(dossier) if c["titre"] and c["nom"] != sauf]
    if titre and len(nommees) >= NOMMEES:
        raise ErreurCopie(f"déjà {NOMMEES} copies nommées (le maximum) : retirer le nom d'une autre, ou la "
                          "supprimer, avant d'en nommer une nouvelle")
    return titre


def nommer(dossier: str | Path, nom: str, titre: str) -> dict:
    """Donne le nom ``titre`` à la copie ``nom`` (fichier zip) : elle est alors gardée, hors ménage. Un nom vide
    retire le nom : la copie redevient soumise au ménage (effacée tout de suite si elle est en trop)."""
    dossier = Path(dossier)
    chemin = _chemin_copie(dossier, nom)
    titre = verifier_titre(dossier, titre, sauf=nom)
    if titre:
        _fichier_titre(chemin).write_text(titre, encoding="utf-8")
    else:
        _fichier_titre(chemin).unlink(missing_ok=True)
        nettoyer(dossier)
    return _decrire(chemin) if chemin.exists() else {"nom": nom, "efface": True}


def supprimer(dossier: str | Path, nom: str) -> None:
    """Efface la copie ``nom`` (et son nom). Définitif : la copie n'est pas mise à la corbeille."""
    chemin = _chemin_copie(Path(dossier), nom)
    chemin.unlink()
    _fichier_titre(chemin).unlink(missing_ok=True)


def _manifeste_rapide(chemin: Path) -> dict | None:
    """Le manifeste lu sans ouvrir toute la table des matières du zip (76 000 fichiers, plusieurs Mo pour une
    vraie copie) : il est écrit en dernier, donc sa fiche est tout à la fin du fichier. None si ce n'est pas le
    cas (copie ancienne ou inattendue) : ``lire_manifeste`` lit alors le zip normalement."""
    nom = MANIFESTE.encode()
    with open(chemin, "rb") as f:
        f.seek(0, 2)
        taille = f.tell()
        f.seek(max(0, taille - 65536))
        fin = f.read()
        i = fin.rfind(b"PK\x01\x02")  # dernière fiche de la table des matières
        if i < 0 or fin[i + 46:i + 46 + len(nom)] != nom or len(fin) < i + 46:
            return None
        methode, comprime, longueur_nom = (struct.unpack_from("<H", fin, i + 10)[0],
                                           struct.unpack_from("<I", fin, i + 20)[0],
                                           struct.unpack_from("<H", fin, i + 28)[0])
        position = struct.unpack_from("<I", fin, i + 42)[0]
        if longueur_nom != len(nom) or 0xFFFFFFFF in (comprime, position) or methode not in (0, 8):
            return None
        f.seek(position)
        entete = f.read(30)
        if entete[:4] != b"PK\x03\x04":
            return None
        f.seek(position + 30 + struct.unpack_from("<H", entete, 26)[0] + struct.unpack_from("<H", entete, 28)[0])
        donnees = f.read(comprime)
    return json.loads(zlib.decompress(donnees, -15) if methode == 8 else donnees)


def lire_manifeste(chemin: Path) -> dict:
    """Le manifeste (copie.json) d'une copie : date, raison, nombre de fiches…"""
    try:
        m = _manifeste_rapide(chemin)
    except (OSError, ValueError, struct.error, zlib.error):
        m = None
    if m is None:
        with zipfile.ZipFile(chemin) as z:
            m = json.loads(z.read(MANIFESTE))
    return m


def _decrire(chemin: Path) -> dict:
    d = {"nom": chemin.name, "taille": chemin.stat().st_size, "le": None, "raison": "", "fiches": None,
         "titre": _lire_titre(chemin)}
    quand = _date_du_nom(chemin.name)
    if quand is not None:
        d["le"] = quand.isoformat()
    try:
        manifeste = lire_manifeste(chemin)
        d.update({k: v for k, v in manifeste.items() if k in ("le", "raison", "fiches")})
        if manifeste.get("temoin"):  # copie témoin d'une version d'essai : la taille de la vraie copie
            d.update(temoin=True, taille=manifeste.get("taille", d["taille"]))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        d["raison"] = d["raison"] or "illisible"
    return d


def lister(dossier: str | Path) -> list[dict]:
    """Les copies du dossier, la plus récente d'abord : nom, le (date ISO), raison, fiches, taille (octets)."""
    dossier = Path(dossier)
    if not dossier.is_dir():
        return []
    noms = sorted((f for f in dossier.iterdir() if f.is_file() and NOM.match(f.name)), key=lambda f: f.name,
                  reverse=True)
    return [_decrire(f) for f in noms]


def faite_aujourdhui(dossier: str | Path, maintenant: datetime | None = None) -> bool:
    jour = f"copie-{(maintenant or _maintenant()):%Y-%m-%d}_"
    dossier = Path(dossier)
    return dossier.is_dir() and any(f.name.startswith(jour) and NOM.match(f.name) for f in dossier.iterdir())


def sorte(raison: str) -> str:
    """La sorte d'une copie, d'après sa raison : « quotidienne », « avant une restauration » ou « à la demande »
    (toute autre raison, y compris une copie illisible)."""
    if raison == "quotidienne":
        return "quotidienne"
    if raison.startswith("avant la restauration"):
        return "avant une restauration"
    return "à la demande"


def a_garder(liste: list[dict], par_sorte: dict[str, int] | None = None, semaines: int = SEMAINES) -> set[str]:
    """Parmi des copies (comme ``lister`` les donne) : les copies nommées (toujours, hors compte) ; les plus récentes de chaque sorte (``par_sorte``) ; puis,
    parmi les quotidiennes plus anciennes, la plus récente de chacune des ``semaines`` semaines d'avant qui en
    ont une (une semaine déjà représentée par une quotidienne gardée ne compte pas)."""
    par_sorte = PAR_SORTE if par_sorte is None else par_sorte
    par = {}
    for c in sorted((c for c in liste if _date_du_nom(c["nom"]) and not c.get("titre")), key=lambda c: c["nom"],
                    reverse=True):
        par.setdefault(sorte(c["raison"]), []).append(c["nom"])
    garder = {c["nom"] for c in liste if c.get("titre")}
    for nom_sorte, noms in par.items():
        garder.update(noms[:par_sorte[nom_sorte]])
    n_quotidiennes = par_sorte["quotidienne"]
    vues = {_date_du_nom(n).isocalendar()[:2] for n in par.get("quotidienne", [])[:n_quotidiennes]}
    hebdomadaires = 0
    for nom in par.get("quotidienne", [])[n_quotidiennes:]:
        if hebdomadaires >= semaines:
            break
        semaine = _date_du_nom(nom).isocalendar()[:2]
        if semaine not in vues:  # la plus récente de cette semaine (déjà représentée : on passe)
            vues.add(semaine)
            garder.add(nom)
            hebdomadaires += 1
    return garder


def nettoyer(dossier: str | Path, par_sorte: dict[str, int] | None = None, semaines: int = SEMAINES) -> list[str]:
    """Efface les copies qui ne sont plus à garder (et les copies interrompues). Renvoie les noms effacés.
    Appelé juste après chaque copie : la plus ancienne de la même sorte part aussitôt."""
    dossier = Path(dossier)
    if not dossier.is_dir():
        return []
    for f in dossier.glob("copie-*.zip.partielle"):
        f.unlink(missing_ok=True)
    for f in dossier.glob("copie-*.zip.nom"):  # nom resté seul (copie effacée à la main)
        if not f.with_name(f.name[:-4]).exists():
            f.unlink(missing_ok=True)
    liste = lister(dossier)
    garder = a_garder(liste, par_sorte, semaines)
    effaces = sorted(c["nom"] for c in liste if c["nom"] not in garder)
    for n in effaces:
        (dossier / n).unlink(missing_ok=True)
        _fichier_titre(dossier / n).unlink(missing_ok=True)
    return effaces


def copie_du_jour(donnees: str | Path, base: str | Path, dossier: str | Path, auteur: str = "Kothor",
                  maintenant: datetime | None = None, progres: Progres = _rien, verrou=None) -> dict | None:
    """La copie quotidienne : faite s'il n'y en a pas encore aujourd'hui, puis ménage. None si déjà faite."""
    if faite_aujourdhui(dossier, maintenant):
        return None
    copie = faire_copie(donnees, base, dossier, "quotidienne", auteur, maintenant, progres, verrou)
    nettoyer(dossier)
    return copie


def _membres_surs(z: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Les entrées à restaurer, en refusant tout chemin qui sortirait du dossier des données."""
    membres = []
    for info in z.infolist():
        chemin = PurePosixPath(info.filename)
        if info.filename == MANIFESTE or info.is_dir():
            continue
        if chemin.is_absolute() or ".." in chemin.parts or "\\" in info.filename or ":" in info.filename:
            raise ErreurCopie(f"copie suspecte (chemin « {info.filename} ») : restauration refusée")
        if chemin.parts[0] in (presence.DOSSIER, ".git"):
            continue
        membres.append(info)
    return membres


def _comparer_par_git(donnees: Path, z: zipfile.ZipFile) -> dict | None:
    """Comme ``_comparer``, en quelques millisecondes : la copie est la version ``version`` des données
    (``git archive``), git sait donc ce qui a changé depuis. None si cette version n'est pas connue ici."""
    try:
        version = json.loads(z.read(MANIFESTE)).get("version") or ""
    except (KeyError, ValueError):
        return None
    if not re.fullmatch(r"[0-9a-f]{40,64}", version) or not _ok(donnees, "cat-file", "-e", f"{version}^{{commit}}"):
        return None
    if any(not ligne[3:].startswith(presence.DOSSIER + "/") for ligne in _changements_hors_fichiers_neufs(donnees)):
        return None  # fichiers changés à la main, hors git : comparaison fichier par fichier
    sortie = _git(donnees, "diff", "--name-status", "--no-renames", "-z", version, "HEAD", "--", ".",
                  f":(exclude){presence.DOSSIER}")
    morceaux = [m for m in sortie.split("\0") if m]
    fiches, autres, joints = {}, [], []
    for statut, chemin in zip(morceaux[::2], morceaux[1::2], strict=True):
        if chemin.startswith(fichiers.DOSSIER + "/"):
            if statut == "D":
                joints.append(chemin)
        elif chemin.startswith("objets/"):
            fiches[chemin] = {"A": "créée depuis", "D": "supprimée depuis"}.get(statut, "modifiée")
        else:
            autres.append(chemin)
    return {"fiches": fiches, "autres": sorted(autres), "joints": joints}


def _comparer(donnees: Path, z: zipfile.ZipFile) -> dict:
    """Ce qui diffère entre la copie et les fichiers actuels des données : fiches (chemin → « modifiée »,
    « supprimée depuis » si elle n'existe plus, « créée depuis » si elle n'existait pas dans la copie),
    autres fichiers différents (catalogues, historique…) et fichiers joints absents."""
    membres = {i.filename: i for i in _membres_surs(z)}
    fiches, autres, joints = {}, [], []
    for chemin, info in membres.items():
        actuel = donnees / chemin
        if chemin.startswith(fichiers.DOSSIER + "/"):
            if not actuel.exists():
                joints.append(chemin)
            continue
        if actuel.is_file() and actuel.stat().st_size == info.file_size and actuel.read_bytes() == z.read(info):
            continue
        if chemin.startswith("objets/"):
            fiches[chemin] = "modifiée" if actuel.is_file() else "supprimée depuis"
        else:
            autres.append(chemin)
    for f in (donnees / "objets").rglob("*.json") if (donnees / "objets").is_dir() else ():
        chemin = f.relative_to(donnees).as_posix()
        if chemin not in membres:
            fiches[chemin] = "créée depuis"
    for sous in REMPLACES[1:]:
        for f in (donnees / sous).rglob("*") if (donnees / sous).is_dir() else ():
            chemin = f.relative_to(donnees).as_posix()
            if f.is_file() and chemin not in membres:
                autres.append(chemin)
    return {"fiches": fiches, "autres": sorted(autres), "joints": joints}


def _chemin_copie(dossier: Path, nom: str) -> Path:
    if not NOM.match(nom) or not (dossier / nom).is_file():
        raise ErreurCopie(f"copie introuvable : {nom}")
    return dossier / nom


def restaurer(donnees: str | Path, base: str | Path, dossier: str | Path, nom: str, auteur: str = "Kothor",
              maintenant: datetime | None = None, progres: Progres = _rien) -> dict:
    """Remet les données dans l'état de la copie ``nom`` et enregistre le changement (commit, sans envoi : la
    synchronisation suivante l'envoie). Une copie de l'état d'avant est faite d'abord.

    Seuls les fichiers qui diffèrent sont réécrits, et la base n'est mise à jour que pour eux : quelques
    secondes quand peu de fiches ont changé. Renvoie {"copie", "avant", "fiches" : nombre de fiches remises}."""
    donnees, base, dossier = Path(donnees), Path(base), Path(dossier)
    chemin = _chemin_copie(dossier, nom)
    copie = _decrire(chemin)
    with zipfile.ZipFile(chemin) as z:
        if MANIFESTE not in z.namelist() or not any(n.startswith("objets/") for n in z.namelist()):
            raise ErreurCopie(f"{nom} n'est pas une copie complète : restauration refusée")
        _membres_surs(z)
        avant = faire_copie(donnees, base, dossier, f"avant la restauration de la copie {_jour(copie)}",
                            auteur, maintenant, progres)
        progres("Comparaison avec la copie", 0, 0)
        c = _comparer_par_git(donnees, z) or _comparer(donnees, z)
        fiches, autres = c["fiches"], c["autres"]
        a_ecrire = [k for k, v in fiches.items() if v != "créée depuis"] + autres + c["joints"]
        progres("Restauration des fichiers", 0, len(a_ecrire))
        for i, membre in enumerate(a_ecrire, 1):
            cible = donnees / membre
            if membre in z.NameToInfo:
                cible.parent.mkdir(parents=True, exist_ok=True)
                cible.write_bytes(z.read(membre))
            else:
                cible.unlink(missing_ok=True)  # historique ou propositions absents de la copie
            if i % 2000 == 0:
                progres("Restauration des fichiers", i, len(a_ecrire))
        effacees = [k for k, v in fiches.items() if v == "créée depuis"]
        for k in effacees:
            (donnees / k).unlink(missing_ok=True)
    modifiees = [k for k in fiches if k not in effacees]
    catalogues = [a[11:-6] for a in autres if a.startswith("catalogues/") and a.endswith(".jsonl")
                  and a[11:-6] in CATALOGUES]
    tout_relire = len(fiches) > MAXIMUM_PARTIEL or len(catalogues) < len(autres) or not base.exists()
    if not tout_relire:
        cx = ouvrir(base)
        try:
            mettre_a_jour(cx, donnees, modifiees, effacees, progres=progres, catalogues=catalogues)
        except sqlite3.Error:
            tout_relire = True  # incohérence (lien vers une fiche disparue…) : on relit tout
        finally:
            cx.close()
    if tout_relire:
        progres("Reconstruction de la base", 0, 0)
        lire(donnees, base, progres).close()
    _git(donnees, "add", "-A", "--", ".", f":(exclude){presence.DOSSIER}")
    if not _ok(donnees, "diff", "--cached", "--quiet"):
        _git(donnees, "-c", f"user.name={auteur}", "-c", "user.email=omnipotent@localhost",
             "commit", "-q", "-m", f"Restauration de la copie de sauvegarde {_jour(copie)}")
    _ecrire_repere(donnees, base)
    nettoyer(dossier)
    return {"copie": copie, "avant": avant, "fiches": len(fiches)}


def _jour(copie: dict) -> str:
    """« du 13/12/2026 à 17 h 55 » (« « Avant l'import » du … » si elle a un nom), pour les messages."""
    try:
        q = datetime.fromisoformat(copie["le"])
    except (TypeError, ValueError):
        return copie["nom"]
    nom = f"« {copie['titre']} » " if copie.get("titre") else ""
    return f"{nom}du {q:%d/%m/%Y} à {q.hour} h {q:%M}"
