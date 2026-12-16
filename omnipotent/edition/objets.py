"""Lecture des objets autres que les fiches et les modèles, pour la barre de gauche (liste déroulante Fiches /
Modèles / Tags / Valeurs) et leurs pages : les TAGS (termes de classement, sauf univers, rangés sous leur axe)
et les VALEURS (champs des modèles, une par code). En lecture seulement : on les règle encore par la CLI
(``terme … --avec``, ``modele … --tag``, ``--renommer-champ``)."""

import sqlite3

from omnipotent import modeles
from omnipotent.tags import AXE_UNIVERS, sql_a_le_tag

TYPES_VALEUR = {"texte": "texte", "nombre": "nombre", "date": "date", "booléen": "oui / non"}


def lister_tags(cx: sqlite3.Connection) -> list[dict]:
    """Tous les tags, à plat, dans l'ordre de l'arbre : chaque axe (sauf univers) puis ses termes sous leur parent.
    {id, libelle, parent (id ou None), profondeur, fiches (fiches classées, corbeille exclue), enfants}."""
    fiches = dict(cx.execute("SELECT c.terme_id, count(DISTINCT c.objet_id) FROM classement c "
                             "JOIN objet o ON o.id = c.objet_id WHERE o.supprime_le IS NULL GROUP BY c.terme_id"))
    termes = cx.execute("SELECT t.id, t.axe_id, t.parent_id, t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id "
                        "WHERE a.code != ? COLLATE NOCASE", (AXE_UNIVERS,)).fetchall()
    sous: dict[str, list] = {}
    for tid, axe, parent, libelle in termes:
        sous.setdefault(parent or axe, []).append((libelle, tid))
    res: list[dict] = []

    def descendre(parent: str, profondeur: int) -> int:
        total = 0
        for libelle, tid in sorted(sous.get(parent, []), key=lambda x: x[0].casefold()):
            ligne = {"id": tid, "libelle": libelle, "parent": parent, "profondeur": profondeur,
                     "fiches": fiches.get(tid, 0)}
            res.append(ligne)
            ligne["enfants"] = len(sous.get(tid, []))
            total += ligne["fiches"] + descendre(tid, profondeur + 1)
        return total

    for aid, libelle in cx.execute("SELECT id, libelle FROM axe WHERE code != ? COLLATE NOCASE ORDER BY libelle",
                                   (AXE_UNIVERS,)):
        ligne = {"id": aid, "libelle": libelle, "parent": None, "profondeur": 0, "fiches": 0, "axe": True,
                 "enfants": len(sous.get(aid, []))}
        res.append(ligne)
        descendre(aid, 1)
    return res


def _libelle_tag(cx: sqlite3.Connection, tid: str) -> str:
    r = cx.execute("SELECT libelle FROM terme WHERE id = ?", (tid,)).fetchone()
    return r[0] if r else tid


