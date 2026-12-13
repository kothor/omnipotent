"""Modèles des types : quels liens sont obligatoires, facultatifs ou interdits pour chaque type de fiche.

Les règles sont des données (table ``regle_lien``, rangée dans les catalogues) : rien n'est codé en dur.
Un lien se désigne par le code de son type de relation, précédé de « ~ » quand la fiche en est la cible
(comme dans ``edition.lister_types_relation`` : sur un lieu, « ~Histoire:Géographie » = les événements qui
s'y passent). Un sous-type hérite des règles de son type (un archipel est un lieu) et peut les changer ;
un type racine sans règle laisse le lien facultatif.

Une règle non respectée par des fiches existantes (lien interdit présent, lien obligatoire absent) est
signalée : nombre de fiches en défaut et leur liste. Chaque fiche est jugée selon les règles de son propre
type (un sous-type qui a changé la règle n'est pas compté avec son parent).
"""

import json
import sqlite3

REGLES = ("obligatoire", "facultatif", "interdit")
PAR_DEFAUT = "facultatif"
INVERSE = "~"
LIMITE_FICHES = 200


class ErreurModele(ValueError):
    pass


# -- arbre des types ---------------------------------------------------------------------------------
def _types(cx: sqlite3.Connection) -> dict[str, dict]:
    """{id du type: {code, parent}}."""
    return {r[0]: {"code": r[1], "parent": r[2]} for r in cx.execute("SELECT objet_id, code, parent_id FROM type")}


def _type_id(cx: sqlite3.Connection, code: str) -> str:
    r = cx.execute("SELECT objet_id FROM type WHERE code = ? COLLATE NOCASE", (code.strip(),)).fetchone()
    if not r:
        raise ErreurModele(f"type inconnu : « {code} »")
    return r[0]


def _ascendance(types: dict[str, dict], tid: str) -> list[str]:
    chaine = []
    while tid and tid not in chaine and tid in types:
        chaine.append(tid)
        tid = types[tid]["parent"]
    return chaine


def _descendance(types: dict[str, dict], tid: str) -> list[str]:
    res, a_voir = [], [tid]
    while a_voir:
        t = a_voir.pop()
        if t in res:
            continue
        res.append(t)
        a_voir += [x for x, d in types.items() if d["parent"] == t]
    return res


# -- liens -------------------------------------------------------------------------------------------
def _types_relation(cx: sqlite3.Connection) -> dict[str, dict]:
    """{id du type de relation: {code, libelle, libelle_inverse, symetrique, calcule}}."""
    return {r[0]: {"code": r[1], "libelle": r[2], "libelle_inverse": r[3], "symetrique": bool(r[4]),
                   "calcule": bool(r[5])}
            for r in cx.execute("SELECT id, code, libelle, libelle_inverse, symetrique, calcul FROM type_relation")}


def code_lien(code_relation: str, sens: str) -> str:
    return (INVERSE if sens == "entrant" else "") + code_relation


def lire_lien(cx: sqlite3.Connection, lien: str) -> tuple[str, str]:
    """(id du type de relation, sens) d'après « code » ou « ~code »."""
    sens = "entrant" if lien.startswith(INVERSE) else "sortant"
    code = lien[len(INVERSE):] if sens == "entrant" else lien
    r = cx.execute("SELECT id, symetrique FROM type_relation WHERE code = ? COLLATE NOCASE", (code.strip(),)).fetchone()
    if not r:
        raise ErreurModele(f"type de lien inconnu : « {lien} »")
    if r[1]:  # un lien symétrique n'a pas de sens : une seule règle
        sens = "sortant"
    return r[0], sens


def libelle_lien(cx: sqlite3.Connection, lien: str) -> str:
    try:
        tr, sens = lire_lien(cx, lien)
    except ErreurModele:
        return lien
    libelle, inverse = cx.execute("SELECT libelle, libelle_inverse FROM type_relation WHERE id=?", (tr,)).fetchone()
    return (inverse or f"{libelle} (inverse)") if sens == "entrant" else libelle


