"""Famille d'un modèle : la seule chose qu'un modèle a de codé en dur.

Le code ne connaît pas les modèles par leur nom (« Événement », « Guerre »…) : il regarde leur famille.

- **Événement** (``evenement``) : la fiche a une date (champ « début »), exacte ou imprécise. Elle ne dure que
  cette date (``divergence`` : un événement d'avant la divergence n'existe plus après).
- **Entité** (``entite``) : la fiche a un début et une fin (dates, ou événements de début et de fin : une
  guerre, une faction, une période…). Sans fin, elle dure toujours.
- **Article** (``article``) : aucune date (un concept, une culture…). C'est la famille par défaut.

La famille se pose sur un modèle racine ; ses sous-modèles en héritent, et on n'hérite qu'au sein de sa
famille : ranger un modèle sous un modèle d'une autre famille change sa famille (``--famille``, voulu
explicitement). Le reste (« Histoire », sortes…) n'est pas codé en dur : ce sont des réglages des modèles.
"""

import sqlite3
import unicodedata

EVENEMENT, ENTITE, ARTICLE = "evenement", "entite", "article"
LIBELLES = {EVENEMENT: "Événement", ENTITE: "Entité", ARTICLE: "Article"}
PAR_DEFAUT = ARTICLE


class ErreurFamille(ValueError):
    pass


def _simple(texte: str) -> str:
    t = unicodedata.normalize("NFD", (texte or "").strip().casefold())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def lire(texte: str) -> str:
    """« Entité », « entite », « événement »… → code de la famille ; sinon ErreurFamille."""
    voulu = _simple(texte)
    for code, libelle in LIBELLES.items():
        if voulu in (code, _simple(libelle)):
            return code
    raise ErreurFamille(f"famille inconnue : « {texte} » (au choix : "
                        + ", ".join(LIBELLES.values()) + ")")


def _arbre(cx: sqlite3.Connection) -> dict[str, tuple[str | None, str | None]]:
    """{id du type: (parent, famille posée)}."""
    return {r[0]: (r[1], r[2]) for r in cx.execute("SELECT objet_id, parent_id, famille FROM type")}


def _de(arbre: dict, tid: str) -> str:
    vus = set()
    while tid in arbre and tid not in vus:
        vus.add(tid)
        parent, famille = arbre[tid]
        if famille:
            return famille
        tid = parent
    return PAR_DEFAUT


def famille(cx: sqlite3.Connection, type_id: str) -> str:
    """Famille du modèle : la sienne, sinon celle du plus proche parent qui en a une, sinon Article."""
    return _de(_arbre(cx), type_id)


def toutes(cx: sqlite3.Connection) -> dict[str, str]:
    """{id du type: famille} pour tous les modèles."""
    arbre = _arbre(cx)
    return {t: _de(arbre, t) for t in arbre}


def modeles_de(cx: sqlite3.Connection, code: str) -> set[str]:
    """Les modèles (ids) de la famille ``code``."""
    return {t for t, f in toutes(cx).items() if f == code}


def ponctuels(cx: sqlite3.Connection) -> set[str]:
    """Les modèles dont les fiches ne durent que leur date : la famille Événement."""
    return modeles_de(cx, EVENEMENT)
