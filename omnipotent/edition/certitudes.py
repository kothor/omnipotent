"""Lecture des certitudes d'un sujet : la liste réglable et les sujets qui les portent."""

import sqlite3

from omnipotent import sujets
from omnipotent.edition.commun import _sans_accents


def lister_certitudes(cx: sqlite3.Connection) -> list[dict]:
    """Les certitudes, de la plus sûre à la moins sûre."""
    return [dict(r) for r in cx.execute("SELECT nom, ordre, definition FROM certitude ORDER BY ordre, nom")]


def trouver_certitude(cx: sqlite3.Connection, nom: str) -> str | None:
    """Le nom exact d'une certitude (accents et majuscules indifférents)."""
    return next((c["nom"] for c in lister_certitudes(cx) if _sans_accents(c["nom"]) == _sans_accents(nom.strip())), None)


def introductions(cx: sqlite3.Connection, ids: list[str]) -> dict[str, str]:
    """{fiche: son introduction en texte simple}, pour les fiches qui en ont une."""
    notes = cx.execute(f"SELECT objet_id, markdown FROM note WHERE objet_id IN ({','.join('?' * len(ids))})", list(ids))
    return {o: texte for o, note in notes if (texte := sujets.introduction_nue(note))}


def sujets_par_certitude(cx: sqlite3.Connection) -> dict[str, list[str]]:
    """{certitude écrite dans une note: fiches (hors corbeille), une fois par sujet}."""
    res: dict[str, list[str]] = {}
    for o, note in cx.execute("SELECT n.objet_id, n.markdown FROM note n JOIN objet o ON o.id = n.objet_id "
                              "WHERE o.supprime_le IS NULL AND n.markdown LIKE ? ORDER BY n.objet_id",
                              (f"%{sujets.CERTITUDE}%:%",)).fetchall():
        for s in sujets.decouper(note)["sujets"]:
            if s["certitude"]:
                res.setdefault(s["certitude"], []).append(o)
    return res
