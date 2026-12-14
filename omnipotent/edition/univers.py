"""Univers : condition de filtre, univers précis des fiches, pastilles."""

import json
import re
import sqlite3

from omnipotent.edition.commun import (
    SANS_UNIVERS,
    ErreurEdition,
)
from omnipotent.organisation import AXE_UNIVERS, descendants


def _terme_univers(cx: sqlite3.Connection, univers: str) -> str:
    terme = cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? AND t.libelle = ?",
                       (AXE_UNIVERS, univers)).fetchone()
    if not terme:
        raise ErreurEdition(f"univers inconnu : {univers}")
    return terme[0]


def condition_univers(cx: sqlite3.Connection, univers: str | None, alias: str = "o") -> tuple[str, list]:
    """Condition SQL : l'objet est classé dans cet univers ou un de ses sous-univers.

    ``univers`` : libellé d'un terme de l'axe « univers », ou « (sans univers) ». Vide : pas de filtre.
    """
    if not univers:
        return "1", []
    classe = (f"EXISTS (SELECT 1 FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
              f"WHERE c.objet_id = {alias}.id AND a.code = ?")
    if univers == SANS_UNIVERS:
        return "NOT " + classe + ")", [AXE_UNIVERS]
    terme = cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? AND t.libelle = ?",
                       (AXE_UNIVERS, univers)).fetchone()
    if not terme:
        raise ErreurEdition(f"univers inconnu : {univers}")
    ids = descendants(cx, terme[0])
    sql = (f"EXISTS (SELECT 1 FROM classement c WHERE c.objet_id = {alias}.id AND c.terme_id IN "
           f"({','.join('?' * len(ids))}))")
    from omnipotent.divergence import heritees
    recues = heritees(cx, ids)  # ce qui existait à la divergence d'une ligne de cet univers (Thanarchy)
    if recues:
        return f"({sql} OR {alias}.id IN (SELECT value FROM json_each(?)))", [*ids, json.dumps(recues)]
    return sql, ids


def univers_precis(cx: sqlite3.Connection, ids: list[str]) -> dict[str, list[str]]:
    """Univers de chaque fiche, les plus précis seulement (« Divergence : Thanarchy » plutôt que
    « Univers réels » quand la fiche est classée dans les deux)."""
    if not ids:
        return {}
    parents = dict(cx.execute("SELECT t.libelle, p.libelle FROM terme t JOIN terme p ON p.id = t.parent_id "
                              "JOIN axe a ON a.id = t.axe_id WHERE a.code = ?", (AXE_UNIVERS,)).fetchall())
    classes: dict[str, list[str]] = {}
    for i in range(0, len(ids), 500):
        lot = ids[i:i + 500]
        for o, libelle in cx.execute(
                "SELECT c.objet_id, t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a "
                f"ON a.id = t.axe_id WHERE a.code = ? AND c.objet_id IN ({','.join('?' * len(lot))}) "
                "ORDER BY t.libelle", (AXE_UNIVERS, *lot)):
            classes.setdefault(o, []).append(libelle)
    res = {}
    for o, univers in classes.items():
        englobants = set()
        for u in univers:
            p = parents.get(u)
            while p and p not in englobants:
                englobants.add(p)
                p = parents.get(p)
        res[o] = [u for u in univers if u not in englobants]
    return res


# une couleur (« #9b59b6 », « purple ») éventuellement suivie d'un symbole, ou un émoji seul (« 🟣 »)
PASTILLE = re.compile(r"^(?:(#[0-9a-fA-F]{3,8}|[a-zA-Z]+)(?:\s+(\S.{0,3}))?|[^\sa-zA-Z0-9#]{1,4})$")


def pastilles_univers(cx: sqlite3.Connection) -> dict[str, str]:
    """{libellé de l'univers: pastille} ; sans pastille enregistrée, celle de CONFIG["pastilles_univers"]
    (icônes Notion), sinon celle de son parent le plus proche."""
    from omnipotent.notion.importer import CONFIG
    defaut = CONFIG.get("pastilles_univers", {})
    termes = {r[0]: (r[1], r[2], r[3] or defaut.get(r[1])) for r in cx.execute(
        "SELECT t.id, t.libelle, t.parent_id, t.pastille FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ?",
        (AXE_UNIVERS,))}
    res = {}
    for libelle, parent, pastille in termes.values():
        vus = set()
        while not pastille and parent in termes and parent not in vus:
            vus.add(parent)
            _, parent, pastille = termes[parent]
        if pastille:
            res[libelle] = pastille
    return res


def poser_pastille(cx: sqlite3.Connection, univers: str, pastille: str | None) -> None:
    """Change la pastille d'un univers (« 🟣 », « #c0392b », « #c0392b ☭ » ; vide : celle par défaut)."""
    pastille = (pastille or "").strip() or None
    if pastille and not PASTILLE.match(pastille):
        raise ErreurEdition(f"pastille illisible : « {pastille} » (attendu une couleur, par ex. #c0392b, "
                            "éventuellement suivie d'un symbole)")
    n = cx.execute("UPDATE terme SET pastille=? WHERE libelle=? AND axe_id IN (SELECT id FROM axe WHERE code=?)",
                   (pastille, univers, AXE_UNIVERS)).rowcount
    if not n:
        raise ErreurEdition(f"univers inconnu : {univers}")
    cx.commit()


def lister_univers(cx: sqlite3.Connection) -> list[dict]:
    """Les univers en arbre (ordre d'affichage, avec leur profondeur), leur pastille, le nombre de fiches
    classées dans chacun (``fiches``) et avec ses sous-univers (``total``)."""
    from omnipotent.divergence import heritees
    pastilles = pastilles_univers(cx)
    memo: dict = {}
    termes = cx.execute("SELECT t.id, t.libelle, t.parent_id, (SELECT count(*) FROM classement c JOIN objet o "
                        "ON o.id = c.objet_id WHERE c.terme_id = t.id AND o.supprime_le IS NULL) FROM terme t "
                        "JOIN axe a ON a.id = t.axe_id WHERE a.code = ? ORDER BY t.libelle", (AXE_UNIVERS,)).fetchall()
    enfants: dict = {}
    for t in termes:
        enfants.setdefault(t[2], []).append(t)
    res: list[dict] = []

    def parcourir(parent, profondeur):
        for t in enfants.get(parent, []):
            ids = descendants(cx, t[0])
            # fiches de l'univers et de ses sous-univers, chacune une fois, plus celles qu'une de ses lignes
            # temporelles reçoit de sa parente (existantes à la divergence)
            total = cx.execute(
                f"SELECT count(*) FROM (SELECT c.objet_id FROM classement c JOIN objet o ON o.id = c.objet_id "
                f"WHERE o.supprime_le IS NULL AND c.terme_id IN ({','.join('?' * len(ids))}) "
                "UNION SELECT value FROM json_each(?))", [*ids, json.dumps(heritees(cx, ids, memo))]).fetchone()[0]
            res.append({"libelle": t[1], "profondeur": profondeur, "fiches": t[3], "total": total,
                        "pastille": pastilles.get(t[1])})
            parcourir(t[0], profondeur + 1)
    parcourir(None, 0)
    return res
