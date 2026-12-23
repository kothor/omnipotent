"""Recherche plein texte et listes de fiches d'un type."""

import random
import re
import sqlite3

from omnipotent import formes
from omnipotent.edition.certitudes import introductions
from omnipotent.edition.commun import (
    _code_racine,
    _sans_accents,
    _sous_types,
    _type_existe,
    nom_principal,
    resoudre_type,
    type_de,
)
from omnipotent.edition.lecture import (
    _valeur_affichee,
)
from omnipotent.edition.univers import (
    condition_univers,
)
from omnipotent.organisation import AXE_UNIVERS


def chercher(cx: sqlite3.Connection, texte: str, type_code: str | None = None, limite: int = 20,
             univers: str | None = None, tags_: list[str] | None = None) -> list[dict]:
    """Recherche plein texte (noms d'abord, puis notes), accents et casse ignorés.

    Chaque mot vaut aussi pour les mots qui commencent par lui : « révolution bolch » trouve
    « Révolution bolchevique » pendant qu'on tape, sans attendre le mot entier.
    Ordre : le nom exact ; puis les fiches dont le nom contient tous les mots (d'abord celles qui ont les
    mots entiers, puis celles dont le nom commence par le texte, puis les noms les plus courts) ; puis les
    autres fiches (mots trouvés dans la note) ; les sources (pages web, plus de 20 000, qui noieraient
    sinon les fiches) en dernier.
    """
    mots = [m for m in re.split(r"\s+", texte.strip()) if m]
    if not mots:
        return []
    requete = " ".join('"' + m.replace('"', '""') + '"*' for m in mots)
    sql = ("SELECT r.objet_id, bm25(recherche, 0, 10, 1) AS score FROM recherche r "
           "JOIN objet o ON o.id = r.objet_id WHERE recherche MATCH ? AND o.supprime_le IS NULL")
    params: list = [requete]
    if type_code:  # un type, ou plusieurs séparés par des virgules (« Faction,Lieu »), sous-types compris
        codes = type_code if isinstance(type_code, (list, tuple)) else type_code.split(",")
        types = sorted({t for c in codes if c.strip() for t in _sous_types(cx, resoudre_type(cx, c))})
        sql += f" AND o.type_id IN ({','.join('?' * len(types))})"
        params += types
    if tags_:  # fiches qui ont l'un de ces tags (filtre d'une propriété « fiches · tag X », Kothor 18/12)
        from omnipotent import tags as tags_mod
        conds = [tags_mod.sql_a_le_tag(cx, "o", t) for t in tags_]
        sql += " AND (" + " OR ".join(c for c, _ in conds) + ")"
        params += [x for _, p_ in conds for x in p_]
    cond, p = condition_univers(cx, univers)
    sql += " AND " + cond
    params += p
    sql += " ORDER BY score LIMIT ?"
    params.append(max(limite, CANDIDATS_RECHERCHE))  # assez de candidats pour remonter les bons noms
    ids_sources = set(_sous_types(cx, resoudre_type(cx, "Source"))) if _type_existe(cx, "Source") else set()
    resultats = []
    for o, _ in cx.execute(sql, params).fetchall():
        type_id = cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0]
        resultats.append({"id": o, "type": type_de(cx, o), "nom": nom_principal(cx, o),
                          "_source": type_id in ids_sources})
    exact = _sans_accents(texte.strip())
    voulus = [_sans_accents(m) for m in mots]

    def rang(r: dict) -> tuple:
        nom = _sans_accents(r["nom"])
        mots_du_nom = re.findall(r"[^\W_]+", nom)
        dans_le_nom = all(any(n.startswith(v) for n in mots_du_nom) for v in voulus)
        mots_entiers = all(v in mots_du_nom for v in voulus)
        return (nom != exact, r["_source"], not dans_le_nom, not mots_entiers, not nom.startswith(exact),
                len(nom) if dans_le_nom else 0)

    resultats.sort(key=rang)  # tri stable : à rang égal, l'ordre de pertinence de la recherche
    resultats = resultats[:limite]
    textes = introductions(cx, [r["id"] for r in resultats])
    racines: dict[str, str] = {}  # « racine » : type racine (Événement pour un Événement ponctuel)
    for r in resultats:
        del r["_source"]
        if r["type"] not in racines:
            racines[r["type"]] = _code_racine(cx, r["type"])
        r["racine"] = racines[r["type"]]
        if r["id"] in textes:  # sous le nom, sur une ligne
            r["introduction"] = textes[r["id"]]
    # homonymes (deux « Europe de l’ouest », Kothor 22/12) : on dit sous quelle fiche chacun est rangé
    from collections import Counter

    from omnipotent.edition import hierarchie
    meme_nom = Counter((r["nom"], r["type"]) for r in resultats)
    for r in resultats:
        if meme_nom[(r["nom"], r["type"])] > 1:
            noms = [nom_principal(cx, p_) for p_ in hierarchie.parents(cx, r["id"])]
            r["sous"] = ", ".join(noms[:2]) + (f" +{len(noms) - 2}" if len(noms) > 2 else "")
    # une fiche qui est la page d'un terme de classement (le concept « Altération » du champ « Altération ») :
    # la choisir en mode Modifier classe la fiche au lieu de la lier
    if resultats:
        ids = [r["id"] for r in resultats]
        pages = {o: (f"{code}:{terme}", axe) for o, code, terme, axe in cx.execute(
            "SELECT t.objet_id, a.code, t.libelle, a.libelle FROM terme t JOIN axe a ON a.id = t.axe_id "
            f"WHERE t.objet_id IN ({','.join('?' * len(ids))})", ids)}
        for r in resultats:
            if r["id"] in pages:
                r["classement"], r["axe"] = pages[r["id"]]
    return resultats