# -- règles ------------------------------------------------------------------------------------------
def _regles_propres(cx: sqlite3.Connection) -> dict[str, dict[tuple[str, str], str]]:
    """{type: {(type de relation, sens): règle}} : les règles posées sur chaque type, sans héritage."""
    res: dict[str, dict[tuple[str, str], str]] = {}
    for tid, tr, sens, regle in cx.execute("SELECT type_id, type_relation_id, sens, regle FROM regle_lien"):
        res.setdefault(tid, {})[(tr, sens)] = regle
    return res


def regles_propres(cx: sqlite3.Connection, type_id: str) -> dict[str, str]:
    """Règles posées sur ce type (sans héritage), par code de lien : sert à l'historique de la fiche du type."""
    return {code_lien(code, sens): regle for code, sens, regle in cx.execute(
        "SELECT t.code, r.sens, r.regle FROM regle_lien r JOIN type_relation t ON t.id = r.type_relation_id "
        "WHERE r.type_id = ? ORDER BY t.code, r.sens", (type_id,))}


def _effective(types, propres, tid: str, cle: tuple[str, str]) -> tuple[str, str | None]:
    """(règle, type où elle est posée ; None = facultatif par défaut, rien de posé)."""
    for t in _ascendance(types, tid):
        if cle in propres.get(t, {}):
            return propres[t][cle], t
    return PAR_DEFAUT, None


def regle(cx: sqlite3.Connection, type_code: str, lien: str) -> str:
    """Règle qui s'applique à un type de fiche pour ce lien (héritage compris)."""
    return _effective(_types(cx), _regles_propres(cx), _type_id(cx, type_code), lire_lien(cx, lien))[0]


def liens_interdits(cx: sqlite3.Connection, type_id: str) -> set[str]:
    """Codes des liens interdits pour ce type (héritage compris) : pour ne pas les proposer."""
    types, propres = _types(cx), _regles_propres(cx)
    trs = _types_relation(cx)
    cles = {c for t in _ascendance(types, type_id) for c in propres.get(t, {})}
    return {code_lien(trs[c[0]]["code"], c[1]) for c in cles
            if c[0] in trs and _effective(types, propres, type_id, c)[0] == "interdit"}


def liens_permis(cx: sqlite3.Connection, type_id: str) -> dict[str, str]:
    """Liens qu'une règle autorise expressément pour ce type (héritage compris) : {code: « facultatif » ou
    « obligatoire »}. Proposés en mode Modifier même si aucune fiche ne les a encore."""
    types, propres = _types(cx), _regles_propres(cx)
    trs = _types_relation(cx)
    cles = {c for t in _ascendance(types, type_id) for c in propres.get(t, {})}
    res = {}
    for c in cles:
        if c[0] in trs:
            r = _effective(types, propres, type_id, c)[0]
            if r != "interdit":
                res[code_lien(trs[c[0]]["code"], c[1])] = r
    return res


def a_des_regles(cx: sqlite3.Connection, type_id: str) -> bool:
    """Le type, ou un de ses parents, a-t-il un modèle (au moins une règle) ?"""
    propres = _regles_propres(cx)
    return any(propres.get(t) for t in _ascendance(_types(cx), type_id))


def verifier_lien(cx: sqlite3.Connection, type_relation_id: str, source: str, cible: str) -> None:
    """Refuse un lien que le modèle du type de la source (sens sortant) ou de la cible (sens entrant) interdit."""
    types, propres = _types(cx), _regles_propres(cx)
    if not propres:
        return
    sym, libelle, inverse = cx.execute("SELECT symetrique, libelle, libelle_inverse FROM type_relation WHERE id=?",
                                       (type_relation_id,)).fetchone()
    for objet, sens, nom in ((source, "sortant", libelle), (cible, "entrant", inverse or libelle)):
        cle = (type_relation_id, "sortant" if sym else sens)
        tid = cx.execute("SELECT type_id FROM objet WHERE id=?", (objet,)).fetchone()[0]
        regle_, ou = _effective(types, propres, tid, cle)
        if regle_ == "interdit":
            raise ErreurModele(
                f"lien « {nom} » interdit pour les fiches de type {types[tid]['code']} (modèle du type "
                f"{types[ou]['code']} ; à changer dans « ⚙ Modèles des types » si besoin)")


