"""Conversion des liens en propriétés (PR 6 du chantier « tout devient propriété », Kothor 20/12) : lectures.

Comme dans Notion, chaque modèle a sa liste de propriétés ; un lien que des fiches utilisent sans qu'il soit
déclaré (ligne « déduite des fiches ») devient une propriété déclarée. L'écriture est dans
``Edition.convertir_liens`` (omnipotent/edition/ecrire_conversion.py) ; ici, rien n'est écrit :

- ``parts`` : les liens d'un type, rangés par racine (Événement, Entité, Ticket…) de la fiche qui les porte ; un
  type utilisé sous plusieurs racines est coupé en un type par racine (``a_couper``), celle qui en a le plus garde
  le type d'origine ;
- ``usages`` : pour chaque propriété de lien (type, sens), les modèles des fiches qui l'ont ;
- ``plus_petit_ancetre`` : le modèle le plus général qui couvre ces modèles, dans leur racine : c'est là que la
  propriété est déclarée (« 0 ou plus »).
"""

import sqlite3

from omnipotent import modeles


def racine(types: dict, tid: str) -> str:
    return modeles._ascendance(types, tid)[-1]


def plus_petit_ancetre(types: dict, ids) -> str | None:
    """Le modèle le plus bas qui est l'ancêtre (ou le modèle lui-même) de tous ceux de ``ids``."""
    ids = list(ids)
    if not ids:
        return None
    commun = modeles._ascendance(types, ids[0])
    for t in ids[1:]:
        haut = set(modeles._ascendance(types, t))
        commun = [x for x in commun if x in haut]
    return commun[0] if commun else None


def sommets(types: dict, regroupent: set[str], ids) -> list[str]:
    """Où déclarer une propriété qu'ont les fiches des modèles ``ids`` (une même racine) : leur plus petit ancêtre,
    sauf un modèle qui ne fait que regrouper (Entité) : comme un dossier de bases Notion, chaque branche dessous a
    alors la sienne (Faction, Lieu, Événement prolongé…), au plus petit ancêtre de ses modèles."""
    haut = plus_petit_ancetre(types, ids)
    if haut is None or haut not in regroupent or haut in ids:
        return [haut] if haut else []
    branches: dict[str, list[str]] = {}
    for t in ids:
        chemin = modeles._ascendance(types, t)
        branches.setdefault(chemin[chemin.index(haut) - 1], []).append(t)
    return [x for b in sorted(branches) for x in sommets(types, regroupent, branches[b])]


def regroupent(cx: sqlite3.Connection) -> set[str]:
    return {r[0] for r in cx.execute("SELECT objet_id FROM type WHERE regroupe = 1")}


def interdit_par_famille(cx: sqlite3.Connection, tid: str, k: tuple[str, str], memo: dict) -> bool:
    """La famille du modèle interdit cette propriété (un Événement n'a pas d'événement de début ni de fin)."""
    if tid not in memo:
        memo[tid] = modeles.verrouillees(cx, tid)[1]
    return memo[tid].get(k) == "interdit"


def _types_relation(cx: sqlite3.Connection) -> dict[str, dict]:
    return {r[0]: {"code": r[1], "libelle": r[2], "symetrique": bool(r[3]), "sans_reciproque": bool(r[4]),
                   "calcul": r[5]}
            for r in cx.execute("SELECT id, code, libelle, symetrique, sans_reciproque, calcul FROM type_relation")}


