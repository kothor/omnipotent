"""Sous-éléments (Kothor, 15 et 22/12) : le rangement en arbre des fiches, lu partout de la même façon.

Une hiérarchie se reconnaît au rôle « parent » d'un type de lien (``type_relation.role_temps``, la propriété spéciale
« Élément parent ») : jamais à son nom ni au modèle des fiches. Tous les types de lien qui portent ce rôle comptent
ensemble : une fiche mère reçoit ses enfants par n'importe lequel (un événement sous une guerre, une fiche de lecture
sous une page de Théorie politique…), et une fiche peut avoir plusieurs parents. Une boucle dans les données
n'arrête rien : chaque fiche n'est visitée qu'une fois.

Ici, seulement des lectures ; les écritures (rattacher, détacher, déplacer, créer sous une fiche) sont dans
``ecrire_hierarchie.py``."""

import sqlite3

from omnipotent import cibles, modeles, tags
from omnipotent.edition.commun import ETATS, ErreurEdition, nom_principal, resoudre

ROLE = "parent"
# une fiche mère montre ses enfants par pages (Empire in Crisis en a 345) ; chaque niveau se charge à l'ouverture
PAGE = 50
# au plus autant de fils de parents sous le titre d'une fiche (une fiche à plusieurs parents a un fil par chemin)
CHEMINS_MAX = 6
# garde-fou : longueur d'un chemin vers le haut (une boucle s'arrête bien avant)
PROFONDEUR_MAX = 200


def types_parent(cx: sqlite3.Connection) -> list[str]:
    """Les types de lien qui rangent en arbre (rôle « parent »)."""
    return [r[0] for r in cx.execute("SELECT id FROM type_relation WHERE role_temps = ? ORDER BY id", (ROLE,))]


def _place(ids: list[str]) -> str:
    return ",".join("?" * len(ids)) or "NULL"


def parents(cx: sqlite3.Connection, o: str) -> list[str]:
    """Les parents directs de ``o`` (hors corbeille), par tout lien au rôle parent."""
    trs = types_parent(cx)
    return [r[0] for r in cx.execute(
        f"SELECT DISTINCT r.cible_id FROM relation r JOIN objet x ON x.id = r.cible_id WHERE r.source_id = ? "
        f"AND r.type_relation_id IN ({_place(trs)}) AND x.supprime_le IS NULL ORDER BY r.ordre, r.id", (o, *trs))]


def enfants_ids(cx: sqlite3.Connection, o: str, trs: list[str]) -> list[str]:
    return [r[0] for r in cx.execute(
        f"SELECT DISTINCT r.source_id FROM relation r JOIN objet x ON x.id = r.source_id WHERE r.cible_id = ? "
        f"AND r.type_relation_id IN ({_place(trs)}) AND x.supprime_le IS NULL", (o, *trs))]


def descendants(cx: sqlite3.Connection, o: str) -> set[str]:
    """Toutes les fiches rangées sous ``o``, à n'importe quel niveau (sans ``o`` ; une boucle s'arrête)."""
    trs, vus, a_voir = types_parent(cx), set(), [o]
    while a_voir:
        x = a_voir.pop()
        for e in enfants_ids(cx, x, trs):
            if e not in vus and e != o:
                vus.add(e)
                a_voir.append(e)
    return vus


def chemins(cx: sqlite3.Connection, o: str) -> list[list[dict]]:
    """Les fils des parents de ``o`` : un chemin par façon de remonter, du plus haut au parent direct
    ([{id, nom}, …]) ; au plus ``CHEMINS_MAX``, les plus courts d'abord. [] sans parent."""
    res: list[list[str]] = []

    def monter(x: str, chemin: list[str]) -> None:
        if len(res) >= CHEMINS_MAX * 4:
            return
        hauts = [p for p in parents(cx, x) if p not in chemin and p != o]
        if not hauts or len(chemin) >= PROFONDEUR_MAX:
            if chemin:
                res.append(list(reversed(chemin)))
            return
        for p in hauts:
            monter(p, chemin + [p])

    monter(o, [])
    res.sort(key=len)
    return [[{"id": i, "nom": nom_principal(cx, i)} for i in c] for c in res[:CHEMINS_MAX]]


def titre(cx: sqlite3.Connection, o: str) -> str | None:
    """Le nom du bloc des sous-éléments d'une fiche : le nom d'en face du lien parent par lequel arrivent le plus
    d'enfants (une donnée, réglable avec ``type-lien CODE --inverse``) ; None sans enfant."""
    trs = types_parent(cx)
    r = cx.execute(
        f"SELECT coalesce(t.libelle_inverse, t.libelle) FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
        f"JOIN objet x ON x.id = r.source_id WHERE r.cible_id = ? AND r.type_relation_id IN ({_place(trs)}) "
        f"AND x.supprime_le IS NULL GROUP BY t.id ORDER BY count(*) DESC, t.id LIMIT 1", (o, *trs)).fetchone()
    return r[0] if r else None


