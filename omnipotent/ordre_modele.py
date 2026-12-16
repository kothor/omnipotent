"""Ordre des propriétés d'un modèle dans ses blocs (colonne ``type.ordre``, liste JSON de clés).

L'ordre se choisit en glissant une ligne dans son bloc, sur l'écran du modèle (une ligne verrouillée par la
famille aussi : elle ne change pas de bloc, mais elle change de place). Un sous-modèle prend l'ordre de son
parent tant qu'il n'a pas le sien. Une propriété que la liste ne nomme pas vient après les autres, dans l'ordre
par défaut de l'écran.
"""

import json
import sqlite3


class ErreurOrdre(ValueError):
    pass


def propre(cx: sqlite3.Connection, type_id: str) -> list[str] | None:
    """L'ordre posé sur ce modèle lui-même (None : il prend celui de son parent)."""
    r = cx.execute("SELECT ordre FROM type WHERE objet_id = ?", (type_id,)).fetchone()
    return json.loads(r[0]) if r and r[0] else None


def effectif(cx: sqlite3.Connection, type_id: str) -> tuple[list[str], str | None]:
    """(clés dans l'ordre, id du modèle qui le définit ; None : aucun ordre dans l'ascendance)."""
    vus, t = set(), type_id
    while t and t not in vus:
        vus.add(t)
        cles = propre(cx, t)
        if cles is not None:
            return cles, t
        r = cx.execute("SELECT parent_id FROM type WHERE objet_id = ?", (t,)).fetchone()
        t = r[0] if r else None
    return [], None


def du_modele(cx: sqlite3.Connection, type_id: str) -> dict:
    """Pour l'écran du modèle : {cles, propre, herite_de (code du modèle qui le définit, s'il est hérité)}."""
    cles, ou = effectif(cx, type_id)
    herite_de = None
    if ou and ou != type_id:
        herite_de = cx.execute("SELECT code FROM type WHERE objet_id = ?", (ou,)).fetchone()[0]
    return {"cles": cles, "propre": ou == type_id, "herite_de": herite_de}


def texte(cles: list[str] | None) -> str | None:
    """La valeur à écrire dans ``type.ordre`` (None : reprendre l'ordre du parent). Refuse un doublon."""
    if cles is None:
        return None
    if any(not isinstance(c, str) or not c.strip() for c in cles):
        raise ErreurOrdre("une propriété de l'ordre n'a pas de clé")
    doublons = sorted({c for c in cles if cles.count(c) > 1})
    if doublons:
        raise ErreurOrdre(f"« {doublons[0]} » est deux fois dans l'ordre")
    return json.dumps(list(cles), ensure_ascii=False)