def _usages(cx: sqlite3.Connection, types_ids: list[str]) -> dict[tuple[str, str, str], int]:
    """{(type de fiche, type de relation, sens): nombre de fiches (pas à la corbeille) qui ont ce lien}.
    Un lien symétrique compte des deux côtés, sous le sens « sortant »."""
    if not types_ids:
        return {}
    place = ",".join("?" * len(types_ids))
    res: dict[tuple[str, str, str], int] = {}
    for ici, autre, sens in (("source_id", "cible_id", "sortant"), ("cible_id", "source_id", "entrant")):
        for tid, tr, n in cx.execute(
                f"SELECT o.type_id, r.type_relation_id, count(DISTINCT o.id) FROM relation r "
                f"JOIN objet o ON o.id = r.{ici} JOIN objet x ON x.id = r.{autre} "
                f"JOIN type_relation t ON t.id = r.type_relation_id "
                f"WHERE o.type_id IN ({place}) AND o.supprime_le IS NULL AND x.supprime_le IS NULL "
                f"AND t.symetrique = 0 GROUP BY o.type_id, r.type_relation_id", types_ids):
            res[(tid, tr, sens)] = n
    for tid, tr, n in cx.execute(  # lien symétrique : la fiche l'a qu'elle soit source ou cible
            f"SELECT o.type_id, l.tr, count(DISTINCT o.id) FROM (SELECT r.source_id AS ici, r.cible_id AS autre, "
            f"r.type_relation_id AS tr FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
            f"WHERE t.symetrique = 1 UNION ALL SELECT r.cible_id, r.source_id, r.type_relation_id FROM relation r "
            f"JOIN type_relation t ON t.id = r.type_relation_id WHERE t.symetrique = 1) l "
            f"JOIN objet o ON o.id = l.ici JOIN objet x ON x.id = l.autre "
            f"WHERE o.type_id IN ({place}) AND o.supprime_le IS NULL AND x.supprime_le IS NULL "
            f"GROUP BY o.type_id, l.tr", types_ids):
        res[(tid, tr, "sortant")] = n
    return res


def _totaux(cx: sqlite3.Connection, types_ids: list[str]) -> dict[str, int]:
    place = ",".join("?" * len(types_ids))
    return {r[0]: r[1] for r in cx.execute(
        f"SELECT type_id, count(*) FROM objet WHERE type_id IN ({place}) AND supprime_le IS NULL GROUP BY type_id",
        types_ids)}


