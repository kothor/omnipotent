"""Copies de sauvegarde datées des données (étape 12 du plan).

Une copie est un fichier zip daté, rangé hors de git dans le dossier ``omnipotent-copies``, à côté de
``omnipotent`` et ``omnipotent-donnees`` : ``copie-2026-12-13_175502.zip``. Elle contient toutes les fiches,
les catalogues, l'historique et les fichiers joints (images), tels qu'enregistrés dans les données, plus
``copie.json`` (date, raison, nombre de fiches, version des données). Les marques de présence n'y sont pas.

- **Quand** : une fois par jour, au premier lancement de l'interface (après la récupération) ; à la demande
  (bouton « Faire une copie maintenant », commande ``copie``) ; et toujours juste avant une restauration.
- **Combien** : toutes celles du jour, la plus récente de chacun des 6 jours d'avant qui ont une copie, puis la plus récente de
  chacune des 4 semaines d'avant qui en ont une ; les autres sont effacées. On compte les jours *qui ont une
  copie* (pas le calendrier) : après deux mois sans lancer omnipotent, les anciennes copies restent.
- **Restaurer** : remet les données dans l'état de la copie, reconstruit la base et enregistre le tout
  comme un changement (commit), que la synchronisation suivante envoie. Une copie de l'état d'avant est faite
  d'abord : une restauration s'annule en restaurant cette copie-là.

Les changements de la base pas encore envoyés sont enregistrés (commit local) avant la copie, pour qu'elle
les contienne. Le zip est produit par ``git archive`` à partir de cet enregistrement : la copie est cohérente
même si une modification arrive pendant qu'elle s'écrit.
"""

import json
import re
import shutil
import zipfile
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path, PurePosixPath

from omnipotent import presence
from omnipotent.donnees import Progres, _rien, lire
from omnipotent.synchro import _ecrire_repere, _git, _ok, _version, enregistrer_localement

DOSSIER = "omnipotent-copies"
JOURS = 7
SEMAINES = 4
MANIFESTE = "copie.json"
NOM = re.compile(r"^copie-(\d{4}-\d{2}-\d{2})_(\d{6})\.zip$")
# ce qu'une restauration remplace dans le dossier des données (les fichiers joints, jamais modifiés une fois
# écrits, sont seulement complétés ; les marques de présence ne bougent pas)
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
                verrou=None) -> dict:
    """Fait une copie datée des données (avec les changements de la base pas encore envoyés). Renvoie sa
    description (comme ``lister``). ``verrou`` : tenu seulement le temps d'enregistrer les changements (dans
    l'interface, pour ne pas croiser une synchronisation) ; l'écriture du zip, plus longue, se fait sans."""
    donnees, dossier = Path(donnees), Path(dossier)
    if not (donnees / ".git").exists():
        raise ErreurCopie(f"{donnees} n'est pas un dossier de données synchronisé (git) : copie impossible")
    with verrou if verrou is not None else nullcontext():
        enregistrer_localement(donnees, base, auteur, progres=progres)
        version = _version(donnees)
    if not version:
        raise ErreurCopie("les données sont vides : rien à copier")
    progres("Copie de sauvegarde", 0, 0)
    quand = (maintenant or _maintenant()).replace(microsecond=0)
    dossier.mkdir(parents=True, exist_ok=True)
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
    return _decrire(cible)


def _decrire(chemin: Path) -> dict:
    d = {"nom": chemin.name, "taille": chemin.stat().st_size, "le": None, "raison": "", "fiches": None}
    quand = _date_du_nom(chemin.name)
    if quand is not None:
        d["le"] = quand.isoformat()
    try:
        with zipfile.ZipFile(chemin) as z:
            d.update({k: v for k, v in json.loads(z.read(MANIFESTE)).items() if k in ("le", "raison", "fiches")})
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


