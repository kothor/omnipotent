"""Recouper les sources (Kothor, 22/12) : des sources qui ont l'air indépendantes peuvent servir les mêmes intérêts.
D'où parle une source : les fiches vers lesquelles elle pointe (toute propriété « fiches » du modèle Source :
auteurs, propriétaire, financeur… ; rien n'est codé en dur, chacun crée les propriétés qu'il veut) et, de proche en
proche, leurs éléments parents (liens au rôle « parent »). Une source qui pointe vers une autre source (elle la
reprend) parle aussi d'où parle celle-ci : la reprise et l'original sont un seul camp. Deux sources sont du même camp si elles remontent à une
même fiche ; une source qui ne pointe vers rien forme son propre camp (« non située »). Une valeur est recoupée
quand des sources de camps différents la donnent ; la valeur retenue d'office est celle qui a le plus de camps."""

from __future__ import annotations

import sqlite3

LIENS = ("SELECT r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
         "JOIN objet o ON o.id = r.cible_id WHERE r.source_id = ? AND t.calcul IS NULL AND o.supprime_le IS NULL")


MEME_MODELE = """
WITH RECURSIVE m(objet, type) AS (
    SELECT o.id, o.type_id FROM objet o WHERE o.id IN (?, ?)
    UNION SELECT m.objet, t.parent_id FROM m JOIN type t ON t.objet_id = m.type WHERE t.parent_id IS NOT NULL)
SELECT count(DISTINCT m.type) FROM m JOIN type t ON t.objet_id = m.type WHERE t.parent_id IS NULL"""


def ancrages(cx: sqlite3.Connection, source: str) -> frozenset[str]:
    """Les fiches d'où parle la source : celles qu'elle désigne, puis leurs éléments parents, de proche en proche. Si
    elle désigne une autre source (même modèle racine), on suit aussi tout ce que celle-ci désigne."""
    vues = {r[0] for r in cx.execute(LIENS, (source,))}
    a_voir = list(vues)
    while a_voir:
        fiche = a_voir.pop()
        est_source = cx.execute(MEME_MODELE, (source, fiche)).fetchone()[0] == 1
        for (suivante,) in cx.execute(LIENS + ("" if est_source else " AND t.role_temps = 'parent'"), (fiche,)):
            if suivante not in vues and suivante != source:
                vues.add(suivante)
                a_voir.append(suivante)
    return frozenset(vues)


def situee(cx: sqlite3.Connection, source: str) -> list[dict]:
    """Les fiches que la source désigne directement (auteurs, liée à…), à afficher à côté d'elle : « camp : … »."""
    from omnipotent.edition.commun import nom_principal
    return [{"id": i, "nom": nom_principal(cx, i)} for i in dict.fromkeys(r[0] for r in cx.execute(LIENS, (source,)))]


def camps(cx: sqlite3.Connection, sources: list[str], _cache: dict | None = None) -> list[list[str]]:
    """Les sources regroupées par camp : deux sources qui remontent à une même fiche (directement ou par d'autres
    sources), ou dont l'une reprend l'autre, sont du même camp ; une source qui ne pointe vers rien est seule dans le sien. Ordre : celui des
    sources."""
    cache = {} if _cache is None else _cache
    uniques = list(dict.fromkeys(sources))
    for s in uniques:
        if s not in cache:
            cache[s] = ancrages(cx, s)
    groupes: list[tuple[set[str], list[str]]] = []
    for s in uniques:
        fiches, membres = {s, *cache[s]}, [s]  # elle-même : celles qui la reprennent sont de son camp
        for g in [g for g in groupes if g[0] & fiches]:
            groupes.remove(g)
            fiches |= g[0]
            membres = g[1] + membres
        groupes.append((fiches, membres))
    ordre = {s: i for i, s in enumerate(uniques)}
    return sorted((sorted(m, key=ordre.get) for _, m in groupes), key=lambda m: ordre[m[0]])


def nombre_de_camps(cx: sqlite3.Connection, sources: list[str], _cache: dict | None = None) -> int:
    return len(camps(cx, sources, _cache)) if sources else 0


def appuis(citations_valeur: list[tuple]) -> dict[str | None, list[str]]:
    """Les sources de chaque valeur d'une propriété, d'après ses citations (source_id, valeur citée, rôle) : la
    valeur retenue (clé ``None``) a les citations sans autre valeur, sauf celles qui la contredisent sans en donner
    une autre ; chaque autre valeur (texte, sans tenir compte des majuscules) a les citations qui la donnent."""
    res: dict[str | None, list[str]] = {None: []}
    for source, valeur, role in citations_valeur:
        if valeur:
            res.setdefault(valeur.strip().casefold(), []).append(source)
        elif role != "contredit":
            res[None].append(source)
    return res


def recoupements(cx: sqlite3.Connection, citations_proprietes: list[dict]) -> list[dict]:
    """Pour chaque propriété citée de la fiche (sur, valeur) : le nombre de sources qui appuient la valeur retenue,
    de camps, et de sources non situées (qui ne pointent vers aucune fiche)."""
    cache: dict = {}
    par_propriete: dict[tuple, list[str]] = {}
    for c in citations_proprietes:
        cle = (c["sur"], c["valeur"])
        par_propriete.setdefault(cle, [])
        if not c.get("valeur_citee") and c.get("role") != "contredit":
            par_propriete[cle].append(c["source_id"])
    res = []
    for (sur, valeur), sources in par_propriete.items():
        n = nombre_de_camps(cx, sources, cache)
        res.append({"sur": sur, "valeur": valeur, "sources": len(set(sources)), "camps": n,
                    "non_situees": sum(1 for s in set(sources) if not cache[s])})
    return res


def camps_des_desaccords(cx: sqlite3.Connection, desaccords: list[dict], citations_proprietes: list[dict]) -> None:
    """Ajoute à chaque désaccord le nombre de camps de la valeur retenue (« camps ») et de chaque autre valeur."""
    cache: dict = {}
    for d in desaccords:
        lignes = [c for c in citations_proprietes if c["sur"] == d["sur"] and c["valeur"] == d["retenue"]]
        a = appuis([(c["source_id"], c.get("valeur_citee"), c.get("role")) for c in lignes])
        d["camps"] = nombre_de_camps(cx, a[None], cache)
        for autre in d["autres"]:
            autre["camps"] = nombre_de_camps(cx, a.get(autre["valeur"].strip().casefold(), []), cache)
