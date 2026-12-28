"""Outils communs de lecture et d'édition : erreur, références (nom ou id → fiche), types, constantes."""

import re
import sqlite3
import unicodedata
import uuid

ESPACE = uuid.UUID("6f6d6e69-706f-7465-6e74-2d6e6f74696f")  # le même que l'import (sources par URL)


MAINTENANT = "strftime('%Y-%m-%dT%H:%M:%SZ','now')"


INCHANGE = object()  # ``enregistrer_modele`` : partie à laisser telle quelle


class ErreurEdition(Exception):
    """Demande impossible : référence inconnue ou ambiguë, valeur illisible…"""

# -- lecture ----------------------------------------------------------------------------------------

def nom_principal(cx: sqlite3.Connection, o: str) -> str:
    r = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id", (o,)).fetchone()
    return r[0] if r else o


def resoudre(cx: sqlite3.Connection, ref: str) -> str:
    """Identifiant d'un objet à partir de son identifiant, de son identifiant Notion ou de son nom exact."""
    ref = ref.strip()
    if cx.execute("SELECT 1 FROM objet WHERE id=?", (ref,)).fetchone():
        return ref
    hexa = ref.replace("-", "").lower()
    if re.fullmatch(r"[0-9a-f]{32}", hexa):
        r = cx.execute("SELECT id FROM objet WHERE notion_id=?", (hexa,)).fetchone()
        if r:
            return r[0]
    ids = [r[0] for r in cx.execute("SELECT DISTINCT objet_id FROM nom WHERE texte = ? COLLATE NOCASE", (ref,))]
    if len(ids) == 1:
        return ids[0]
    if not ids:
        raise ErreurEdition(f"aucun objet « {ref} » (chercher d'abord avec « chercher »)")
    def indices(i: str) -> str:  # quelques classements, pour reconnaître le bon (univers…)
        termes = [r[0] for r in cx.execute("SELECT DISTINCT t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id "
                                           "WHERE c.objet_id=? ORDER BY t.libelle LIMIT 4", (i,))]
        return f" — {', '.join(termes)}" if termes else ""
    choix = "\n".join(f"  {i}  [{type_de(cx, i)}] {nom_principal(cx, i)}{indices(i)}" for i in ids[:20])
    raise ErreurEdition(f"« {ref} » désigne {len(ids)} objets, préciser l'identifiant :\n{choix}")


def type_de(cx: sqlite3.Connection, o: str) -> str:
    r = cx.execute("SELECT t.code FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE o.id=?", (o,)).fetchone()
    return r[0] if r else "?"


def resoudre_type(cx: sqlite3.Connection, code: str) -> str:
    r = cx.execute("SELECT objet_id FROM type WHERE code = ? COLLATE NOCASE", (code.strip(),)).fetchone()
    if not r:
        raise ErreurEdition(f"type inconnu : « {code} » (liste : « types »)")
    return r[0]


def ascendance(cx: sqlite3.Connection, type_id: str) -> list[str]:
    """Le type, puis ses parents jusqu'à la racine."""
    chaine = []
    while type_id and type_id not in chaine:
        chaine.append(type_id)
        r = cx.execute("SELECT parent_id FROM type WHERE objet_id=?", (type_id,)).fetchone()
        type_id = r[0] if r else None
    return chaine


def _sous_types(cx: sqlite3.Connection, type_id: str) -> list[str]:
    return [r[0] for r in cx.execute(
        "WITH RECURSIVE t(id) AS (SELECT ? UNION SELECT type.objet_id FROM type JOIN t ON type.parent_id = t.id) "
        "SELECT id FROM t", (type_id,))]


SANS_UNIVERS = "(sans univers)"


NATURES_CHAMP = ("texte", "nombre", "date", "booléen", "choix")


# statut canonique d'une fiche : réel (arrivé dans notre monde), canon (inventé, vrai dans son univers),
# hypothèse (canon incertain), prédiction
STATUTS = ("réel", "canon", "hypothèse", "prédiction")


ETATS = ("brouillon", "à relire", "validée")
# nom de l'onglet de chaque état dans les listes ; les onglets suivent ETATS, du plus avancé au moins avancé
# (un état ajouté à ETATS sans nom ici a un onglet à son propre nom)
NOMS_ONGLETS_ETATS = {"brouillon": "Brouillons", "à relire": "À relire", "validée": "Validées"}


def onglets_etats() -> list[dict]:
    """Les onglets d'état des listes, dans l'ordre (le premier est celui de départ)."""
    return [{"etat": e, "libelle": NOMS_ONGLETS_ETATS.get(e, e[:1].upper() + e[1:])} for e in reversed(ETATS)]


NATURE_BOOLEEN = "booléen"  # case à cocher : valeur « oui », ou pas de valeur


# rôles temporels d'un type de lien (colonne type_relation.role_temps, voir migrations/0005_role_temps.sql) ;
# « precedent » et « interlude » tracent la lignée d'une fiche sur la frise, « periode » ses périodes,
# « etape » les fiches qui se succèdent dans une autre (les régimes d'une entité), « statut » les états datés d'une fiche
# (voir edition/frise.py)
ROLES_TEMPS = ("debut", "fin", "lieu", "lieu-debut", "lieu-fin", "precedent", "interlude", "periode", "parent",
              "etape", "statut")


def regroupe(cx: sqlite3.Connection, type_id: str) -> bool:
    """Un modèle qui ne fait que regrouper (« Entité », au-dessus de Faction, Personnage, Lieu…), réglé ainsi
    (``modele M --regroupe oui``, colonne ``type.regroupe``) : ce n'est pas lui qui dit ce qu'est une fiche, mais
    sa branche."""
    r = cx.execute("SELECT regroupe FROM type WHERE objet_id = ?", (type_id,)).fetchone()
    return bool(r and r[0])


def branche(cx: sqlite3.Connection, type_id: str) -> str:
    """Ce qu'est une fiche de ce type, au plus large : le modèle racine (Événement pour une Naissance), ou, sous
    une racine qui ne fait que regrouper (Entité), le modèle juste en dessous (Faction pour un Parti)."""
    chaine = ascendance(cx, type_id)
    if len(chaine) >= 2 and regroupe(cx, chaine[-1]):
        return chaine[-2]
    return chaine[-1] if chaine else type_id


def _code_racine(cx: sqlite3.Connection, code: str) -> str:
    r = cx.execute("SELECT objet_id FROM type WHERE code=?", (code,)).fetchone()
    if not r:
        return code
    return cx.execute("SELECT code FROM type WHERE objet_id=?", (branche(cx, r[0]),)).fetchone()[0]


def _sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte.casefold())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _type_existe(cx: sqlite3.Connection, code: str) -> bool:
    return cx.execute("SELECT 1 FROM type WHERE code = ? COLLATE NOCASE", (code,)).fetchone() is not None


INVERSE = "~"  # devant un code de type de relation : le lien est pris dans l'autre sens (la fiche est la cible)


def _nom_ou_id(cx: sqlite3.Connection, o: str) -> str:
    r = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id LIMIT 1", (o,)).fetchone()
    return r[0] if r else o


def _nombre(texte: str) -> float | None:
    t = texte.strip().replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return float(t) if re.fullmatch(r"-?\d+(\.\d+)?", t) else None
    except ValueError:
        return None