def a_garder(noms: list[str], jours: int = JOURS, semaines: int = SEMAINES) -> set[str]:
    """Parmi des noms de copies : toutes celles du dernier jour, la plus récente de chacun des ``jours - 1``
    jours d'avant qui en ont une, puis la plus récente de chacune des ``semaines`` semaines d'avant qui en ont une."""
    dates = sorted(((_date_du_nom(n), n) for n in noms if _date_du_nom(n)), reverse=True)
    garder, vus_jours, vues_semaines = set(), [], []
    for quand, nom in dates:
        jour = quand.date()
        if jour == dates[0][0].date():
            # toutes celles du dernier jour : celle d'où l'on vient de restaurer reste après la copie « avant »
            vus_jours[:1] = [jour]
            garder.add(nom)
            continue
        if jour in vus_jours:
            continue
        if len(vus_jours) < jours:
            vus_jours.append(jour)
            garder.add(nom)
            continue
        semaine = jour.isocalendar()[:2]
        if semaine in vues_semaines or any(j.isocalendar()[:2] == semaine for j in vus_jours):
            continue  # semaine déjà représentée (par une copie plus récente)
        if len(vues_semaines) < semaines:
            vues_semaines.append(semaine)
            garder.add(nom)
    return garder


def nettoyer(dossier: str | Path, jours: int = JOURS, semaines: int = SEMAINES) -> list[str]:
    """Efface les copies qui ne sont plus à garder (et les copies interrompues). Renvoie les noms effacés."""
    dossier = Path(dossier)
    if not dossier.is_dir():
        return []
    for f in dossier.glob("copie-*.zip.partielle"):
        f.unlink(missing_ok=True)
    noms = [f.name for f in dossier.iterdir() if f.is_file() and NOM.match(f.name)]
    garder = a_garder(noms, jours, semaines)
    effaces = sorted(n for n in noms if n not in garder)
    for n in effaces:
        (dossier / n).unlink(missing_ok=True)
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


def restaurer(donnees: str | Path, base: str | Path, dossier: str | Path, nom: str, auteur: str = "Kothor",
              maintenant: datetime | None = None, progres: Progres = _rien) -> dict:
    """Remet les données dans l'état de la copie ``nom``, reconstruit la base et enregistre le changement
    (commit, sans envoi : la synchronisation suivante l'envoie). Une copie de l'état d'avant est faite
    d'abord. Renvoie {"copie": …, "avant": copie de l'état d'avant}."""
    donnees, base, dossier = Path(donnees), Path(base), Path(dossier)
    if not NOM.match(nom) or not (dossier / nom).is_file():
        raise ErreurCopie(f"copie introuvable : {nom}")
    copie = _decrire(dossier / nom)
    with zipfile.ZipFile(dossier / nom) as z:
        if MANIFESTE not in z.namelist() or not any(n.startswith("objets/") for n in z.namelist()):
            raise ErreurCopie(f"{nom} n'est pas une copie complète : restauration refusée")
        membres = _membres_surs(z)
        avant = faire_copie(donnees, base, dossier, f"avant la restauration de la copie du {_jour(copie)}",
                            auteur, maintenant, progres)
        progres("Restauration des fichiers", 0, len(membres))
        for sous in REMPLACES:
            shutil.rmtree(donnees / sous, ignore_errors=True)
        for i, info in enumerate(membres, 1):
            z.extract(info, donnees)
            if i % 2000 == 0:
                progres("Restauration des fichiers", i, len(membres))
    progres("Reconstruction de la base", 0, 0)
    lire(donnees, base, progres).close()
    _git(donnees, "add", "-A", "--", ".", f":(exclude){presence.DOSSIER}")
    if not _ok(donnees, "diff", "--cached", "--quiet"):
        _git(donnees, "-c", f"user.name={auteur}", "-c", "user.email=omnipotent@localhost",
             "commit", "-q", "-m", f"Restauration de la copie de sauvegarde du {_jour(copie)}")
    _ecrire_repere(donnees, base)
    nettoyer(dossier)
    return {"copie": copie, "avant": avant}


def _jour(copie: dict) -> str:
    """« 13/12/2026 à 17 h 55 », pour les messages."""
    try:
        q = datetime.fromisoformat(copie["le"])
    except (TypeError, ValueError):
        return copie["nom"]
    return f"{q:%d/%m/%Y} à {q.hour} h {q:%M}"
