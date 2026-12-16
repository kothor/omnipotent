"""Lecture des objets autres que les fiches et les modèles, pour la barre de gauche (liste déroulante Fiches /
Modèles / Tags / Valeurs) et leurs pages : les TAGS (termes de classement, sauf univers, rangés sous leur axe)
et les VALEURS (champs des modèles, une par code). En lecture seulement : on les règle encore par la CLI
(``terme … --avec``, ``modele … --tag``, ``--renommer-champ``)."""

import sqlite3

from omnipotent import modeles, tags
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
    """La page d'un tag : son chemin (axe, tags parents), ses fiches, les tags dessous, ses règles avec d'autres
    tags (un interdit vaut dans les deux sens) et les modèles qui le posent. Un axe (« axe:nature ») s'affiche
    comme un tag parent : ses fiches sont celles de ses tags."""
    a = cx.execute("SELECT libelle, code FROM axe WHERE id = ?", (tid,)).fetchone()
    if a:
        if a[1].casefold() == AXE_UNIVERS:
            raise ValueError(f"tag inconnu : « {tid} »")
        fiches = cx.execute("SELECT count(DISTINCT c.objet_id) FROM classement c JOIN terme t ON t.id = c.terme_id "
                            "JOIN objet o ON o.id = c.objet_id WHERE t.axe_id = ? AND o.supprime_le IS NULL",
                            (tid,)).fetchone()[0]
        return {"id": tid, "libelle": a[0], "chemin": [], "definition": None, "fiches": fiches, "axe": True,
                "sous_tags": _sous_tags(cx, tid), "regles": [], "modeles": []}
    r = cx.execute("SELECT t.libelle, t.parent_id, a.libelle, a.code, t.definition, a.id FROM terme t "
                   "JOIN axe a ON a.id = t.axe_id WHERE t.id = ?", (tid,)).fetchone()
    if not r or r[3].casefold() == AXE_UNIVERS:
        raise ValueError(f"tag inconnu : « {tid} »")
    parents, p = [], r[1]
    while p:
        q = cx.execute("SELECT libelle, parent_id FROM terme WHERE id = ?", (p,)).fetchone()
        if not q:
            break
        parents.append({"id": p, "libelle": q[0]})
        p = q[1]
    chemin = [{"id": r[5], "libelle": r[2]}, *reversed(parents)]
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
    imposes = _imposes(cx, tid, types)
    modeles_ = [{"type": types[t]["code"], "libelle": types[t]["code"], "regle": regle,
                 "impose": imposes.get(types[t]["code"])}
                for t, regle in cx.execute("SELECT type_id, regle FROM tag_modele WHERE terme_id = ?", (tid,))
                if t in types]
    # « Entraîne » (Kothor, 16/12) : un tag obligatoire pour un autre, à sens unique ; ↔ s'il l'est aussi en retour
    obl = {(a, b) for a, b in cx.execute("SELECT terme_id, autre_id FROM tag_regle WHERE regle = 'obligatoire'")}
    entraine = [{"id": b, "libelle": _libelle_tag(cx, b), "double": (b, tid) in obl, "fiches": _fiches_tag(cx, b)}
                for a, b in obl if a == tid]
    entraine_par = [{"id": a, "libelle": _libelle_tag(cx, a), "double": (tid, a) in obl} for a, b in obl if b == tid]
    poses = [t for t, regle in cx.execute("SELECT type_id, regle FROM tag_modele WHERE terme_id = ?", (tid,))
             if regle == "obligatoire" and t in types]
    obligatoire_dans = [{"type": types[t]["code"], "fiches": _fiches_modele(cx, types, t)} for t in poses]
    return {"id": tid, "libelle": r[0], "chemin": chemin, "definition": r[4], "fiches": fiches,
            "entraine": sorted(entraine, key=lambda x: x["libelle"].casefold()),
            "entraine_par": sorted(entraine_par, key=lambda x: x["libelle"].casefold()),
            "obligatoire_dans": sorted(obligatoire_dans, key=lambda x: x["type"].casefold()),
            "sous_tags": _sous_tags(cx, tid), "imposes": imposes,
            "regles": sorted(regles, key=lambda x: x["libelle"].casefold()),
            "modeles": sorted(modeles_, key=lambda x: x["libelle"].casefold())}


def _fiches_tag(cx: sqlite3.Connection, tid: str) -> int:
    cond, params = sql_a_le_tag(cx, "o", tid)
    return cx.execute(f"SELECT count(*) FROM objet o WHERE o.supprime_le IS NULL AND {cond}", params).fetchone()[0]


def _fiches_modele(cx: sqlite3.Connection, types: dict, tid: str) -> int:
    """Fiches du modèle et de ses sous-modèles."""
    ids = list(modeles._descendance(types, tid))
    return cx.execute(f"SELECT count(*) FROM objet WHERE supprime_le IS NULL AND type_id IN ({','.join('?' * len(ids))})",
                      ids).fetchone()[0]


def _imposes(cx: sqlite3.Connection, tid: str, types: dict) -> dict[str, dict]:
    """{code du modèle: {regle, par}} : les modèles dont un modèle parent rend ce tag obligatoire ou interdit. Un
    sous-modèle ne peut que durcir : sur la page du tag, leur ligne ne se déplace pas (🔒, à changer sur « par »)."""
    p, regles, arbre = tags.propres(cx), tags.regles_entre(cx), tags._arbre(cx)
    res = {}
    for d in types.values():
        parent = d.get("parent")
        if not parent:
            continue
        regle, ou = tags.du_modele(cx, parent, p, regles, arbre).get(tid, ("facultatif", None))
        if regle in ("obligatoire", "interdit"):
            res[d["code"]] = {"regle": regle, "par": types[ou]["code"] if ou in types else "un autre tag"}
    return res


def _sous_tags(cx: sqlite3.Connection, parent: str) -> list[dict]:
    """Les tags juste dessous (d'un tag, ou d'un axe pour ceux qui n'ont pas de tag parent)."""
    if parent.startswith("axe:"):
        lignes = cx.execute("SELECT id, libelle FROM terme WHERE axe_id = ? AND parent_id IS NULL", (parent,))
    else:
        lignes = cx.execute("SELECT id, libelle FROM terme WHERE parent_id = ?", (parent,))
    return [{"id": i, "libelle": libelle} for i, libelle in sorted(lignes, key=lambda x: x[1].casefold())]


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