TOUS_LES_TAGS = "*tags"


def chercher_termes(cx: sqlite3.Connection, texte: str, axe: str | None = None, limite: int = 20) -> list[dict]:
    """Termes de classement (tous les axes, ou celui-ci) dont le nom contient le texte, accents et casse ignorés :
    le nom exact d'abord, puis ceux qui commencent par le texte, puis les autres. Sert à la zone unique « Liens
    et classements » du mode Modifier, qui propose termes et fiches dans la même recherche."""
    voulu = _sans_accents(texte.strip())
    if not voulu:
        return []
    # les tags des modèles ne se posent pas sur une fiche (donnés d'office par leur modèle) ; ``TOUS_LES_TAGS`` :
    # tous les tags, sans les univers (plus de racines, Kothor 18/12)
    sql = "SELECT a.code, a.libelle, t.libelle, t.objet_id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE "
    if axe == TOUS_LES_TAGS:
        sql, params = sql + "t.modele_id IS NULL AND a.code != ?", (AXE_UNIVERS,)
    elif axe:
        sql, params = sql + "a.code = ?", (axe,)
    else:
        sql, params = sql + "t.modele_id IS NULL", ()
    trouves = []
    for code, axe_libelle, terme, objet_id in cx.execute(sql, params):
        nom = _sans_accents(terme)
        if voulu in nom:
            trouves.append(((nom != voulu, not nom.startswith(voulu), len(nom), nom, code),
                            {"ref": f"{code}:{terme}", "axe_code": code, "axe": axe_libelle, "terme": terme,
                             "page": objet_id}))
    return [t for _, t in sorted(trouves, key=lambda x: x[0])[:limite]]


CANDIDATS_RECHERCHE = 300