def _ligne(cx: sqlite3.Connection, o: str, trs: list[str], libelles: dict[str, str]) -> dict:
    from omnipotent.edition.lecture import _date_effective
    tcode, etat = cx.execute("SELECT t.code, o.etat_redaction FROM objet o JOIN type t ON t.objet_id = o.type_id "
                             "WHERE o.id = ?", (o,)).fetchone()
    return {"id": o, "nom": nom_principal(cx, o), "modele": libelles.get(tcode, tcode), "type": tcode, "etat": etat,
            # l'état n'est montré que s'il n'est pas le plus avancé (ETATS : le dernier), comme dans les listes
            "etat_a_montrer": etat != ETATS[-1], "date": _date_effective(cx, o, "début"), "fin": _date_effective(cx, o, "fin"),
            "enfants": len(enfants_ids(cx, o, trs))}


def sous_elements(cx: sqlite3.Connection, o: str, tri: str = "date", decalage: int = 0, limite: int = PAGE,
                  tout_compter: bool = False) -> dict:
    """Les enfants directs de ``o`` (une page) : {titre, total, enfants: [{id, nom, modele, type, etat, date, fin,
    enfants (combien ils en ont)}]}, triés par date (les sans date à la fin) ou par nom. ``tout_compter`` : ajoute
    ``en_tout``, le nombre de fiches à tous les niveaux."""
    from omnipotent.edition.catalogue import libelles_types
    trs, libelles = types_parent(cx), libelles_types(cx)
    ids = enfants_ids(cx, o, trs)
    lignes = [_ligne(cx, i, trs, libelles) for i in ids]
    if tri == "nom":
        lignes.sort(key=lambda x: x["nom"].casefold())
    else:
        from omnipotent.temps import analyser_date

        def cle(x):
            try:
                return (0, analyser_date(x["date"]).instant.en_paire(), x["nom"].casefold())
            except (ValueError, TypeError, AttributeError):
                return (1, (0, 0), x["nom"].casefold())
        lignes.sort(key=cle)
    res = {"titre": titre(cx, o), "total": len(lignes), "enfants": lignes[decalage:decalage + max(1, limite)]}
    if tout_compter:
        res["en_tout"] = len(descendants(cx, o))
    return res


def _admet_la_mere(cx: sqlite3.Connection, filtre: list[str], mere: str) -> bool:
    """La mère a-t-elle l'un des tags du filtre de la propriété (le tag d'un modèle couvre ses sous-modèles) ?"""
    if not filtre:
        return True
    for t in filtre:
        cond, p = tags.sql_a_le_tag(cx, "o", t)
        if cx.execute(f"SELECT 1 FROM objet o WHERE o.id = ? AND {cond}", (mere, *p)).fetchone():
            return True
    return False


def _contexte(cx: sqlite3.Connection) -> dict:
    """Ce que ``lien_vers`` relit pour chaque modèle : lu une fois pour toute une liste de modèles."""
    return {"types": modeles._types(cx), "propres": modeles._regles_propres(cx), "filtres": cibles.propres(cx),
            "trs": types_parent(cx)}


def lien_vers(cx: sqlite3.Connection, type_id: str, mere: str, ctx: dict | None = None) -> str | None:
    """Le type de lien au rôle parent par lequel une fiche du modèle ``type_id`` se range sous ``mere`` : une
    propriété au rôle parent que ce modèle déclare (ou hérite), non interdite, dont le filtre accepte la mère, et que
    le modèle de la mère n'interdit pas en entrée. None s'il n'y en a pas."""
    ctx = ctx or _contexte(cx)
    types, propres, filtres = ctx["types"], ctx["propres"], ctx["filtres"]
    mere_type = cx.execute("SELECT type_id FROM objet WHERE id = ?", (mere,)).fetchone()[0]
    ascendance = modeles._ascendance(types, type_id)
    declarees = {k for t in ascendance for d in (propres, filtres) for k in d.get(t, {})}
    for tr in ctx["trs"]:
        k = (tr, "sortant")
        if k not in declarees:
            continue
        if modeles._effective(types, propres, type_id, k)[0] == "interdit":
            continue
        if modeles._effective(types, propres, mere_type, (tr, "entrant"))[0] == "interdit":
            continue
        if _admet_la_mere(cx, cibles.effectif(types, filtres, type_id, k)[0], mere):
            return tr
    return None


