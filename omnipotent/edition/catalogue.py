"""Lecture des catalogues : types, champs, types de relation, termes."""

import json
import sqlite3

from omnipotent import modeles
from omnipotent.edition.commun import (
    INVERSE,
    _sous_types,
    ascendance,
    branche,
    nom_principal,
    resoudre,
    resoudre_type,
)
from omnipotent.edition.univers import (
    condition_univers,
)


def libelles_types(cx: sqlite3.Connection) -> dict[str, str]:
    """{code du type: nom affiché} : le nom de la fiche du type (« Modifier » sur la fiche du type le change),
    sinon le code."""
    res = {}
    for code, nom in cx.execute("SELECT t.code, (SELECT texte FROM nom WHERE objet_id = t.objet_id "
                                "ORDER BY sorte != 'principal', id LIMIT 1) FROM type t"):
        res[code] = nom or code
    return res


def libelle_famille(cx: sqlite3.Connection, type_id: str) -> str:
    """Nom affiché du type d'une fiche, avec sa famille : « Histoire · ponctuel » pour un Événement ponctuel,
    « Histoire » pour un Événement, « Personnage » pour un Personnage."""
    libelles = libelles_types(cx)
    chaine = ascendance(cx, type_id)
    chaine = chaine[:chaine.index(branche(cx, type_id)) + 1] if chaine else chaine  # sans la racine qui regroupe
    codes = [r[0] for t in chaine for r in cx.execute("SELECT code FROM type WHERE objet_id=?", (t,))]
    if not codes:
        return ""
    racine, code = libelles.get(codes[-1], codes[-1]), codes[0]
    if len(codes) == 1:
        return racine
    precis = libelles.get(code, code)
    if precis.startswith(codes[-1] + " "):  # « Événement ponctuel » → « ponctuel »
        precis = precis[len(codes[-1]) + 1:]
    return f"{racine} · {precis}"


def lister_types(cx: sqlite3.Connection, univers: str | None = None) -> list[dict]:
    cond, p = condition_univers(cx, univers)
    comptes = dict(cx.execute(f"SELECT type_id, count(*) FROM objet o WHERE supprime_le IS NULL AND {cond} "
                              "GROUP BY type_id", p).fetchall())
    libelles = libelles_types(cx)
    from omnipotent.notion.importer import CONFIG
    speciaux = {code: i for i, code in enumerate(CONFIG.get("types_speciaux", []))}
    caches = set(CONFIG.get("types_caches", []))
    # « special » : rang de l'élément spécial (modèle racine seulement ; ses sous-modèles le suivent), sinon None ;
    # « cache » : modèle qu'aucun écran ne montre
    from omnipotent.familles import toutes
    familles = toutes(cx)
    types = [{"code": r[0], "libelle": libelles.get(r[0], r[0]), "parent": r[1], "objets": comptes.get(r[2], 0),
              "special": speciaux.get(r[0]) if r[1] is None else None, "cache": r[0] in caches,
              "famille": familles.get(r[2])}
             for r in cx.execute("SELECT t.code, p.code, t.objet_id FROM type t LEFT JOIN type p "
                                 "ON p.objet_id = t.parent_id")]
    return sorted(types, key=lambda t: t["libelle"].casefold())  # dans l'ordre des noms affichés


def lister_champs(cx: sqlite3.Connection, type_code: str) -> list[dict]:
    chaine = ascendance(cx, resoudre_type(cx, type_code))
    return [{"code": r[0], "nature": r[1], "type": r[2], "libelle": r[3], "options": json.loads(r[4] or "[]"),
             "multiple": bool(r[5])} for r in cx.execute(
        f"SELECT c.code, c.nature, t.code, c.libelle, c.options, c.multiple FROM champ c JOIN type t ON t.objet_id = c.type_id "
        f"WHERE c.objet_id IS NULL AND c.type_id IN ({','.join('?' * len(chaine))}) ORDER BY c.code", chaine)]


def lister_types_relation(cx: sqlite3.Connection, pour: str | None = None, entrants: bool = False) -> list[dict]:
    """Types de relation, avec le nombre d'usages ; ``pour`` = un objet : ceux que son type utilise déjà.

    Avec ``pour``, chaque type de relation dit aussi vers quels types de fiches il mène déjà (« cibles » :
    types racines, du plus fréquent au moins fréquent, avec leur nombre). L'interface s'en sert pour
    restreindre les fiches proposées quand on choisit un type de lien, et pour deviner le type de lien
    quand on choisit d'abord la fiche.

    ``entrants`` (avec ``pour``) : ajoute les liens que les autres fiches font d'habitude vers ce type de fiche,
    pris dans l'autre sens (code précédé de « ~ », libellé = libellé inverse ; ex. sur une faction,
    « Événements » = ~Histoire:Factions (événements)). Les ajouter depuis cette fiche crée le lien de l'autre
    fiche vers elle.
    """
    if pour:  # compter d'abord les liens des objets de ce type (index), puis nommer les types de relation
        type_id = cx.execute("SELECT type_id FROM objet WHERE id=?", (resoudre(cx, pour),)).fetchone()[0]
        types = _sous_types(cx, branche(cx, type_id))  # toute la branche du type (Faction et ses sous-modèles)
        sql = ("SELECT t.code, t.libelle, t.libelle_inverse, t.symetrique, u.n, t.calcul FROM "
               "(SELECT r.type_relation_id, count(*) AS n FROM objet s JOIN relation r ON r.source_id = s.id "
               f" WHERE s.type_id IN ({','.join('?' * len(types))}) GROUP BY r.type_relation_id) u "
               "JOIN type_relation t ON t.id = u.type_relation_id ORDER BY t.code")
        params: list = types
    else:
        sql = ("SELECT t.code, t.libelle, t.libelle_inverse, t.symetrique, count(r.id), t.calcul FROM type_relation t "
               "LEFT JOIN relation r ON r.type_relation_id = t.id GROUP BY t.id ORDER BY t.code")
        params = []
    # « calcule » : lien calculé (voir omnipotent/calculs.py), qui ne se saisit pas à la main
    liste = [{"code": r[0], "libelle": r[1], "libelle_inverse": r[2], "symetrique": bool(r[3]), "usages": r[4],
              "calcule": bool(r[5])} for r in cx.execute(sql, params)]
    if pour:
        cibles = _cibles_par_type_relation(cx, types)
        for t in liste:
            t["cibles"] = cibles.get(t["code"], [])
    if pour and entrants:
        sources = _cibles_par_type_relation(cx, types, entrants=True)
        for code, libelle, libelle_inverse, symetrique, calcul in cx.execute(
                "SELECT code, libelle, libelle_inverse, symetrique, calcul FROM type_relation ORDER BY code"):
            if code not in sources or symetrique:  # un lien symétrique se saisit déjà dans le sens normal
                continue
            liste.append({"code": INVERSE + code, "libelle": libelle_inverse or f"{libelle} (inverse)",
                          "libelle_inverse": libelle, "symetrique": False,
                          "usages": sum(c["n"] for c in sources[code]), "calcule": bool(calcul),
                          "inverse": True, "cibles": sources[code]})
    return liste