def parts(cx: sqlite3.Connection) -> dict[str, list[dict]]:
    """{type de relation : ses parts, la plus grande d'abord}. Une part : les liens dont la fiche qui les porte est
    sous une même racine (lien symétrique : les racines que ses liens relient forment une seule part).
    {« racine », « relations » (ids), « fiches » (celles qui portent ces liens, corbeille comprise), « n »}.
    Les liens calculés (Lieu de naissance…) ne sont pas comptés : ils suivent les liens dont ils découlent."""
    types = modeles._types(cx)
    trs = _types_relation(cx)
    de = dict(cx.execute("SELECT id, type_id FROM objet WHERE type_id IS NOT NULL"))
    rac = {t: racine(types, t) for t in types}
    liens = [(rid, tr, s, c, rac[de[s]], rac.get(de.get(c)))
             for rid, tr, s, c in cx.execute("SELECT id, type_relation_id, source_id, cible_id FROM relation")
             if tr in trs and not trs[tr]["calcul"] and s in de]
    chefs: dict[tuple[str, str], str] = {}  # lien symétrique : racines reliées entre elles

    def chef(tr: str, x: str) -> str:
        while chefs.setdefault((tr, x), x) != x:
            x = chefs[(tr, x)]
        return x
    for _rid, tr, _s, _c, rs, rc in liens:
        if trs[tr]["symetrique"] and rc is not None:
            a, b = chef(tr, rs), chef(tr, rc)
            if a != b:
                chefs[(tr, b)] = a
    groupes: dict[str, dict[str, dict]] = {}
    for rid, tr, s, c, rs, _rc in liens:
        sym = trs[tr]["symetrique"]
        g = groupes.setdefault(tr, {}).setdefault(chef(tr, rs) if sym else rs, {"relations": [], "fiches": set()})
        g["relations"].append(rid)
        g["fiches"] |= {s, c} if sym else {s}
    res: dict[str, list[dict]] = {}
    for tr, gs in groupes.items():
        liste = [{"racine": x, "relations": g["relations"], "fiches": g["fiches"], "n": len(g["relations"])}
                 for x, g in gs.items()]
        res[tr] = sorted(liste, key=lambda p: (-p["n"], p["racine"]))
    return res


def a_couper(cx: sqlite3.Connection) -> dict[str, list[dict]]:
    """{type de relation : les parts qui prennent un type à elles}. La plus grande part que sa famille permet garde
    le type d'origine ; une part que sa famille interdit (un Événement qui a un lien « Début ») n'est pas coupée :
    ses liens restent tels quels (à corriger à part)."""
    memo: dict = {}
    res = {}
    for tr, ps in parts(cx).items():
        permises = [p for p in ps if not interdit_par_famille(cx, p["racine"], (tr, "sortant"), memo)]
        if len(permises) > 1:
            res[tr] = permises[1:]
    return res


def usages(cx: sqlite3.Connection) -> dict[tuple[str, str], dict[str, int]]:
    """{(type de relation, sens) : {modèle : nombre de fiches (pas à la corbeille) qui ont ce lien}}. Un lien
    symétrique compte des deux côtés, en « sortant » ; un lien sans réciproque n'a pas de côté « entrant ». Un lien
    calculé (Lieu de naissance) compte aussi : il devient une propriété calculée déclarée (Kothor, 20/12)."""
    trs = _types_relation(cx)
    de = dict(cx.execute("SELECT id, type_id FROM objet WHERE type_id IS NOT NULL AND supprime_le IS NULL"))
    fiches: dict[tuple[str, str], dict[str, set]] = {}
    for tr, s, c in cx.execute("SELECT type_relation_id, source_id, cible_id FROM relation"):
        if tr not in trs or s not in de or c not in de:  # liens calculés compris (Lieu de naissance, PR 8)
            continue
        fiches.setdefault((tr, "sortant"), {}).setdefault(de[s], set()).add(s)
        if trs[tr]["symetrique"]:
            fiches[(tr, "sortant")].setdefault(de[c], set()).add(c)
        elif not trs[tr]["sans_reciproque"]:
            fiches.setdefault((tr, "entrant"), {}).setdefault(de[c], set()).add(c)
    return {k: {t: len(v) for t, v in par.items()} for k, par in fiches.items()}


def autre_cote(cx: sqlite3.Connection, k: tuple[str, str], ici: list[str]) -> dict[str, int]:
    """Les modèles des fiches à l'autre bout des liens que portent les fiches des modèles ``ici`` (cible d'un lien
    sortant, source d'un lien entrant ; l'autre bout pour un symétrique), avec leur nombre de fiches : ce que la
    propriété vise."""
    tr, sens = k
    sym = cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (tr,)).fetchone()[0]
    paires = [("source_id", "cible_id"), ("cible_id", "source_id")] if sym else \
        [("source_id", "cible_id") if sens == "sortant" else ("cible_id", "source_id")]
    place = ",".join("?" * len(ici))
    res: dict[str, int] = {}
    for moi, autre in paires:
        for t, n in cx.execute(
                f"SELECT o.type_id, count(DISTINCT o.id) FROM relation r JOIN objet o ON o.id = r.{autre} "
                f"JOIN objet m ON m.id = r.{moi} WHERE r.type_relation_id = ? AND o.supprime_le IS NULL "
                f"AND m.supprime_le IS NULL AND o.type_id IS NOT NULL AND m.type_id IN ({place}) GROUP BY 1",
                (tr, *ici)):
            res[t] = res.get(t, 0) + n
    return res