def a_une_hierarchie(cx: sqlite3.Connection, o: str) -> bool:
    """Le modèle de ``o`` déclare-t-il une propriété au rôle parent (dans un sens ou l'autre) ? Lecture rapide, pour
    montrer « + Nouveau sous-élément » sur une fiche qui n'a pas encore d'enfant ; la liste exacte des modèles
    possibles vient de ``modeles_enfants`` au clic."""
    trs = set(types_parent(cx))
    if not trs:
        return False
    types, propres, filtres = modeles._types(cx), modeles._regles_propres(cx), cibles.propres(cx)
    tid = cx.execute("SELECT type_id FROM objet WHERE id = ?", (o,)).fetchone()[0]
    for t in modeles._ascendance(types, tid):
        for k in [*propres.get(t, {}), *filtres.get(t, {})]:
            if k[0] in trs and modeles._effective(types, propres, tid, k)[0] != "interdit":
                return True
    return False


def modeles_enfants(cx: sqlite3.Connection, mere_ref: str) -> list[dict]:
    """Les modèles dont une fiche peut se ranger sous ``mere_ref`` (pour « + Nouveau sous-élément ») : [{code,
    libelle, lien}], le modèle de la mère d'abord s'il en est, puis par nom. Rien n'est écrit pour un modèle
    particulier : ce sont les propriétés au rôle parent des modèles et leurs filtres qui décident. Les modèles qui ne
    font que regrouper et les éléments spéciaux ne sont pas proposés (on n'y crée pas de fiche)."""
    from omnipotent.edition.catalogue import libelles_types, lister_types
    from omnipotent.edition.commun import ascendance, regroupe
    mere = resoudre(cx, mere_ref)
    mere_type = cx.execute("SELECT t.code FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE o.id = ?",
                           (mere,)).fetchone()[0]
    libelles = libelles_types(cx)
    liste = lister_types(cx)
    a_part = {t["code"] for t in liste if t["special"] is not None or t["cache"]}  # éléments spéciaux, cachés
    ids = dict(cx.execute("SELECT objet_id, code FROM type").fetchall())
    ctx = _contexte(cx)
    if not ctx["trs"]:
        return []
    res = []
    for t in liste:
        tid = cx.execute("SELECT objet_id FROM type WHERE code = ?", (t["code"],)).fetchone()[0]
        if regroupe(cx, tid) or any(ids.get(a) in a_part for a in ascendance(cx, tid)):
            continue
        tr = lien_vers(cx, tid, mere, ctx)
        if tr:
            code_lien = cx.execute("SELECT code FROM type_relation WHERE id = ?", (tr,)).fetchone()[0]
            res.append({"code": t["code"], "libelle": libelles.get(t["code"], t["code"]), "lien": code_lien})
    res.sort(key=lambda x: (x["code"] != mere_type, x["libelle"].casefold()))
    return res


# un nom tapé au clavier (apostrophe droite) retrouve « Europe de l’ouest » (apostrophe typographique), Kothor 22/12
_MEME_NOM = "replace(texte, char(8217), char(39)) = ? COLLATE NOCASE"


def _apostrophe(texte: str) -> str:
    return texte.strip().replace(chr(8217), "'")


def sql_sous(cx: sqlite3.Connection, colonne: str, haut: str, compris: bool) -> tuple[str, list]:
    """Condition SQL : ``colonne`` (une colonne d'identifiant de fiche) est rangée sous une fiche que désigne
    ``haut`` (identifiant, ou nom exact sans tenir compte des majuscules : toutes les fiches de ce nom), à n'importe
    quel niveau ; ``compris`` : la fiche ``haut`` elle-même compte aussi. Une boucle s'arrête (UNION)."""
    trs = types_parent(cx)
    depart = f"SELECT id FROM objet WHERE id = ? UNION SELECT objet_id FROM nom WHERE {_MEME_NOM}"
    sql = (f"{colonne} IN (WITH RECURSIVE haut(id) AS ({depart}), "
           f"sous(id) AS (SELECT id FROM haut UNION SELECT r.source_id FROM relation r JOIN sous s ON r.cible_id = s.id "
           f"JOIN objet x ON x.id = r.source_id WHERE r.type_relation_id IN ({_place(trs)}) AND x.supprime_le IS NULL) "
           f"SELECT id FROM sous{'' if compris else ' EXCEPT SELECT id FROM haut'})")
    return sql, [haut, _apostrophe(haut), *trs]


def verifier_haut(cx: sqlite3.Connection, haut: str) -> None:
    """Refuse un « sous X » dont X ne désigne aucune fiche (faute de frappe : sinon le filtre ne trouve rien sans
    rien dire)."""
    if not cx.execute(f"SELECT 1 FROM objet WHERE id = ? UNION SELECT 1 FROM nom WHERE {_MEME_NOM}",
                      (haut, _apostrophe(haut))).fetchone():
        raise ErreurEdition(f"« sous » : aucune fiche nommée « {haut} »")
