"""Liens calculés : comme un « rollup » de Notion, les cibles d'un lien se déduisent d'autres liens.

Le catalogue des types de lien dit, pour un lien calculé, le chemin à suivre (colonne ``calcul``) :
« Lieu de mort » = ["Personnages:Mort", "Histoire:Géographie"], c'est-à-dire les lieux de l'événement
de mort. Rien n'est propre à un lien : tout lien peut être déclaré calculé (CONFIG["liens_calcules"]
de l'importeur, posé par ``organiser``).

Les liens calculés restent rangés comme les autres (fichiers, listes, filtres, encarts les lisent
sans rien savoir du calcul) ; ils sont tenus à jour à chaque modification d'un lien du chemin, ou
quand une fiche du chemin passe à la corbeille ou en revient. On ne les saisit pas à la main.
Une fiche à la corbeille n'est plus une étape du chemin (comme dans Notion) ; une cible à la corbeille
reste liée, masquée comme tout lien vers la corbeille, et revient si on la restaure.
"""

import json
import sqlite3


def chemins(cx: sqlite3.Connection) -> dict[str, list[str]]:
    """{id du type de lien calculé: [ids des types de lien du chemin]} (chemins aux liens inconnus ignorés)."""
    ids = dict(cx.execute("SELECT code, id FROM type_relation"))
    res = {}
    for tr, texte in cx.execute("SELECT id, calcul FROM type_relation WHERE calcul IS NOT NULL"):
        codes = json.loads(texte)
        if codes and all(c in ids for c in codes):
            res[tr] = [ids[c] for c in codes]
    return res


def _vivants(cx: sqlite3.Connection, ids: set[str]) -> set[str]:
    if not ids:
        return set()
    marques = ",".join("?" * len(ids))
    return {r[0] for r in cx.execute(f"SELECT id FROM objet WHERE id IN ({marques}) AND supprime_le IS NULL",
                                     list(ids))}


def cibles(cx: sqlite3.Connection, source: str, chemin: list[str]) -> set[str]:
    """Où mène le chemin depuis ``source`` (les étapes intermédiaires à la corbeille ne comptent pas)."""
    courant = {source}
    for k, tr in enumerate(chemin):
        if k:
            courant = _vivants(cx, courant)
        suivant = set()
        for o in courant:
            suivant |= {r[0] for r in cx.execute(
                "SELECT cible_id FROM relation WHERE type_relation_id=? AND source_id=?", (tr, o))}
        courant = suivant
    return courant


def _amont(cx: sqlite3.Connection, depart: set[str], etapes: list[str]) -> set[str]:
    """Les fiches d'où l'on arrive à ``depart`` en suivant ``etapes`` (remontée, de la dernière à la première)."""
    courant = set(depart)
    for tr in reversed(etapes):
        precedent = set()
        for o in courant:
            precedent |= {r[0] for r in cx.execute(
                "SELECT source_id FROM relation WHERE type_relation_id=? AND cible_id=?", (tr, o))}
        courant = precedent
    return courant


def concernes(cx: sqlite3.Connection, objet: str, type_relation: str | None = None) -> dict[str, set[str]]:
    """Les fiches dont un lien calculé peut changer quand ``objet`` change.

    ``type_relation`` donné : un lien de ce type, partant d'``objet``, a été ajouté ou retiré. Sinon :
    ``objet`` est passé à la corbeille ou en est revenu (il peut être une étape de n'importe quel chemin).
    Renvoie {id du lien calculé: {fiches à recalculer}}.
    """
    res: dict[str, set[str]] = {}
    for calcule, chemin in chemins(cx).items():
        a_refaire: set[str] = set()
        for k, tr in enumerate(chemin):
            if type_relation is None and k > 0:
                a_refaire |= _amont(cx, {objet}, chemin[:k])  # ``objet`` est l'étape k du chemin
            elif tr == type_relation:
                a_refaire |= _amont(cx, {objet}, chemin[:k])  # le lien changé est l'étape k
        if a_refaire:
            res[calcule] = a_refaire
    return res


def ecart(cx: sqlite3.Connection, source: str, calcule: str, chemin: list[str]) -> tuple[set[str], set[str]]:
    """(cibles à ajouter, cibles à retirer) pour que le lien calculé de ``source`` soit juste."""
    voulues = cibles(cx, source, chemin)
    actuelles = {r[0] for r in cx.execute("SELECT cible_id FROM relation WHERE type_relation_id=? AND source_id=?",
                                          (calcule, source))}
    return voulues - actuelles, actuelles - voulues


def appliquer(cx: sqlite3.Connection, source: str, calcule: str, ajouts: set[str], retraits: set[str]) -> None:
    for c in sorted(retraits):
        for (rid,) in cx.execute("SELECT id FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                                 (calcule, source, c)).fetchall():
            cx.execute("DELETE FROM citation WHERE cible_table='relation' AND cible_id=?", (str(rid),))
            cx.execute("DELETE FROM relation WHERE id=?", (rid,))
    ordre = cx.execute("SELECT coalesce(max(ordre), -1) + 1 FROM relation WHERE source_id=? AND type_relation_id=?",
                       (source, calcule)).fetchone()[0]
    for i, c in enumerate(sorted(ajouts)):
        cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id, ordre) VALUES (?,?,?,?)",
                   (calcule, source, c, ordre + i))
