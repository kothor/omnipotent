"""Présence : qui travaille en ce moment sur les données, et où (PC ou cloud).

Chaque poste pose une marque ``presence/<poste>.json`` dans le dépôt de données quand il commence
(ouverture d'omnipotent sur le PC, ``presence poser`` pour Claude dans le cloud) et la retire quand
il a fini (bouton « Quitter », ``presence retirer``) : deux petits envois par session. L'heure
``vu_le`` est remise à jour au passage, dans les synchronisations qui envoient de toute façon des
changements. Une marque dont ``vu_le`` date de plus de ``PEREMPTION`` est périmée : le poste a sans
doute planté sans passer par « Quitter ».

Ces fichiers ne font pas partie de la base : la récupération les ignore.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

DOSSIER = "presence"
PEREMPTION = timedelta(hours=6)
LIEUX = {"pc": "sur le PC", "cloud": "dans le cloud"}


def _maintenant() -> datetime:
    return datetime.now().astimezone()


def _iso(d: datetime) -> str:
    return d.isoformat(timespec="seconds")


def chemin(donnees: Path, poste: str) -> Path:
    return Path(donnees) / DOSSIER / f"{poste}.json"


def marque(poste: str, qui: str, maintenant: datetime | None = None) -> dict:
    m = _iso(maintenant or _maintenant())
    return {"poste": poste, "qui": qui, "depuis": m, "vu_le": m}


def libelle(m: dict) -> str:
    """« Kothor travaille sur le PC »."""
    return f"{m.get('qui') or '?'} travaille {LIEUX.get(m.get('poste'), 'sur « ' + str(m.get('poste')) + ' »')}"


def ecrire(donnees: Path, m: dict) -> Path:
    f = chemin(donnees, m["poste"])
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return f


def rafraichir(donnees: Path, poste: str, maintenant: datetime | None = None) -> bool:
    """Remet ``vu_le`` à l'heure dans le fichier, s'il existe (sans rien enregistrer ni envoyer)."""
    f = chemin(donnees, poste)
    if not poste or not f.exists():
        return False
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return False
    m["vu_le"] = _iso(maintenant or _maintenant())
    ecrire(donnees, m)
    return True


def completer(m: dict, maintenant: datetime | None = None) -> dict:
    """Ajoute ``active`` (pas périmée) et ``libelle``."""
    maintenant = maintenant or _maintenant()
    try:
        vu = datetime.fromisoformat(m.get("vu_le") or m.get("depuis") or "")
        if vu.tzinfo is None:
            vu = vu.astimezone()
        active = maintenant - vu < PEREMPTION
    except (TypeError, ValueError):
        active = False
    return {**m, "active": active, "libelle": libelle(m)}


def lire_textes(textes: dict[str, str], maintenant: datetime | None = None) -> list[dict]:
    """Marques lues à partir du contenu des fichiers (nom du poste → texte JSON)."""
    res = []
    for poste, texte in sorted(textes.items()):
        try:
            m = json.loads(texte)
        except ValueError:
            continue
        if isinstance(m, dict):
            m.setdefault("poste", poste)
            res.append(completer(m, maintenant))
    return res


def avertissement(presences: list[dict], poste: str) -> str | None:
    """Texte à afficher avant de modifier si un autre poste travaille en ce moment, sinon None."""
    autres = [m for m in presences if m["active"] and m.get("poste") != poste]
    if not autres:
        return None
    lignes = []
    for m in autres:
        depuis = datetime.fromisoformat(m["depuis"])
        lignes.append(f"Attention : {m['libelle']} depuis le {depuis:%d/%m à %H:%M} (heure de ce poste : "
                      f"{m['depuis']} ; dernier signe de vie : {m.get('vu_le')}). "
                      "Éviter de modifier les mêmes fiches en même temps.")
    return "\n".join(lignes)