def modele(cx: sqlite3.Connection, type_code: str) -> dict:
    """Le modèle d'un type : chaque lien possible (dans les deux sens) avec sa règle, d'où elle vient,
    combien de fiches du type (sous-types compris) ont ce lien et combien sont en défaut."""
    types, propres, trs = _types(cx), _regles_propres(cx), _types_relation(cx)
    propres_vers = _vers_propres(cx)
    tid = _type_id(cx, type_code)
    famille = _descendance(types, tid)
    usages, totaux = _usages(cx, famille), _totaux(cx, famille)
    liens = []
    for tr, d in sorted(trs.items(), key=lambda x: x[1]["code"]):
        for sens in (("sortant",) if d["symetrique"] else ("sortant", "entrant")):
            cle = (tr, sens)
            regle_, ou = _effective(types, propres, tid, cle)
            parent = types[tid]["parent"]  # ce qui s'appliquerait sans règle posée ici
            heritee, heritee_de = _effective(types, propres, parent, cle) if parent else (PAR_DEFAUT, None)
            vers, vers_de = _vers_effectif(types, propres_vers, tid, cle)
            n_ont = sum(usages.get((t, tr, sens), 0) for t in famille)
            defauts = 0
            for t in famille:  # chaque fiche est jugée selon la règle de son propre type
                r_t = _effective(types, propres, t, cle)[0]
                if r_t == "interdit":
                    defauts += usages.get((t, tr, sens), 0)
                elif r_t == "obligatoire":
                    defauts += totaux.get(t, 0) - usages.get((t, tr, sens), 0)
            liens.append({
                "lien": code_lien(d["code"], sens), "code": d["code"], "sens": sens,
                "libelle": (d["libelle_inverse"] or f"{d['libelle']} (inverse)") if sens == "entrant" else d["libelle"],
                "base": d["code"].split(":", 1)[0] if ":" in d["code"] else "",
                "calcule": d["calcule"], "symetrique": d["symetrique"],
                "regle": regle_, "propre": propres.get(tid, {}).get(cle),
                "herite_de": types[ou]["code"] if ou and ou != tid else None,
                "heritee": heritee, "heritee_de": types[heritee_de]["code"] if heritee_de else None,
                "fiches": n_ont, "sans": sum(totaux.values()) - n_ont, "defauts": defauts,
                # vers quelles fiches va ce lien (« Événement (Naissance) ») : sert à choisir le type de lien
                "vers": vers, "vers_propre": propres_vers.get(tid, {}).get(cle),
                "vers_herite_de": types[vers_de]["code"] if vers_de and vers_de != tid else None,
                "vers_heritees": _vers_effectif(types, propres_vers, parent, cle)[0] if parent else [],
            })
    parent = types[tid]["parent"]
    return {
        "type": types[tid]["code"],
        "parent": types[parent]["code"] if parent in types else None,
        "ascendance": [types[t]["code"] for t in _ascendance(types, tid)],
        "sous_types": sorted(types[t]["code"] for t in famille if types[t]["parent"] == tid),
        "fiches": sum(totaux.values()),
        "defauts": sum(x["defauts"] for x in liens),
        "regles_en_defaut": sum(1 for x in liens if x["defauts"]),
        "liens": liens,
    }


def _condition_lien(sym: bool, sens: str) -> str:
    """Condition SQL « la fiche o a ce lien » (paramètre :tr), liens vers la corbeille exclus."""
    if sym:
        return ("(EXISTS (SELECT 1 FROM relation r JOIN objet x ON x.id = r.cible_id WHERE r.source_id = o.id "
                "AND r.type_relation_id = :tr AND x.supprime_le IS NULL) OR EXISTS (SELECT 1 FROM relation r "
                "JOIN objet x ON x.id = r.source_id WHERE r.cible_id = o.id AND r.type_relation_id = :tr "
                "AND x.supprime_le IS NULL))")
    ici, autre = ("source_id", "cible_id") if sens == "sortant" else ("cible_id", "source_id")
    return (f"EXISTS (SELECT 1 FROM relation r JOIN objet x ON x.id = r.{autre} WHERE r.{ici} = o.id "
            "AND r.type_relation_id = :tr AND x.supprime_le IS NULL)")


def _liste(cx: sqlite3.Connection, union: str, params: dict, limite: int) -> dict:
    total = cx.execute(f"SELECT count(*) FROM ({union})", params).fetchone()[0]
    lignes = cx.execute(
        f"SELECT d.id, d.regle, t.code, (SELECT texte FROM nom WHERE objet_id = d.id AND sorte = 'principal' "
        f"ORDER BY id LIMIT 1) AS nom FROM ({union}) d JOIN objet o ON o.id = d.id JOIN type t ON t.objet_id = o.type_id "
        f"ORDER BY nom COLLATE NOCASE LIMIT {int(limite)}", params).fetchall()
    return {"total": total, "fiches": [{"id": r[0], "regle": r[1], "type": r[2], "nom": r[3] or r[0]} for r in lignes]}