def reciproques(cx: sqlite3.Connection) -> list[dict]:
    """Paires de fiches liées dans les deux sens par un lien à sens unique strict (``sans_reciproque``) :
    à corriger, la saisie refusant désormais d'en créer (voir ``Edition.lier``)."""
    return [{"lien": r[0], "libelle": r[1], "a": {"id": r[2], "nom": nom_principal(cx, r[2])},
             "b": {"id": r[3], "nom": nom_principal(cx, r[3])}} for r in cx.execute(
        "SELECT t.code, t.libelle, r.source_id, r.cible_id FROM relation r "
        "JOIN type_relation t ON t.id = r.type_relation_id AND t.sans_reciproque "
        "JOIN relation q ON q.type_relation_id = r.type_relation_id AND q.source_id = r.cible_id "
        "AND q.cible_id = r.source_id WHERE r.source_id < r.cible_id ORDER BY t.code, r.source_id, r.cible_id")]


def types_relation_proposes(cx: sqlite3.Connection, ref: str) -> list[dict]:
    """Types de lien proposés en mode Modifier pour cette fiche : ceux que son type utilise déjà (dans les deux
    sens) et ceux que son modèle autorise expressément, sauf ceux que le modèle interdit (voir
    omnipotent/modeles.py). Un type sans aucun modèle garde l'ancien comportement : liens déjà utilisés, ou tous
    s'il n'y en a aucun."""
    o = resoudre(cx, ref)
    type_id = cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0]
    liste = [t for t in lister_types_relation(cx, o, entrants=True) if t["usages"]]
    if not modeles.a_des_regles(cx, type_id):
        return liste or lister_types_relation(cx)
    interdits, permis = modeles.liens_interdits(cx, type_id), modeles.liens_permis(cx, type_id)
    liste = [t for t in liste if t["code"] not in interdits]
    deja = {t["code"] for t in liste}
    for code in sorted(set(permis) - deja):  # permis par le modèle, mais encore jamais utilisé
        nu = code.removeprefix(INVERSE)
        r = cx.execute("SELECT libelle, libelle_inverse, symetrique, calcul FROM type_relation WHERE code=?",
                       (nu,)).fetchone()
        if not r:
            continue
        entrant = code.startswith(INVERSE)
        t = {"code": code, "libelle": (r[1] or f"{r[0]} (inverse)") if entrant else r[0],
             "libelle_inverse": r[0] if entrant else r[1], "symetrique": bool(r[2]), "usages": 0,
             "calcule": bool(r[3]), "cibles": []}
        if entrant:
            t["inverse"] = True
        liste.append(t)
    for t in liste:
        if permis.get(t["code"]) == "obligatoire":
            t["obligatoire"] = True
    return liste


def _cibles_par_type_relation(cx: sqlite3.Connection, types_ici: list[str],
                              entrants: bool = False) -> dict[str, list[dict]]:
    """Pour les fiches de ces types : vers quels types (racines) mène chaque type de relation, et combien.
    ``entrants`` : dans l'autre sens, de quels types viennent les liens qui arrivent sur ces fiches."""
    ici, autre = ("cible_id", "source_id") if entrants else ("source_id", "cible_id")
    lignes = cx.execute(
        f"SELECT t.code, c.type_id, count(*) FROM objet s JOIN relation r ON r.{ici} = s.id "
        f"JOIN objet c ON c.id = r.{autre} JOIN type_relation t ON t.id = r.type_relation_id "
        f"WHERE s.type_id IN ({','.join('?' * len(types_ici))}) GROUP BY t.code, c.type_id", types_ici)
    racines: dict[str, str] = {}
    comptes: dict[str, dict[str, int]] = {}
    for code, type_id, n in lignes:
        if type_id not in racines:
            racine = branche(cx, type_id)
            racines[type_id] = cx.execute("SELECT code FROM type WHERE objet_id=?", (racine,)).fetchone()[0]
        par_type = comptes.setdefault(code, {})
        par_type[racines[type_id]] = par_type.get(racines[type_id], 0) + n
    return {code: [{"type": t, "n": n} for t, n in sorted(v.items(), key=lambda x: (-x[1], x[0]))]
            for code, v in comptes.items()}


def lister_termes(cx: sqlite3.Connection, axe: str) -> list[str]:
    return [r[0] for r in cx.execute(
        "SELECT t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? ORDER BY t.libelle", (axe,))]