def tag(cx: sqlite3.Connection, tid: str) -> dict:
    """La page d'un tag : son chemin (axe, parents), ses fiches, ses règles avec d'autres tags (posées dans un
    sens ou dans l'autre : un interdit vaut dans les deux) et les modèles qui le posent."""
    r = cx.execute("SELECT t.libelle, t.parent_id, a.libelle, a.code, t.definition FROM terme t "
                   "JOIN axe a ON a.id = t.axe_id WHERE t.id = ?", (tid,)).fetchone()
    if not r or r[3].casefold() == AXE_UNIVERS:
        raise ValueError(f"tag inconnu : « {tid} »")
    chemin, p = [r[2]], r[1]
    parents = []
    while p:
        q = cx.execute("SELECT libelle, parent_id FROM terme WHERE id = ?", (p,)).fetchone()
        if not q:
            break
        parents.append(q[0])
        p = q[1]
    chemin += list(reversed(parents))
    cond, params = sql_a_le_tag(cx, "o", tid)  # classées ainsi, ou d'un modèle qui l'a obligatoire
    fiches = cx.execute(f"SELECT count(*) FROM objet o WHERE o.supprime_le IS NULL AND {cond}", params).fetchone()[0]
    regles = []
    for autre, regle in cx.execute("SELECT autre_id, regle FROM tag_regle WHERE terme_id = ?", (tid,)):
        regles.append({"id": autre, "libelle": _libelle_tag(cx, autre), "regle": regle, "pose_ici": True})
    for autre, regle in cx.execute("SELECT terme_id, regle FROM tag_regle WHERE autre_id = ? AND regle = 'interdit'",
                                   (tid,)):
        if not any(x["id"] == autre for x in regles):
            regles.append({"id": autre, "libelle": _libelle_tag(cx, autre), "regle": regle, "pose_ici": False})
    types = modeles._types(cx)
    modeles_ = [{"type": types[t]["code"], "libelle": types[t].get("libelle") or types[t]["code"], "regle": regle}
                for t, regle in cx.execute("SELECT type_id, regle FROM tag_modele WHERE terme_id = ?", (tid,))
                if t in types]
    return {"id": tid, "libelle": r[0], "chemin": chemin, "definition": r[4], "fiches": fiches,
            "regles": sorted(regles, key=lambda x: x["libelle"].casefold()),
            "modeles": sorted(modeles_, key=lambda x: x["libelle"].casefold())}


def lister_valeurs(cx: sqlite3.Connection) -> list[dict]:
    """Les valeurs (champs), une par code, même déclarées sur plusieurs modèles : {code, libelle, nature, type,
    modeles}. Le libellé : le plus courant (« Début » sur deux modèles, « Date » sur un)."""
    par_code: dict[str, dict] = {}
    for code, libelle, nature in cx.execute("SELECT code, libelle, nature FROM champ ORDER BY type_id"):
        v = par_code.setdefault(code, {"code": code, "libelles": {}, "nature": nature, "modeles": 0})
        v["libelles"][libelle] = v["libelles"].get(libelle, 0) + 1
        v["modeles"] += 1
    res = []
    for v in par_code.values():
        libelles = v.pop("libelles")
        v["libelle"] = max(libelles, key=lambda x: (libelles[x], x))
        v["type"] = TYPES_VALEUR.get(v["nature"], v["nature"])
        res.append(v)
    return sorted(res, key=lambda v: v["libelle"].casefold())


def valeur(cx: sqlite3.Connection, code: str) -> dict:
    """La page d'une valeur : son nom, son type, combien de fiches l'ont, et chaque modèle qui la déclare avec sa
    règle (obligatoire, facultative, interdite), son « au plus » et ses fiches qui l'ont."""
    lignes = cx.execute("SELECT c.id, c.type_id, c.libelle, c.nature, t.code FROM champ c "
                        "JOIN type t ON t.objet_id = c.type_id WHERE c.code = ? ORDER BY t.code", (code,)).fetchall()
    if not lignes:
        raise ValueError(f"valeur inconnue : « {code} »")
    fiches = cx.execute("SELECT count(DISTINCT v.objet_id) FROM valeur v JOIN champ c ON c.id = v.champ_id "
                        "JOIN objet o ON o.id = v.objet_id WHERE c.code = ? AND o.supprime_le IS NULL",
                        (code,)).fetchone()[0]
    modeles_ = []
    for _cid, _tid, libelle, _nature, type_code in lignes:
        m = modeles.modele(cx, type_code)
        p = next((x for x in m["liens"] if x["lien"] == modeles.CHAMP + code), None)
        modeles_.append({"type": type_code, "libelle_champ": libelle, "regle": p and p["regle"],
                         "verrouillee": p and p.get("verrouillee"), "maximum": p and p.get("maximum"),
                         "fiches_qui_ont": p["fiches"] if p else 0, "fiches": m["fiches"]})
    libelles = [x[2] for x in lignes]
    nature = lignes[0][3]
    return {"code": code, "libelle": max(set(libelles), key=libelles.count), "nature": nature,
            "type": TYPES_VALEUR.get(nature, nature), "fiches": fiches, "modeles": modeles_}