def fiches_lien(cx: sqlite3.Connection, type_code: str, lien: str, avec: bool,
                limite: int = LIMITE_FICHES) -> dict:
    """Les fiches du type (sous-types compris) qui ont ce lien (``avec``), ou qui ne l'ont pas : pour voir, avant
    de rendre un lien interdit ou obligatoire, quelles fiches seraient en défaut."""
    types, propres = _types(cx), _regles_propres(cx)
    tid = _type_id(cx, type_code)
    tr, sens = lire_lien(cx, lien)
    sym = bool(cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (tr,)).fetchone()[0])
    morceaux, params = [], {"tr": tr}
    condition = _condition_lien(sym, sens) if avec else f"NOT {_condition_lien(sym, sens)}"
    par_regle: dict[str, list[str]] = {}
    for t in _descendance(types, tid):
        par_regle.setdefault(_effective(types, propres, t, (tr, sens))[0], []).append(t)
    for regle_, ids in par_regle.items():
        noms = []
        for i, t in enumerate(ids):
            params[f"{regle_[0]}{i}"] = t
            noms.append(f":{regle_[0]}{i}")
        morceaux.append(f"SELECT o.id, '{regle_}' AS regle FROM objet o WHERE o.supprime_le IS NULL "
                        f"AND o.type_id IN ({','.join(noms)}) AND {condition}")
    return _liste(cx, " UNION ALL ".join(morceaux), params, limite)


def fiches_en_defaut(cx: sqlite3.Connection, type_code: str, lien: str, limite: int = LIMITE_FICHES) -> dict:
    """Les fiches du type (sous-types compris) qui ne respectent pas la règle de ce lien, selon leur type."""
    types, propres = _types(cx), _regles_propres(cx)
    tid = _type_id(cx, type_code)
    tr, sens = lire_lien(cx, lien)
    sym = cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (tr,)).fetchone()[0]
    par_regle: dict[str, list[str]] = {"interdit": [], "obligatoire": []}
    for t in _descendance(types, tid):
        r_t = _effective(types, propres, t, (tr, sens))[0]
        if r_t in par_regle:
            par_regle[r_t].append(t)
    a_le_lien = _condition_lien(bool(sym), sens)
    morceaux, params = [], {"tr": tr}
    for regle_, ids in par_regle.items():
        if not ids:
            continue
        noms = []
        for i, t in enumerate(ids):
            params[f"{regle_[0]}{i}"] = t
            noms.append(f":{regle_[0]}{i}")
        condition = a_le_lien if regle_ == "interdit" else f"NOT {a_le_lien}"
        morceaux.append(f"SELECT o.id, '{regle_}' AS regle FROM objet o WHERE o.supprime_le IS NULL "
                        f"AND o.type_id IN ({','.join(noms)}) AND {condition}")
    if not morceaux:
        return {"total": 0, "fiches": []}
    return _liste(cx, " UNION ALL ".join(morceaux), params, limite)