def lister(cx: sqlite3.Connection, type_code: str, decalage: int = 0, limite: int = 100,
           filtre: str | None = None) -> dict:
    """Objets d'un type (sous-types compris), par ordre alphabétique, page par page."""
    types = _sous_types(cx, resoudre_type(cx, type_code))
    marques = ",".join("?" * len(types))
    sql = (f"FROM objet o JOIN nom n ON n.objet_id = o.id AND n.sorte = 'principal' "
           f"JOIN type t ON t.objet_id = o.type_id WHERE o.type_id IN ({marques}) AND o.supprime_le IS NULL")
    params: list = list(types)
    if filtre and filtre.strip():
        sql += " AND n.texte LIKE ? ESCAPE '\\'"
        params.append("%" + filtre.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    total = cx.execute(f"SELECT count(DISTINCT o.id) {sql}", params).fetchone()[0]
    lignes = cx.execute(f"SELECT o.id, t.code, min(n.texte) AS nom {sql} GROUP BY o.id "
                        f"ORDER BY nom COLLATE NOCASE LIMIT ? OFFSET ?", [*params, limite, decalage]).fetchall()
    objets = [{"id": r[0], "type": r[1], "nom": r[2], "dates": {}} for r in lignes]
    # colonnes de dates : les champs de nature « date » remplis sur cette page (début, fin…)
    par_id = {o["id"]: o for o in objets}
    colonnes: list[str] = []
    if objets:
        for v in cx.execute(
                "SELECT v.objet_id, c.code, v.* FROM valeur v JOIN champ c ON c.id = v.champ_id "
                f"WHERE c.nature = 'date' AND v.objet_id IN ({','.join('?' * len(objets))}) "
                "ORDER BY c.code = 'fin', c.code, v.id", list(par_id)):
            par_id[v[0]]["dates"].setdefault(v[1], _valeur_affichee(v))
            if v[1] not in colonnes:
                colonnes.append(v[1])
        # événement prolongé : ses dates sont celles de ses événements de début et de fin (pas pour une
        # faction, un personnage… : seulement les modèles qui ont un champ « début »)
        avec_dates = {t for t in types if formes.a_le_champ(cx, t, formes.DEBUT)}
        type_id = dict(cx.execute(f"SELECT id, type_id FROM objet WHERE id IN ({','.join('?' * len(objets))})",
                                  list(par_id)).fetchall())
        for code, role in formes.ROLES.items():
            for o in par_id:
                if code in par_id[o]["dates"] or type_id.get(o) not in avec_dates:
                    continue
                v = cx.execute(f"SELECT * FROM valeur WHERE id = {formes.sql_valeur_liee('?', '?')}",
                               (o, role)).fetchone()
                if v:
                    par_id[o]["dates"][code] = _valeur_affichee(v)
                    if code not in colonnes:
                        colonnes.append(code)
    return {"total": total, "objets": objets, "colonnes": colonnes, "sous_types": len(types) > 1}


def fiche_au_hasard(cx: sqlite3.Connection, univers: str | None = None, types: str | list[str] | None = None) -> dict | None:
    """Une fiche du monde tirée au hasard (bouton « Page aléatoire ») : {id, type, nom}, None s'il n'y en a pas.

    Tirée parmi les fiches hors corbeille et hors brouillons, sans les éléments spéciaux (univers, calendriers,
    lignes temporelles, sources : liste « types_speciaux » de la configuration) ni les modèles cachés
    (« types_caches »), sous-modèles compris ; ``univers`` : seulement les fiches de cet univers ; ``types`` :
    seulement ces modèles (codes, liste ou séparés par des virgules ; sous-modèles compris), vide : tous.
    """
    from omnipotent.notion.importer import CONFIG
    exclus = sorted({t for code in [*CONFIG.get("types_speciaux", []), *CONFIG.get("types_caches", [])]
                     if _type_existe(cx, code) for t in _sous_types(cx, resoudre_type(cx, code))})
    cond, params = condition_univers(cx, univers)
    sql = (f"SELECT o.id FROM objet o WHERE o.supprime_le IS NULL AND o.etat_redaction != 'brouillon' "
           f"AND o.type_id NOT IN ({','.join('?' * len(exclus))}) AND {cond}")
    codes = [c.strip() for c in (types.split(",") if isinstance(types, str) else types or []) if c.strip()]
    if codes:
        voulus = sorted({t for c in codes for t in _sous_types(cx, resoudre_type(cx, c))})
        sql += f" AND o.type_id IN ({','.join('?' * len(voulus))})"
        params = [*params, *voulus]
    # tirage en deux temps (compter, puis prendre la n-ième) : plus rapide qu'un tri au hasard de toute la base
    total = cx.execute(f"SELECT count(*) FROM ({sql})", [*exclus, *params]).fetchone()[0]
    if not total:
        return None
    o = cx.execute(f"{sql} LIMIT 1 OFFSET ?", [*exclus, *params, random.randrange(total)]).fetchone()[0]
    return {"id": o, "type": type_de(cx, o), "nom": nom_principal(cx, o)}