def deduire(cx: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Règles de départ déduites des fiches, pour les types racines qui n'ont encore aucune règle : un lien que
    des fiches du type (sous-types compris) ont déjà est facultatif, un lien qu'aucune n'a est interdit.
    Rien n'est obligatoire. Renvoie {type: {lien: règle}} sans rien écrire (voir ``Edition.deduire_regles``)."""
    types, propres, trs = _types(cx), _regles_propres(cx), _types_relation(cx)
    res: dict[str, dict[str, str]] = {}
    for tid, d in sorted(types.items(), key=lambda x: x[1]["code"]):
        if d["parent"] or propres.get(tid):
            continue
        famille = _descendance(types, tid)
        if not sum(_totaux(cx, famille).values()):
            continue  # type sans fiche : rien à déduire
        usages = _usages(cx, famille)
        utilises = {(tr, sens) for (_, tr, sens), n in usages.items() if n}
        regles = {}
        for tr, x in trs.items():
            for sens in (("sortant",) if x["symetrique"] else ("sortant", "entrant")):
                regles[code_lien(x["code"], sens)] = "facultatif" if (tr, sens) in utilises else "interdit"
        res[d["code"]] = regles
    return res


# -- « vers » : vers quelles fiches va chaque lien -----------------------------------------------------------
# Chaque élément : {"type": code d'un type (ses sous-types compris), "sorte": libellé de l'axe sorte, facultatif}.
# Sert à choisir le type de lien quand on lie une fiche à une autre : seuls les liens dont une cible correspond
# sont proposés, les plus précis d'abord (une sorte précise l'emporte sur un type seul).
SEUIL_SORTE = 0.9  # pré-remplissage : une sorte qui fait 90 % des fiches visées devient la cible


def _vers_propres(cx: sqlite3.Connection) -> dict[str, dict[tuple[str, str], list[dict]]]:
    res: dict[str, dict[tuple[str, str], list[dict]]] = {}
    for tid, tr, sens, vers in cx.execute("SELECT type_id, type_relation_id, sens, vers FROM vers_lien"):
        res.setdefault(tid, {})[(tr, sens)] = json.loads(vers)
    return res


def vers_propres(cx: sqlite3.Connection, type_id: str) -> dict[str, list[dict]]:
    """Cibles posées sur ce type (sans héritage), par code de lien : sert à l'historique de la fiche du type."""
    return {code_lien(code, sens): json.loads(vers) for code, sens, vers in cx.execute(
        "SELECT t.code, v.sens, v.vers FROM vers_lien v JOIN type_relation t ON t.id = v.type_relation_id "
        "WHERE v.type_id = ? ORDER BY t.code, v.sens", (type_id,))}


def _vers_effectif(types, propres, tid: str, cle: tuple[str, str]) -> tuple[list[dict], str | None]:
    """(cibles, type où elles sont posées ; None = rien de posé)."""
    for t in _ascendance(types, tid):
        if cle in propres.get(t, {}):
            return propres[t][cle], t
    return [], None


def texte_vers(vers: list[dict]) -> str:
    """« Événement (Naissance), Culture » ; « aucune » pour une liste vide."""
    return ", ".join(v["type"] + (f" ({v['sorte']})" if v.get("sorte") else "") for v in vers) or "aucune"


def verifier_vers(cx: sqlite3.Connection, vers: list[dict]) -> list[dict]:
    """Liste de cibles nettoyée (types et sortes vérifiés, doublons retirés, ordre stable)."""
    propre = []
    for v in vers:
        code = (v.get("type") or "").strip()
        r = cx.execute("SELECT code FROM type WHERE code = ? COLLATE NOCASE", (code,)).fetchone()
        if not r:
            raise ErreurModele(f"type inconnu : « {code} »")
        x = {"type": r[0]}
        sorte = (v.get("sorte") or "").strip()
        if sorte:
            s = cx.execute("SELECT t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = 'sorte' "
                           "AND t.libelle = ? COLLATE NOCASE", (sorte,)).fetchone()
            if not s:
                raise ErreurModele(f"sorte inconnue : « {sorte} »")
            x["sorte"] = s[0]
        if x not in propre:
            propre.append(x)
    return propre


def _precision(types: dict[str, dict], cible_type: str, cible_sortes: set[str], v: dict, codes: dict) -> tuple | None:
    """Si la fiche (type, sortes) correspond à la cible ``v`` : sa précision (sorte précisée, profondeur du type) ;
    sinon None."""
    tid = codes.get(v["type"])
    if tid is None or tid not in _ascendance(types, cible_type):
        return None
    if v.get("sorte") and v["sorte"] not in cible_sortes:
        return None
    return (1 if v.get("sorte") else 0, len(_ascendance(types, tid)))


def liens_vers(cx: sqlite3.Connection, type_id: str, cible: str, liens: list[str]) -> list[str]:
    """Parmi ``liens`` (codes, « ~code » pour l'autre sens), ceux que le modèle du type ``type_id`` fait aller
    vers la fiche ``cible``, en ne gardant que les plus précis (« Naissance » vers un Événement de sorte
    Naissance l'emporte sur « Événements » vers tout Événement). Liste vide : aucun ne correspond."""
    types, propres = _types(cx), _vers_propres(cx)
    codes = {d["code"]: t for t, d in types.items()}
    cible_type = cx.execute("SELECT type_id FROM objet WHERE id=?", (cible,)).fetchone()[0]
    sortes = {r[0] for r in cx.execute(
        "SELECT t.libelle FROM classement k JOIN terme t ON t.id = k.terme_id JOIN axe a ON a.id = t.axe_id "
        "WHERE k.objet_id = ? AND a.code = 'sorte'", (cible,))}
    meilleurs: dict[str, tuple] = {}
    for lien in liens:
        try:
            cle = lire_lien(cx, lien)
        except ErreurModele:
            continue
        vers, _ = _vers_effectif(types, propres, type_id, cle)
        precisions = [p for v in vers if (p := _precision(types, cible_type, sortes, v, codes)) is not None]
        if precisions:
            meilleurs[lien] = max(precisions)
    if not meilleurs:
        return []
    haut = max(meilleurs.values())
    return [lien for lien in liens if meilleurs.get(lien) == haut]


def deduire_vers(cx: sqlite3.Connection) -> dict[str, dict[str, list[dict]]]:
    """Cibles de départ déduites des fiches, pour les types racines : pour chaque lien que leurs fiches ont, les
    types racines des fiches visées (au moins 2 liens, ou le seul type visé) ; si 90 % des fiches visées d'un
    type ont la même sorte (autre que « Autre »), la cible précise cette sorte (« Naissance » → Événement
    (Naissance)). Les liens qui ont déjà des cibles posées ne changent pas. Renvoie {type: {lien: cibles}}."""
    types, propres, regles_posees = _types(cx), _vers_propres(cx), _regles_propres(cx)
    racine_de = {t: _ascendance(types, t)[-1] for t in types}
    sorte_de: dict[str, set[str]] = {}
    for o, s in cx.execute("SELECT k.objet_id, t.libelle FROM classement k JOIN terme t ON t.id = k.terme_id "
                           "JOIN axe a ON a.id = t.axe_id WHERE a.code = 'sorte'"):
        sorte_de.setdefault(o, set()).add(s)
    res: dict[str, dict[str, list[dict]]] = {}
    for tid, d in sorted(types.items(), key=lambda x: x[1]["code"]):
        if d["parent"]:
            continue
        famille = _descendance(types, tid)
        place = ",".join("?" * len(famille))
        vus: dict[tuple[str, str], dict[str, list[str]]] = {}  # (tr, sens) → {racine visée: [fiches visées]}
        for ici, autre, sens in (("source_id", "cible_id", "sortant"), ("cible_id", "source_id", "entrant")):
            for tr, sym, a, at in cx.execute(
                    f"SELECT r.type_relation_id, t.symetrique, x.id, x.type_id FROM relation r "
                    f"JOIN objet o ON o.id = r.{ici} JOIN objet x ON x.id = r.{autre} "
                    f"JOIN type_relation t ON t.id = r.type_relation_id WHERE o.type_id IN ({place}) "
                    f"AND o.supprime_le IS NULL AND x.supprime_le IS NULL AND t.calcul IS NULL", famille):
                vus.setdefault((tr, "sortant" if sym else sens), {}).setdefault(racine_de[at], []).append(a)
        regles = {}
        for (tr, sens), par_racine in vus.items():
            if (tr, sens) in propres.get(tid, {}):
                continue
            code = cx.execute("SELECT code FROM type_relation WHERE id=?", (tr,)).fetchone()[0]
            if _effective(types, regles_posees, tid, (tr, sens))[0] == "interdit":
                continue
            cibles = []
            for racine, fiches in sorted(par_racine.items(), key=lambda x: (-len(x[1]), types[x[0]]["code"])):
                if len(fiches) < 2 and len(par_racine) > 1:
                    continue  # un lien isolé vers un type inhabituel : sans doute une erreur, pas une règle
                compte: dict[str, int] = {}
                for f in fiches:
                    for s in sorte_de.get(f, ()):
                        compte[s] = compte.get(s, 0) + 1
                sorte = max(compte, key=compte.get) if compte else None
                x = {"type": types[racine]["code"]}
                if sorte and sorte != "Autre" and compte[sorte] >= SEUIL_SORTE * len(fiches):
                    x["sorte"] = sorte
                cibles.append(x)
            if cibles:
                regles[code_lien(code, sens)] = cibles
        if regles:
            res[d["code"]] = regles
    return res
