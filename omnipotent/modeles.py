"""Modèles : pour chaque type de fiche (un « modèle », rangé en arbre), quelles propriétés sont obligatoires,
facultatives ou interdites. Une propriété est un lien, un classement (un axe : univers, champ…) ou un champ
(début, fin…).

Les règles sont des données (table ``regle_lien``, rangée dans les catalogues) : rien n'est codé en dur.
Un lien se désigne par le code de son type de relation, précédé de « ~ » quand la fiche en est la cible
(comme dans ``edition.lister_types_relation`` : sur un lieu, « ~Histoire:Géographie » = les événements qui
s'y passent) ; un classement par « axe:code » (« axe:univers ») ; un champ par « champ:code » (« champ:début »).
Un sous-type hérite des règles de son type (un archipel est un lieu) et peut les changer ;
un type racine sans règle laisse le lien facultatif.

Une règle non respectée par des fiches existantes (lien interdit présent, lien obligatoire absent) est
signalée : nombre de fiches en défaut et leur liste. Chaque fiche est jugée selon les règles de son propre
type (un sous-type qui a changé la règle n'est pas compté avec son parent).

Une propriété peut aussi avoir une limite « au plus N » (table ``limite_propriete``) : un personnage a au plus
une naissance. La limite d'un modèle vaut pour ses sous-modèles, qui peuvent seulement la baisser ; une fiche qui
dépasse la limite de son modèle est en défaut, et un lien, un classement ou une valeur de trop est refusé.
"""

import json
import sqlite3

REGLES = ("obligatoire", "facultatif", "interdit")
PAR_DEFAUT = "facultatif"
INVERSE = "~"
AXE, CHAMP = "axe:", "champ:"  # préfixes des propriétés qui ne sont pas des liens
LIMITE_FICHES = 200


class ErreurModele(ValueError):
    pass


# -- arbre des types ---------------------------------------------------------------------------------
def _types(cx: sqlite3.Connection) -> dict[str, dict]:
    """{id du type: {code, parent}}."""
    return {r[0]: {"code": r[1], "parent": r[2]} for r in cx.execute("SELECT objet_id, code, parent_id FROM type")}


def _type_id(cx: sqlite3.Connection, code: str) -> str:
    r = cx.execute("SELECT objet_id FROM type WHERE code = ? COLLATE NOCASE", (code.strip(),)).fetchone()
    if r:
        return r[0]
    from omnipotent.edition import libelles_types  # le nom affiché (« Histoire » pour Événement) marche aussi
    for c, libelle in libelles_types(cx).items():
        if libelle.casefold() == code.strip().casefold():
            return _type_id(cx, c)
    raise ErreurModele(f"type inconnu : « {code} »")


def _ascendance(types: dict[str, dict], tid: str) -> list[str]:
    chaine = []
    while tid and tid not in chaine and tid in types:
        chaine.append(tid)
        tid = types[tid]["parent"]
    return chaine


def _descendance(types: dict[str, dict], tid: str) -> list[str]:
    res, a_voir = [], [tid]
    while a_voir:
        t = a_voir.pop()
        if t in res:
            continue
        res.append(t)
        a_voir += [x for x, d in types.items() if d["parent"] == t]
    return res


# -- liens -------------------------------------------------------------------------------------------
def _types_relation(cx: sqlite3.Connection) -> dict[str, dict]:
    """{id du type de relation: {code, libelle, libelle_inverse, symetrique, calcule}}."""
    return {r[0]: {"code": r[1], "libelle": r[2], "libelle_inverse": r[3], "symetrique": bool(r[4]),
                   "calcule": bool(r[5])}
            for r in cx.execute("SELECT id, code, libelle, libelle_inverse, symetrique, calcul FROM type_relation")}


def code_lien(code_relation: str, sens: str) -> str:
    return (INVERSE if sens == "entrant" else "") + code_relation


def lire_lien(cx: sqlite3.Connection, lien: str) -> tuple[str, str]:
    """(id du type de relation, sens) d'après « code » ou « ~code »."""
    sens = "entrant" if lien.startswith(INVERSE) else "sortant"
    code = lien[len(INVERSE):] if sens == "entrant" else lien
    r = cx.execute("SELECT id, symetrique FROM type_relation WHERE code = ? COLLATE NOCASE", (code.strip(),)).fetchone()
    if not r:
        raise ErreurModele(f"type de lien inconnu : « {lien} »")
    if r[1]:  # un lien symétrique n'a pas de sens : une seule règle
        sens = "sortant"
    return r[0], sens


def lire_cle(cx: sqlite3.Connection, cle: str) -> tuple[str, str]:
    """Clé interne d'une propriété : (id du type de relation, sens) pour un lien, (« #axe », code) pour un
    classement, (« #champ », code) pour un champ."""
    for prefixe, nature, table in ((AXE, "#axe", "axe"), (CHAMP, "#champ", "champ")):
        if cle.startswith(prefixe):
            code = cle[len(prefixe):].strip()
            r = cx.execute(f"SELECT code FROM {table} WHERE code = ? COLLATE NOCASE", (code,)).fetchone()
            if not r:
                raise ErreurModele(f"{'axe' if table == 'axe' else 'champ'} inconnu : « {code} »")
            return nature, r[0]
    return lire_lien(cx, cle)


def texte_cle(trs: dict[str, dict], k: tuple[str, str]) -> str | None:
    """Inverse de ``lire_cle`` (None : type de relation disparu)."""
    if k[0] == "#axe":
        return AXE + k[1]
    if k[0] == "#champ":
        return CHAMP + k[1]
    return code_lien(trs[k[0]]["code"], k[1]) if k[0] in trs else None


def libelle_lien(cx: sqlite3.Connection, lien: str) -> str:
    if lien.startswith(AXE):
        r = cx.execute("SELECT libelle FROM axe WHERE code=?", (lien[len(AXE):],)).fetchone()
        return f"classement {r[0] if r else lien[len(AXE):]}"
    if lien.startswith(CHAMP):
        return f"champ {lien[len(CHAMP):]}"
    try:
        tr, sens = lire_lien(cx, lien)
    except ErreurModele:
        return lien
    libelle, inverse = cx.execute("SELECT libelle, libelle_inverse FROM type_relation WHERE id=?", (tr,)).fetchone()
    return (inverse or f"{libelle} (inverse)") if sens == "entrant" else libelle


# -- règles ------------------------------------------------------------------------------------------
def regles_de_famille(cx: sqlite3.Connection, famille: str) -> dict[tuple[str, str], str]:
    """Règles VERROUILLÉES que la famille (omnipotent/familles.py) impose à tous ses modèles : la date (champ
    « début ») et la date de fin (champ « fin »), et les liens de rôle « debut » / « fin » (Début, Fin, Apparition,
    Naissance…) portés par la fiche. Événement : une date obligatoire, ni fin ni événement de début ou de fin.
    Entité : aucune date (elle est datée par ses événements de début et de fin). Article : rien d'imposé.
    Un modèle ne peut pas déclarer une propriété que sa famille interdit (``Edition.creer_champ``).
    Elles ne sont pas écrites dans les données : elles découlent de la famille, et on ne peut pas les changer."""
    from omnipotent import familles
    from omnipotent.formes import DEBUT, FIN
    if famille not in (familles.EVENEMENT, familles.ENTITE):
        return {}  # Article : rien d'imposé (Univers, Source, Calendrier… seront d'autres familles)
    res = {("#champ", DEBUT): "interdit", ("#champ", FIN): "interdit"}
    if famille == familles.ENTITE:
        return res
    for (tr,) in cx.execute("SELECT id FROM type_relation WHERE role_temps IN ('debut', 'fin') AND symetrique = 0"):
        res[(tr, "sortant")] = "interdit"
    res[("#champ", DEBUT)] = "obligatoire"
    return res


def verrouillees(cx: sqlite3.Connection, type_id: str) -> tuple[str, dict[tuple[str, str], str]]:
    """(famille du modèle, ses règles verrouillées par la famille)."""
    from omnipotent import familles
    f = familles.famille(cx, type_id)
    return f, regles_de_famille(cx, f)


def _regles_propres(cx: sqlite3.Connection) -> dict[str, dict[tuple[str, str], str]]:
    """{type: {(type de relation, sens): règle}} : les règles de chaque type, sans héritage. Les règles
    verrouillées par la famille (``regles_de_famille``) sont rangées sur le modèle racine et l'emportent sur
    toute règle écrite sur la même propriété dans l'arbre (elle est ignorée)."""
    from omnipotent import familles
    res = _regles_stockees(cx)
    # Une propriété (champ) déclarée est obligatoire (« exactement 1 ») sur le modèle qui la déclare, sauf s'il la
    # dit « 0 ou 1 » (facultatif écrit, Kothor 18/12) ; un sous-modèle peut seulement la rendre obligatoire.
    # Jamais interdite (Kothor, 17/12) : une interdiction de champ écrite autrefois ne compte plus.
    for regles in res.values():
        for k in [k for k in regles if k[0] == "#champ" and regles[k] == "interdit"]:
            del regles[k]
    for tid, code in cx.execute("SELECT type_id, code FROM champ WHERE objet_id IS NULL AND lien_id IS NULL"):
        res.setdefault(tid, {}).setdefault(("#champ", code), "obligatoire")
    types, par_famille, de = _types(cx), {}, familles.toutes(cx)
    for tid in types:
        f = de.get(tid, familles.PAR_DEFAUT)
        if f not in par_famille:
            par_famille[f] = regles_de_famille(cx, f)
        verrou = par_famille[f]
        mien = {k: r for k, r in res.get(tid, {}).items() if k not in verrou}
        if not types[tid]["parent"]:
            mien.update(verrou)
        if mien:
            res[tid] = mien
        else:
            res.pop(tid, None)
    return res


def _regles_stockees(cx: sqlite3.Connection) -> dict[str, dict[tuple[str, str], str]]:
    """Les règles écrites dans les données sur chaque type (sans héritage ni règles de famille)."""
    res: dict[str, dict[tuple[str, str], str]] = {}
    for tid, tr, sens, regle in cx.execute("SELECT type_id, type_relation_id, sens, regle FROM regle_lien"):
        res.setdefault(tid, {})[(tr, sens)] = regle
    for tid, nature, code, regle in cx.execute("SELECT type_id, nature, code, regle FROM regle_propriete"):
        res.setdefault(tid, {})[("#" + nature, code)] = regle
    return res


def regles_propres(cx: sqlite3.Connection, type_id: str) -> dict[str, str]:
    """Règles posées sur ce type (sans héritage), par code de lien (« axe:… », « champ:… » pour les autres
    propriétés) : sert à l'historique de la fiche du type."""
    res = {code_lien(code, sens): regle for code, sens, regle in cx.execute(
        "SELECT t.code, r.sens, r.regle FROM regle_lien r JOIN type_relation t ON t.id = r.type_relation_id "
        "WHERE r.type_id = ? ORDER BY t.code, r.sens", (type_id,))}
    res.update({(AXE if nature == "axe" else CHAMP) + code: regle for nature, code, regle in cx.execute(
        "SELECT nature, code, regle FROM regle_propriete WHERE type_id = ? ORDER BY nature, code", (type_id,))})
    return res


def _effective(types, propres, tid: str, cle: tuple[str, str]) -> tuple[str, str | None]:
    """(règle, type où elle est posée ; None = facultatif par défaut, rien de posé)."""
    for t in _ascendance(types, tid):
        if cle in propres.get(t, {}):
            return propres[t][cle], t
    return PAR_DEFAUT, None


# -- limites (« au plus N ») ---------------------------------------------------------------------------
def _cle_limite(nature: str, code: str, sens: str) -> tuple[str, str]:
    return (code, sens) if nature == "lien" else ("#" + nature, code)


def _ligne_limite(k: tuple[str, str]) -> tuple[str, str, str]:
    """(nature, code, sens) d'une clé interne, pour la table ``limite_propriete``."""
    return (k[0][1:], k[1], "") if k[0].startswith("#") else ("lien", k[0], k[1])


def _limites_propres(cx: sqlite3.Connection, borne: str = "maximum") -> dict[str, dict[tuple[str, str], int]]:
    """{type: {clé interne: borne}} : les « au plus N » (``borne`` = « maximum ») ou les « au moins N »
    (« minimum », 2 ou plus) posés sur chaque type, sans héritage."""
    assert borne in ("maximum", "minimum")
    res: dict[str, dict[tuple[str, str], int]] = {}
    for tid, nature, code, sens, n in cx.execute(
            f"SELECT type_id, nature, code, sens, {borne} FROM limite_propriete WHERE {borne} IS NOT NULL"):
        res.setdefault(tid, {})[_cle_limite(nature, code, sens)] = n
    return res


def limites_propres(cx: sqlite3.Connection, type_id: str, borne: str = "maximum") -> dict[str, int]:
    """Bornes posées sur ce type (sans héritage), par clé de propriété : pour l'historique de la fiche du type."""
    trs = _types_relation(cx)
    res = {}
    for k, n in _limites_propres(cx, borne).get(type_id, {}).items():
        texte = texte_cle(trs, k)
        if texte:
            res[texte] = n
    return dict(sorted(res.items()))


def _minimum(types, propres, minimums, tid: str | None, k: tuple) -> tuple[int, str | None]:
    """(« au moins N » qui s'applique au type, modèle qui le pose ; None : la règle seule) : le plus haut de son
    ascendance, et au moins 1 si la propriété est obligatoire, 0 sinon."""
    if not tid:
        return 0, None
    regle_, ou_regle = _effective(types, propres, tid, k)
    meilleur, ou = (1, ou_regle) if regle_ == "obligatoire" else (0, None)
    if regle_ == "obligatoire":
        for t in _ascendance(types, tid):
            n = minimums.get(t, {}).get(k)
            if n is not None and n > meilleur:
                meilleur, ou = n, t
    return meilleur, ou


def _limite(types, limites, tid: str | None, k: tuple) -> tuple[int | None, str | None]:
    """(limite qui s'applique au type, modèle qui la pose) : la plus basse de son ascendance (une naissance est
    un événement : ce qu'Événement limite vaut pour elle). (None, None) : pas de limite."""
    meilleure, ou = None, None
    for t in _ascendance(types, tid) if tid else []:
        m = limites.get(t, {}).get(k)
        if m is not None and (meilleure is None or m < meilleure):
            meilleure, ou = m, t
    return meilleure, ou


def limite_imposee(types, limites, tid: str, k: tuple) -> tuple[int | None, str | None]:
    """Limite que le parent de ``tid`` impose (un sous-modèle peut seulement la baisser)."""
    return _limite(types, limites, types[tid]["parent"], k)


def _nombre_sql(sym: bool, sens: str | None) -> str:
    """Expression SQL : combien de fois la fiche o a cette propriété (paramètre :tr ; liens vers la corbeille
    exclus). Classement : nombre de termes de l'axe ; champ : nombre de valeurs."""
    if sens == "#axe":
        return ("(SELECT count(DISTINCT c.terme_id) FROM classement c JOIN terme t ON t.id = c.terme_id "
                "JOIN axe a ON a.id = t.axe_id WHERE c.objet_id = o.id AND a.code = :tr)")
    if sens == "#champ":
        return ("(SELECT count(*) FROM valeur v JOIN champ ch ON ch.id = v.champ_id WHERE v.objet_id = o.id "
                "AND ch.code = :tr)")
    sortant = ("(SELECT count(*) FROM relation r JOIN objet x ON x.id = r.cible_id WHERE r.source_id = o.id "
               "AND r.type_relation_id = :tr AND x.supprime_le IS NULL)")
    entrant = ("(SELECT count(*) FROM relation r JOIN objet x ON x.id = r.source_id WHERE r.cible_id = o.id "
               "AND r.type_relation_id = :tr AND x.supprime_le IS NULL)")
    # double type : la valeur tapée à la place d'une fiche compte aussi
    from omnipotent.doubles import valeur_sql
    return f"({sortant} + {entrant} + {valeur_sql(sens)})" if sym else \
        f"({sortant if sens == 'sortant' else entrant} + {valeur_sql(sens)})"


def _parametres(cx: sqlite3.Connection, k: tuple) -> tuple[str, str, bool]:
    """(paramètre :tr, sens pour ``_nombre_sql``, symétrique) d'une clé interne."""
    if k[0].startswith("#"):
        return k[1], k[0], False
    r = cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (k[0],)).fetchone()
    return k[0], k[1], bool(r and r[0])


def nombre(cx: sqlite3.Connection, objet: str, k: tuple) -> int:
    """Combien de fois la fiche a cette propriété (clé interne)."""
    tr, sens, sym = _parametres(cx, k)
    return cx.execute(f"SELECT {_nombre_sql(sym, sens)} FROM objet o WHERE o.id = :o",
                      {"tr": tr, "o": objet}).fetchone()[0]


def _trop(cx: sqlite3.Connection, k: tuple, type_id: str, maximum: int) -> int:
    """Nombre de fiches (pas à la corbeille) du type ``type_id`` (lui seul) qui dépassent ``maximum``."""
    tr, sens, sym = _parametres(cx, k)
    return cx.execute(f"SELECT count(*) FROM objet o WHERE o.type_id = :t AND o.supprime_le IS NULL "
                      f"AND {_nombre_sql(sym, sens)} > :m", {"tr": tr, "t": type_id, "m": maximum}).fetchone()[0]


def _trop_peu(cx: sqlite3.Connection, k: tuple, type_id: str, minimum: int) -> int:
    """Nombre de fiches du type ``type_id`` (lui seul) qui ont la propriété, mais moins de ``minimum`` fois
    (celles qui ne l'ont pas du tout sont déjà comptées par la règle « obligatoire »)."""
    tr, sens, sym = _parametres(cx, k)
    n_sql = _nombre_sql(sym, sens)
    return cx.execute(f"SELECT count(*) FROM objet o WHERE o.type_id = :t AND o.supprime_le IS NULL "
                      f"AND {n_sql} BETWEEN 1 AND :m - 1", {"tr": tr, "t": type_id, "m": minimum}).fetchone()[0]


def verifier_nombre(cx: sqlite3.Connection, objet: str, k: tuple, ajout: int = 1) -> None:
    """Refuse d'ajouter ``ajout`` fois la propriété ``k`` (clé interne) à la fiche si elle dépasserait la limite
    « au plus N » de son modèle."""
    limites = _limites_propres(cx)
    if not limites or ajout <= 0:
        return
    types = _types(cx)
    tid = cx.execute("SELECT type_id FROM objet WHERE id=?", (objet,)).fetchone()[0]
    maxi, ou = _limite(types, limites, tid, k)
    if maxi is None:
        return
    deja = nombre(cx, objet, k)
    if deja + ajout > maxi:
        from omnipotent.edition import libelles_types
        noms = libelles_types(cx)
        nom = lambda t: noms.get(types[t]["code"], types[t]["code"])
        texte = texte_cle(_types_relation(cx), k) or k[1]
        raise ErreurModele(
            f"« {libelle_propriete(cx, texte)} » : au plus {maxi} pour une fiche « {nom(tid)} »"
            + (f" (modèle « {nom(ou)} »)" if ou != tid else "")
            + f" : « {_nom_fiche(cx, objet)} » en a déjà {deja} (à changer dans « ⚙ Modèles » si besoin)")


def _nom_fiche(cx: sqlite3.Connection, objet: str) -> str:
    r = cx.execute("SELECT texte FROM nom WHERE objet_id=? AND sorte='principal' ORDER BY id LIMIT 1", (objet,)).fetchone()
    return r[0] if r else objet


def limites_en_conflit(cx: sqlite3.Connection, tid: str) -> list[tuple[str, tuple, str]]:
    """Bornes posées sur ``tid`` ou ses sous-modèles devenues inutiles : un « au plus » qui ne baisse pas celui
    d'un parent, un « au moins » qui ne monte pas celui d'un parent ou dont la propriété n'est plus obligatoire.
    [(modèle, clé, « maximum » ou « minimum »)], à retirer."""
    types, propres = _types(cx), _regles_propres(cx)
    limites, minimums = _limites_propres(cx), _limites_propres(cx, "minimum")
    res = []
    for t in _descendance(types, tid):
        for k, maxi in limites.get(t, {}).items():
            cap = limite_imposee(types, limites, t, k)[0]
            if cap is not None and maxi >= cap:
                res.append((t, k, "maximum"))
        for k, mini in minimums.get(t, {}).items():
            plancher = _minimum(types, propres, minimums, types[t]["parent"], k)[0]
            if _effective(types, propres, t, k)[0] != "obligatoire" or mini <= plancher:
                res.append((t, k, "minimum"))
    return res


def regle(cx: sqlite3.Connection, type_code: str, lien: str) -> str:
    """Règle qui s'applique à un type de fiche pour cette propriété (héritage compris)."""
    return _effective(_types(cx), _regles_propres(cx), _type_id(cx, type_code), lire_cle(cx, lien))[0]


def liens_interdits(cx: sqlite3.Connection, type_id: str) -> set[str]:
    """Codes des liens interdits pour ce type (héritage compris) : pour ne pas les proposer."""
    types, propres = _types(cx), _regles_propres(cx)
    trs = _types_relation(cx)
    cles = {c for t in _ascendance(types, type_id) for c in propres.get(t, {})}
    return {code_lien(trs[c[0]]["code"], c[1]) for c in cles
            if c[0] in trs and _effective(types, propres, type_id, c)[0] == "interdit"}


def liens_permis(cx: sqlite3.Connection, type_id: str) -> dict[str, str]:
    """Liens qu'une règle autorise expressément pour ce type (héritage compris) : {code: « facultatif » ou
    « obligatoire »}. Proposés en mode Modifier même si aucune fiche ne les a encore."""
    types, propres = _types(cx), _regles_propres(cx)
    trs = _types_relation(cx)
    cles = {c for t in _ascendance(types, type_id) for c in propres.get(t, {})}
    res = {}
    for c in cles:
        if c[0] in trs:
            r = _effective(types, propres, type_id, c)[0]
            if r != "interdit":
                res[code_lien(trs[c[0]]["code"], c[1])] = r
    return res


def obligatoires_type(cx: sqlite3.Connection, type_id: str) -> list[str]:
    """Clés des propriétés obligatoires pour ce type (héritage compris) : « code », « ~code », « axe:code »,
    « champ:code ». Les listes en font des colonnes par défaut."""
    types, propres, trs = _types(cx), _regles_propres(cx), _types_relation(cx)
    if type_id not in types:
        return []
    cles = {c for t in _ascendance(types, type_id) for c in propres.get(t, {})}
    return sorted(texte for c in cles if _effective(types, propres, type_id, c)[0] == "obligatoire"
                  and (texte := texte_cle(trs, c)))


def a_des_regles(cx: sqlite3.Connection, type_id: str) -> bool:
    """Le type, ou un de ses parents, a-t-il un modèle pour les liens (au moins une règle de lien) ?"""
    propres = _regles_stockees(cx)  # les règles de famille seules ne font pas un modèle de liens
    return any(not k[0].startswith("#") for t in _ascendance(_types(cx), type_id) for k in propres.get(t, {}))


def verifier_lien(cx: sqlite3.Connection, type_relation_id: str, source: str, cible: str) -> None:
    """Refuse un lien que le modèle du type de la source (sens sortant) ou de la cible (sens entrant) interdit."""
    types, propres = _types(cx), _regles_propres(cx)
    if not propres:
        return
    sym, libelle, inverse = cx.execute("SELECT symetrique, libelle, libelle_inverse FROM type_relation WHERE id=?",
                                       (type_relation_id,)).fetchone()
    for objet, sens, nom in ((source, "sortant", libelle), (cible, "entrant", inverse or libelle)):
        cle = (type_relation_id, "sortant" if sym else sens)
        tid = cx.execute("SELECT type_id FROM objet WHERE id=?", (objet,)).fetchone()[0]
        regle_, ou = _effective(types, propres, tid, cle)
        if regle_ == "interdit":
            raise ErreurModele(
                f"lien « {nom} » interdit pour les fiches de type {types[tid]['code']} (modèle du type "
                f"{types[ou]['code']} ; à changer dans « ⚙ Modèles des types » si besoin)")


def verifier_propriete(cx: sqlite3.Connection, objet: str, cle: str) -> None:
    """Refuse un classement (« axe:univers ») ou un champ (« champ:début ») que le modèle du type de la fiche
    interdit."""
    k = lire_cle(cx, cle)
    types, propres = _types(cx), _regles_propres(cx)
    tid = cx.execute("SELECT type_id FROM objet WHERE id=?", (objet,)).fetchone()[0]
    regle_, ou = _effective(types, propres, tid, k)
    if regle_ == "interdit":
        quoi = f"classement « {k[1]} »" if k[0] == "#axe" else f"champ « {k[1]} »"
        raise ErreurModele(f"{quoi} interdit pour les fiches de type {types[tid]['code']} (modèle du type "
                           f"{types[ou]['code']} ; à changer dans « ⚙ Modèles » si besoin)")


def _usages_proprietes(cx: sqlite3.Connection, types_ids: list[str]) -> dict[tuple[str, tuple], int]:
    """{(type de fiche, (« #axe » ou « #champ », code)): nombre de fiches (pas à la corbeille) qui l'ont}."""
    if not types_ids:
        return {}
    place = ",".join("?" * len(types_ids))
    res = {}
    par_axe = ("SELECT o.type_id, a.code, count(DISTINCT o.id) FROM classement c JOIN terme t ON t.id = c.terme_id "
               "JOIN axe a ON a.id = t.axe_id JOIN objet o ON o.id = c.objet_id")
    par_champ = ("SELECT o.type_id, ch.code, count(DISTINCT o.id) FROM valeur v JOIN champ ch ON ch.id = v.champ_id "
                 "JOIN objet o ON o.id = v.objet_id AND ch.objet_id IS NULL")
    for nature, sql in (("#axe", par_axe), ("#champ", par_champ)):
        for tid, code, n in cx.execute(f"{sql} WHERE o.type_id IN ({place}) AND o.supprime_le IS NULL "
                                       "GROUP BY o.type_id, 2", types_ids):
            res[(tid, (nature, code))] = n
    return res


def _usages(cx: sqlite3.Connection, types_ids: list[str]) -> dict[tuple[str, str, str], int]:
    """{(type de fiche, type de relation, sens): nombre de fiches (pas à la corbeille) qui ont ce lien}.
    Un lien symétrique compte des deux côtés, sous le sens « sortant ».

    Un seul passage sur les liens, compté en Python : ~2,5 fois plus rapide que les jointures SQL groupées sur la
    vraie base (0,25 s au lieu de 0,65 s pour Histoire), et l'écran des modèles le recalcule à chaque
    « Enregistrer »."""
    if not types_ids:
        return {}
    place = ",".join("?" * len(types_ids))
    famille = dict(cx.execute(f"SELECT id, type_id FROM objet WHERE type_id IN ({place}) AND supprime_le IS NULL",
                              types_ids).fetchall())
    corbeille = {r[0] for r in cx.execute("SELECT id FROM objet WHERE supprime_le IS NOT NULL")}
    symetriques = {r[0] for r in cx.execute("SELECT id FROM type_relation WHERE symetrique = 1")}
    fiches: dict[tuple[str, str, str], set] = {}
    for source, cible, tr in cx.execute("SELECT source_id, cible_id, type_relation_id FROM relation"):
        if source in corbeille or cible in corbeille:  # un lien vers la corbeille ne compte pas
            continue
        if source in famille:
            fiches.setdefault((famille[source], tr, "sortant"), set()).add(source)
        if cible in famille:  # lien symétrique : la fiche l'a qu'elle soit source ou cible
            fiches.setdefault((famille[cible], tr, "sortant" if tr in symetriques else "entrant"), set()).add(cible)
    return {k: len(v) for k, v in fiches.items()}


def _totaux(cx: sqlite3.Connection, types_ids: list[str]) -> dict[str, int]:
    place = ",".join("?" * len(types_ids))
    return {r[0]: r[1] for r in cx.execute(
        f"SELECT type_id, count(*) FROM objet WHERE type_id IN ({place}) AND supprime_le IS NULL GROUP BY type_id",
        types_ids)}


def imposee(types, propres, tid: str, k: tuple) -> tuple[str, str] | None:
    """(règle, modèle qui la pose) quand le parent de ``tid`` rend cette propriété obligatoire ou interdite :
    un sous-modèle ne peut que durcir une règle héritée (une naissance est un événement : ce qu'Événement
    exige ou interdit vaut pour elle), pas l'assouplir. None : le sous-modèle choisit librement."""
    parent = types[tid]["parent"]
    if not parent:
        return None
    regle_, ou = _effective(types, propres, parent, k)
    return (regle_, ou) if regle_ != PAR_DEFAUT and ou else None


def regles_en_conflit(cx: sqlite3.Connection, tid: str) -> list[tuple[str, tuple]]:
    """Règles posées sur ``tid`` ou ses sous-modèles qui contredisent une règle imposée par un parent :
    [(modèle, clé)], à retirer après qu'un parent a durci une règle ou qu'un modèle a été rangé ailleurs."""
    types, propres = _types(cx), _regles_propres(cx)
    res = []
    for t in _descendance(types, tid):  # les parents d'abord : un conflit retiré en haut ne change pas le bas
        for k, regle_ in propres.get(t, {}).items():
            imp = imposee(types, propres, t, k)
            if imp and imp[0] != regle_:
                res.append((t, k))
    return res


def _booleens(cx: sqlite3.Connection) -> set[tuple[str, str]]:
    """Clés des propriétés « case à cocher » (booléen) : une case vide veut dire « non », elle ne manque jamais
    même si la propriété est obligatoire (toute propriété l'est, Kothor 17/12)."""
    return {("#champ", c) for (c,) in cx.execute("SELECT DISTINCT code FROM champ WHERE nature = 'booléen'")}


def _juger(types, propres, tid: str, famille: list[str], k: tuple, compte, totaux: dict[str, int],
           limites: dict | None = None, trop=None, minimums: dict | None = None, trop_peu=None,
           sans_manque: bool = False) -> dict:
    """Règle d'une propriété pour ce type, d'où elle vient, et combien de fiches du type (sous-types compris)
    l'ont et sont en défaut. ``compte(t)`` : nombre de fiches du type ``t`` (lui seul) qui l'ont ; ``trop(t, n)`` :
    nombre de fiches du type ``t`` qui l'ont plus de ``n`` fois (limite « au plus N »)."""
    limites, minimums = limites or {}, minimums or {}
    regle_, ou = _effective(types, propres, tid, k)
    parent = types[tid]["parent"]  # ce qui s'appliquerait sans règle posée ici
    heritee, heritee_de = _effective(types, propres, parent, k) if parent else (PAR_DEFAUT, None)
    n_ont = sum(compte(t) for t in famille)
    defauts = depasse = manque = 0
    for t in famille:  # chaque fiche est jugée selon la règle de son propre type
        r_t = _effective(types, propres, t, k)[0]
        if r_t == "interdit":
            defauts += compte(t)
            continue
        if r_t == "obligatoire" and not sans_manque:
            defauts += totaux.get(t, 0) - compte(t)
        maxi_t = _limite(types, limites, t, k)[0]
        if maxi_t is not None and trop and compte(t):
            depasse += trop(t, maxi_t)
        mini_t = _minimum(types, propres, minimums, t, k)[0]
        if mini_t > 1 and trop_peu and compte(t):
            manque += trop_peu(t, mini_t)
    defauts += depasse + manque
    maxi, maxi_de = _limite(types, limites, tid, k)
    cap, cap_de = _limite(types, limites, parent, k) if parent else (None, None)
    mini, mini_de = _minimum(types, propres, minimums, tid, k)
    plancher, plancher_de = _minimum(types, propres, minimums, parent, k) if parent else (0, None)
    return {"minimum": mini, "minimum_propre": minimums.get(tid, {}).get(k),
            "minimum_de": types[mini_de]["code"] if mini_de and mini_de != tid else None,
            "minimum_impose": plancher, "minimum_impose_de": types[plancher_de]["code"] if plancher_de else None,
            "trop_peu": manque,
            "maximum": maxi, "maximum_propre": limites.get(tid, {}).get(k),
            "maximum_de": types[maxi_de]["code"] if maxi_de and maxi_de != tid else None,
            "maximum_impose": cap, "maximum_impose_de": types[cap_de]["code"] if cap_de else None,
            "trop": depasse, "regle": regle_, "propre": propres.get(tid, {}).get(k),
            "herite_de": types[ou]["code"] if ou and ou != tid else None,
            "heritee": heritee, "heritee_de": types[heritee_de]["code"] if heritee_de else None,
            "imposee": heritee if parent and heritee != PAR_DEFAUT and heritee_de else None,
            "fiches": n_ont, "sans": sum(totaux.values()) - n_ont, "defauts": defauts}


def modele(cx: sqlite3.Connection, type_code: str) -> dict:
    """Le modèle d'un type : chaque propriété possible avec sa règle, d'où elle vient, combien de fiches du type
    (sous-types compris) l'ont et combien sont en défaut. Propriétés (``nature``) : les classements (un par
    axe), les champs déclarés pour ce type ou ses parents, puis les liens (dans les deux sens)."""
    types, propres, trs = _types(cx), _regles_propres(cx), _types_relation(cx)
    trs_id = {d["code"]: tr for tr, d in trs.items()}
    tid = _type_id(cx, type_code)
    famille = _descendance(types, tid)
    usages, totaux = _usages(cx, famille), _totaux(cx, famille)
    from omnipotent import doubles
    for cle, n in doubles.usages(cx, famille).items():  # une valeur tapée à la place d'une fiche (double type)
        usages[cle] = usages.get(cle, 0) + n
    valeurs = doubles.du_modele(cx, _ascendance(types, tid))
    tapees = doubles.fiches_avec_valeur(cx, tid)
    autres = _usages_proprietes(cx, famille)
    limites, minimums = _limites_propres(cx), _limites_propres(cx, "minimum")
    trop = lambda k: (lambda t, n: _trop(cx, k, t, n))
    peu = lambda k: (lambda t, n: _trop_peu(cx, k, t, n))
    proprietes = []
    for code, libelle in cx.execute("SELECT code, libelle FROM axe ORDER BY libelle"):
        k = ("#axe", code)
        proprietes.append({"lien": AXE + code, "nature": "classement", "code": code, "sens": None,
                           "libelle": libelle, "base": "", "calcule": False, "symetrique": False,
                           **_juger(types, propres, tid, famille, k, lambda t, k=k: autres.get((t, k), 0), totaux,
                                  limites, trop(k), minimums, peu(k))})
    place, cases = ",".join("?" * len(_ascendance(types, tid))), _booleens(cx)
    declares = {c for (c,) in cx.execute("SELECT code FROM champ WHERE type_id = ? AND objet_id IS NULL", (tid,))}
    for code, libelle, nature, opts, multiple in cx.execute(  # le champ d'un double type : ligne de son lien
            f"SELECT code, min(libelle), min(nature), min(options), max(multiple) FROM champ WHERE type_id IN ({place}) "
            "AND objet_id IS NULL "
            "AND lien_id IS NULL GROUP BY code "
            "ORDER BY code", _ascendance(types, tid)):
        k = ("#champ", code)
        proprietes.append({"lien": CHAMP + code, "nature": "champ", "code": code, "sens": None,
                           "libelle": libelle, "valeur": nature, "base": "", "calcule": False, "symetrique": False,
                           "declaree": code in declares, "options": json.loads(opts or "[]"), "multiple": bool(multiple),
                           **_juger(types, propres, tid, famille, k, lambda t, k=k: autres.get((t, k), 0), totaux,
                                  limites, trop(k), minimums, peu(k), sans_manque=k in cases)})
    for tr, d in sorted(trs.items(), key=lambda x: x[1]["code"]):
        for sens in (("sortant",) if d["symetrique"] else ("sortant", "entrant")):
            proprietes.append({
                "lien": code_lien(d["code"], sens), "nature": "lien", "code": d["code"], "sens": sens,
                "libelle": (d["libelle_inverse"] or f"{d['libelle']} (inverse)") if sens == "entrant" else d["libelle"],
                "base": d["code"].split(":", 1)[0] if ":" in d["code"] else "",
                "calcule": d["calcule"], "symetrique": d["symetrique"],
                "ou_valeur": valeurs.get((tr, sens), {}).get("nature"),  # double type : « fiches ou date »…
                "ou_valeur_propre": valeurs.get((tr, sens), {}).get("modele") == tid,
                "ou_valeur_fiches": tapees.get((tr, sens), 0),  # le × de « ou date » est refusé dès le clic
                **_juger(types, propres, tid, famille, (tr, sens),
                         lambda t, tr=tr, sens=sens: usages.get((t, tr, sens), 0), totaux, limites, trop((tr, sens)),
                         minimums, peu((tr, sens))),
            })
    from omnipotent import familles, ordre_modele
    famille_, verrou = verrouillees(cx, tid)
    from omnipotent import speciales
    roles_ = speciales.roles(cx)
    for x in proprietes:
        x["speciale"] = speciales.de_la_ligne(x, roles_, trs_id)  # type et filtre verrouillés (Kothor, 20/12)  # règle imposée par la famille : verrouillée (ni ici ni dans un sous-modèle)
        k = ("#axe", x["code"]) if x["nature"] == "classement" else ("#champ", x["code"]) \
            if x["nature"] == "champ" else (trs_id.get(x["code"]), x["sens"])
        x["verrouillee"] = familles.LIBELLES[famille_] if k in verrou else None
        if k in verrou:
            x["propre"], x["imposee"] = None, x["regle"]
    # début et fin de vie d'une Entité (Kothor, 20/12) : la propriété de ce rôle que le modèle déclare est imposée par
    # la famille (🔒, jamais retirée, au plus 1) ; elle garde son nom (Naissance…) ; la racine montre la spéciale
    imposes = speciales.ROLES_IMPOSES.get(famille_, ())
    racine = _ascendance(types, tid)[-1]
    for x in proprietes:
        s_ = x["speciale"]
        if (s_ and s_["code"] in imposes and x["nature"] == "lien" and x["sens"] == "sortant"
                and x["regle"] != "interdit" and (x["propre"] or x["herite_de"] or x["maximum"] is not None)):
            x["speciale_imposee"] = familles.LIBELLES[famille_]
            if x["maximum_impose"] is None or x["maximum_impose"] > 1:
                x["maximum_impose"], x["maximum_impose_de"] = 1, types[racine]["code"]
    if racine == tid:
        proprietes += [speciales.ligne_virtuelle(speciales.PAR_ROLE[r], famille_) for r in imposes]
    from omnipotent import choix, deduites, proprietes_calculees
    proprietes_calculees.lignes(cx, tid, types, proprietes)
    choix.completer_lignes(cx, famille, proprietes)
    deduites.retirer(cx, tid, proprietes, usages)
    parent = types[tid]["parent"]
    return {
        "type": types[tid]["code"],
        "famille": famille_,
        "parent": types[parent]["code"] if parent in types else None,
        "ascendance": [types[t]["code"] for t in _ascendance(types, tid)],
        "sous_types": sorted(types[t]["code"] for t in famille if types[t]["parent"] == tid),
        "fiches": sum(totaux.values()),
        "defauts": sum(x["defauts"] for x in proprietes),
        "regles_en_defaut": sum(1 for x in proprietes if x["defauts"]),
        "liens": proprietes,
        "encart": encart_du_modele(cx, types[tid]["code"]),
        "ordre": ordre_modele.du_modele(cx, tid),
    }


def _condition_lien(sym: bool, sens: str | None) -> str:
    """Condition SQL « la fiche o a ce lien » (paramètre :tr), liens vers la corbeille exclus. ``sens`` « #axe »
    ou « #champ » : la fiche a un classement dans l'axe :tr, une valeur pour le champ :tr."""
    if sens == "#axe":
        return ("EXISTS (SELECT 1 FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
                "WHERE c.objet_id = o.id AND a.code = :tr)")
    if sens == "#champ":
        return ("EXISTS (SELECT 1 FROM valeur v JOIN champ ch ON ch.id = v.champ_id WHERE v.objet_id = o.id "
                "AND ch.code = :tr)")
    from omnipotent.doubles import valeur_sql  # double type : une valeur tapée à la place d'une fiche suffit
    if sym:
        return ("(EXISTS (SELECT 1 FROM relation r JOIN objet x ON x.id = r.cible_id WHERE r.source_id = o.id "
                "AND r.type_relation_id = :tr AND x.supprime_le IS NULL) OR EXISTS (SELECT 1 FROM relation r "
                "JOIN objet x ON x.id = r.source_id WHERE r.cible_id = o.id AND r.type_relation_id = :tr "
                f"AND x.supprime_le IS NULL) OR {valeur_sql(sens, True)})")
    ici, autre = ("source_id", "cible_id") if sens == "sortant" else ("cible_id", "source_id")
    return (f"(EXISTS (SELECT 1 FROM relation r JOIN objet x ON x.id = r.{autre} WHERE r.{ici} = o.id "
            f"AND r.type_relation_id = :tr AND x.supprime_le IS NULL) OR {valeur_sql(sens, True)})")


def _propriete(cx: sqlite3.Connection, cle: str) -> tuple[tuple, str, str, bool]:
    """(clé interne, paramètre :tr, sens pour ``_condition_lien``, symétrique) d'une propriété."""
    k = lire_cle(cx, cle)
    if k[0].startswith("#"):  # classement ou champ : :tr = code de l'axe ou du champ
        return k, k[1], k[0], False
    sym = bool(cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (k[0],)).fetchone()[0])
    return k, k[0], k[1], sym


def _liste(cx: sqlite3.Connection, union: str, params: dict, limite: int) -> dict:
    total = cx.execute(f"SELECT count(*) FROM ({union})", params).fetchone()[0]
    lignes = cx.execute(
        f"SELECT d.id, d.regle, t.code, (SELECT texte FROM nom WHERE objet_id = d.id AND sorte = 'principal' "
        f"ORDER BY id LIMIT 1) AS nom, d.nombre, d.maximum FROM ({union}) d JOIN objet o ON o.id = d.id "
        f"JOIN type t ON t.objet_id = o.type_id ORDER BY nom COLLATE NOCASE LIMIT {int(limite)}", params).fetchall()
    fiches = []
    for r in lignes:
        f = {"id": r[0], "regle": r[1], "type": r[2], "nom": r[3] or r[0]}
        if r[1] == "trop":  # limite « au plus N » dépassée : combien la fiche en a, et la limite
            f.update(nombre=r[4], maximum=r[5])
        elif r[1] == "trop_peu":  # « au moins N » pas atteint
            f.update(nombre=r[4], minimum=r[5])
        fiches.append(f)
    return {"total": total, "fiches": fiches}


def fiches_lien(cx: sqlite3.Connection, type_code: str, lien: str, avec: bool,
                limite: int = LIMITE_FICHES) -> dict:
    """Les fiches du type (sous-types compris) qui ont ce lien (``avec``), ou qui ne l'ont pas : pour voir, avant
    de rendre un lien interdit ou obligatoire, quelles fiches seraient en défaut."""
    types, propres = _types(cx), _regles_propres(cx)
    tid = _type_id(cx, type_code)
    k, tr, sens, sym = _propriete(cx, lien)
    morceaux, params = [], {"tr": tr}
    condition = _condition_lien(sym, sens) if avec else f"NOT {_condition_lien(sym, sens)}"
    par_regle: dict[str, list[str]] = {}
    for t in _descendance(types, tid):
        par_regle.setdefault(_effective(types, propres, t, k)[0], []).append(t)
    for regle_, ids in par_regle.items():
        noms = []
        for i, t in enumerate(ids):
            params[f"{regle_[0]}{i}"] = t
            noms.append(f":{regle_[0]}{i}")
        morceaux.append(f"SELECT o.id, '{regle_}' AS regle, NULL AS nombre, NULL AS maximum FROM objet o "
                        f"WHERE o.supprime_le IS NULL AND o.type_id IN ({','.join(noms)}) AND {condition}")
    return _liste(cx, " UNION ALL ".join(morceaux), params, limite)


def fiches_en_defaut(cx: sqlite3.Connection, type_code: str, lien: str, limite: int = LIMITE_FICHES) -> dict:
    """Les fiches du type (sous-types compris) qui ne respectent pas la règle de ce lien, selon leur type."""
    types, propres = _types(cx), _regles_propres(cx)
    tid = _type_id(cx, type_code)
    k, tr, sens, sym = _propriete(cx, lien)
    par_regle: dict[str, list[str]] = {"interdit": [], "obligatoire": []}
    for t in _descendance(types, tid):
        r_t = _effective(types, propres, t, k)[0]
        if r_t in par_regle and not (r_t == "obligatoire" and k in _booleens(cx)):
            par_regle[r_t].append(t)
    a_le_lien = _condition_lien(bool(sym), sens)
    morceaux, params = [], {"tr": tr}
    for regle_, ids in par_regle.items():
        if not ids:
            continue
        noms = []
        for i, t in enumerate(ids):
            params[f"{regle_[0]}{i}"] = t
            noms.append(f":{regle_[0]}{i}")
        condition = a_le_lien if regle_ == "interdit" else f"NOT {a_le_lien}"
        morceaux.append(f"SELECT o.id, '{regle_}' AS regle, NULL AS nombre, NULL AS maximum FROM objet o "
                        f"WHERE o.supprime_le IS NULL AND o.type_id IN ({','.join(noms)}) AND {condition}")
    limites = _limites_propres(cx)
    n_sql = _nombre_sql(bool(sym), sens)
    for i, t in enumerate(_descendance(types, tid)):  # limite « au plus N » dépassée (selon le type de la fiche)
        maxi = _limite(types, limites, t, k)[0]
        if maxi is None or _effective(types, propres, t, k)[0] == "interdit":
            continue
        params[f"lt{i}"], params[f"lm{i}"] = t, maxi
        morceaux.append(f"SELECT o.id, 'trop' AS regle, {n_sql} AS nombre, :lm{i} AS maximum FROM objet o "
                        f"WHERE o.supprime_le IS NULL AND o.type_id = :lt{i} AND {n_sql} > :lm{i}")
    minimums = _limites_propres(cx, "minimum")
    for i, t in enumerate(_descendance(types, tid)):  # « au moins N » pas atteint (sans compter les « 0 »)
        mini = _minimum(types, propres, minimums, t, k)[0]
        if mini <= 1:
            continue
        params[f"pt{i}"], params[f"pm{i}"] = t, mini
        morceaux.append(f"SELECT o.id, 'trop_peu' AS regle, {n_sql} AS nombre, :pm{i} AS maximum FROM objet o "
                        f"WHERE o.supprime_le IS NULL AND o.type_id = :pt{i} AND {n_sql} BETWEEN 1 AND :pm{i} - 1")
    if not morceaux:
        return {"total": 0, "fiches": []}
    return _liste(cx, " UNION ALL ".join(morceaux), params, limite)


def defauts_fiche(cx: sqlite3.Connection, objet: str) -> list[dict]:
    """Ce qui, dans cette fiche, ne respecte pas le modèle de son type (règles et bornes héritées comprises) :
    propriété obligatoire absente (``regle`` « obligatoire »), propriété interdite présente (« interdit »), plus
    que « au plus N » (« trop »), moins que « au moins N » (« trop_peu »). Chaque défaut : ``propriete`` (clé),
    ``libelle``, ``regle``, ``nombre`` (combien la fiche en a), ``borne`` (le N, ou None), ``modele`` (code du
    modèle qui pose la règle), ``modele_libelle`` et ``message`` (phrase prête à afficher). S'y ajoutent les
    écarts de forme d'un événement (date ou événement de début, fin ou « en cours » : omnipotent/formes.py).
    Ordre : par libellé."""
    from omnipotent import formes
    res = _defauts_regles(cx, objet)
    res += formes.defauts(cx, objet, {d["propriete"] for d in res})  # date ou début, fin ou « en cours »
    from omnipotent import tags
    res += tags.defauts(cx, objet)  # tag interdit par le modèle
    return sorted(res, key=lambda d: (d["libelle"].casefold(), d["propriete"]))


def _defauts_regles(cx: sqlite3.Connection, objet: str) -> list[dict]:
    r = cx.execute("SELECT type_id FROM objet WHERE id=?", (objet,)).fetchone()
    if not r or not r[0]:
        return []
    types = _types(cx)
    tid = r[0]
    if tid not in types:
        return []
    propres, trs = _regles_propres(cx), _types_relation(cx)
    limites, minimums = _limites_propres(cx), _limites_propres(cx, "minimum")
    ascendance = _ascendance(types, tid)
    cles = {k for t in ascendance for k in [*propres.get(t, {}), *limites.get(t, {})]}
    if not cles:
        return []
    from omnipotent.edition import libelles_types
    noms = libelles_types(cx)
    nom = lambda t: noms.get(types[t]["code"], types[t]["code"])
    res, cases = [], _booleens(cx)
    for k in cles:
        texte = texte_cle(trs, k)
        if not texte:
            continue
        regle_, ou = _effective(types, propres, tid, k)
        maxi, ou_maxi = _limite(types, limites, tid, k)
        mini, ou_mini = _minimum(types, propres, minimums, tid, k)
        if regle_ == PAR_DEFAUT and maxi is None:
            continue
        n = nombre(cx, objet, k)
        libelle = libelle_propriete(cx, texte)
        if regle_ == "interdit" and n:
            defaut, borne, ou_ = "interdit", None, ou
            message = f"« {libelle} » : interdit, la fiche en a {n}"
        elif regle_ == "obligatoire" and not n and k in cases:
            continue  # case à cocher vide : « non »
        elif regle_ == "obligatoire" and not n:
            defaut, borne, ou_ = "obligatoire", (mini if mini > 1 else None), ou
            message = f"« {libelle} » : " + (f"au moins {mini}" if mini > 1 else "obligatoire") + ", la fiche n'en a pas"
        elif regle_ == "obligatoire" and n < mini:
            defaut, borne, ou_ = "trop_peu", mini, ou_mini or ou
            message = f"« {libelle} » : au moins {mini}, la fiche en a {n}"
        elif regle_ != "interdit" and maxi is not None and n > maxi:
            defaut, borne, ou_ = "trop", maxi, ou_maxi
            message = f"« {libelle} » : au plus {maxi}, la fiche en a {n}"
        else:
            continue
        res.append({"propriete": texte, "libelle": libelle, "regle": defaut, "nombre": n, "borne": borne,
                    "modele": types[ou_]["code"] if ou_ else types[tid]["code"],
                    "modele_libelle": nom(ou_ or tid), "message": message})
    return res


def obligatoires_fiche(cx: sqlite3.Connection, objet: str) -> list[dict]:
    """Les propriétés obligatoires du modèle de cette fiche (règles héritées comprises), remplies ou non : la fiche
    les montre même vides, pour qu'on voie quoi remplir. Chacune : ``propriete`` (clé : « code », « ~code »,
    « axe:code », « champ:code »), ``nature`` (« lien », « inverse », « axe », « champ »), ``code`` (sans
    préfixe), ``libelle``, ``nombre`` (combien la fiche en a), ``minimum`` (le « au moins N », 1 au moins),
    ``manque`` (moins que le minimum), ``modele`` et ``modele_libelle`` (qui pose la règle). Ordre : par libellé."""
    r = cx.execute("SELECT type_id FROM objet WHERE id=?", (objet,)).fetchone()
    types = _types(cx)
    if not r or r[0] not in types:
        return []
    tid = r[0]
    propres, trs, minimums = _regles_propres(cx), _types_relation(cx), _limites_propres(cx, "minimum")
    cles = {k for t in _ascendance(types, tid) for k in propres.get(t, {})}
    from omnipotent.edition import libelles_types
    noms = libelles_types(cx)
    res = []
    for k in cles:
        texte = texte_cle(trs, k)
        regle_, ou = _effective(types, propres, tid, k)
        if not texte or regle_ != "obligatoire":
            continue
        mini = _minimum(types, propres, minimums, tid, k)[0]
        n = nombre(cx, objet, k)
        if texte.startswith(AXE):
            nature, code = "axe", texte[len(AXE):]
        elif texte.startswith(CHAMP):
            nature, code = "champ", texte[len(CHAMP):]
        elif texte.startswith(INVERSE):
            nature, code = "inverse", texte[len(INVERSE):]
        else:
            nature, code = "lien", texte
        res.append({"propriete": texte, "nature": nature, "code": code, "libelle": libelle_propriete(cx, texte),
                    "nombre": n, "minimum": mini, "manque": n < mini, "modele": types[ou]["code"],
                    "modele_libelle": noms.get(types[ou]["code"], types[ou]["code"])})
    return sorted(res, key=lambda d: (d["libelle"].casefold(), d["propriete"]))


def deduire(cx: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Règles de départ déduites des fiches, pour les types racines qui n'ont encore aucune règle : un lien que
    des fiches du type (sous-types compris) ont déjà est facultatif, un lien qu'aucune n'a est interdit.
    Rien n'est obligatoire. Renvoie {type: {lien: règle}} sans rien écrire (voir ``Edition.deduire_regles``)."""
    types, propres, trs = _types(cx), _regles_stockees(cx), _types_relation(cx)
    res: dict[str, dict[str, str]] = {}
    for tid, d in sorted(types.items(), key=lambda x: x[1]["code"]):
        if d["parent"] or propres.get(tid):
            continue
        famille = _descendance(types, tid)
        if not sum(_totaux(cx, famille).values()):
            continue  # type sans fiche : rien à déduire
        usages = _usages(cx, famille)
        utilises = {(tr, sens) for (_, tr, sens), n in usages.items() if n}
        regles, verrou = {}, verrouillees(cx, tid)[1]
        for tr, x in trs.items():
            for sens in (("sortant",) if x["symetrique"] else ("sortant", "entrant")):
                if (tr, sens) not in verrou:  # la famille la donne déjà
                    regles[code_lien(x["code"], sens)] = "facultatif" if (tr, sens) in utilises else "interdit"
        res[d["code"]] = regles
    return res


# -- encart --------------------------------------------------------------------------------------------
# L'encart d'un modèle (colonne ``type.encart``, liste JSON) dit quelles propriétés vont dans l'encart de ses
# fiches, et dans quel ordre ; le reste va dans le corps de la page. Un sous-modèle sans encart à lui prend
# celui du plus proche parent ; dès qu'on le change, il a le sien (« ↺ » le rend au parent).
# Une entrée désigne une propriété du modèle (``lien``, ``inverse``, ``axe``, ``champ``) ou une ligne calculée
# (``sorte``) ; ``libelle``, ``max`` (lignes visibles) et ``compte`` (nombre de fiches seulement) sont gardés.
SORTE = "sorte:"
# tables où un modèle a ses réglages (``modele --fondre`` les vide sur le modèle fondu)
TABLES_DE_MODELE = ("type_relation_admis", "axe_type", "regle_lien", "regle_propriete", "limite_propriete", "cible_lien")
# propriétés calculées (Kothor, 20/12, PR 8) : table ``propriete_calculee`` ; leur nom par défaut. L'encart les montre
# par la clé « sorte:<calcul> » ; « Modèle » (le modèle de la fiche) n'est plus une ligne de l'encart.
LIGNES_CALCULEES = {"periode": "Date", "duree": "Durée"}  # voir edition.encart
AXE_UNIVERS = "univers"  # rangé comme une ligne « univers » (avec les pastilles et l'héritage des lignes)


def cle_entree(e: dict) -> str | None:
    """Clé de propriété (« code », « ~code », « axe:code », « champ:code », « sorte:… ») d'une entrée d'encart."""
    if "lien" in e:
        return e["lien"]
    if "inverse" in e:
        return INVERSE + e["inverse"]
    if "axe" in e:
        return AXE + e["axe"]
    if "champ" in e:
        return CHAMP + e["champ"]
    if e.get("sorte") == AXE_UNIVERS:
        return AXE + AXE_UNIVERS
    if e.get("sorte"):
        return SORTE + e["sorte"]
    return None


def hors_encart(e: dict) -> bool:
    """Une entrée d'encart d'avant les propriétés (Kothor, 20/12) : un tag (« Sorte », « Forme ») ou l'univers (toujours
    en tête de l'encart des fiches, à part). Ignorée à la lecture, refusée à l'écriture, retirée par la conversion."""
    return "axe" in e or e.get("sorte") == AXE_UNIVERS


def entree_cle(cle: str) -> dict:
    """Inverse de ``cle_entree`` (sans libellé)."""
    if cle == AXE + AXE_UNIVERS:
        return {"sorte": AXE_UNIVERS}
    for prefixe, nom in ((SORTE, "sorte"), (AXE, "axe"), (CHAMP, "champ"), (INVERSE, "inverse")):
        if cle.startswith(prefixe):
            return {nom: cle[len(prefixe):]}
    return {"lien": cle}


def encart_propre(cx: sqlite3.Connection, type_id: str) -> list[dict] | None:
    r = cx.execute("SELECT encart FROM type WHERE objet_id=?", (type_id,)).fetchone()
    return json.loads(r[0]) if r and r[0] is not None else None


def encart_effectif(cx: sqlite3.Connection, type_id: str) -> tuple[list[dict], str | None]:
    """(entrées de l'encart du type, id du modèle qui le définit ; None : aucun encart dans l'ascendance)."""
    for t in _ascendance(_types(cx), type_id):
        e = encart_propre(cx, t)
        if e is not None:
            return e, t
    return [], None


def libelle_propriete(cx: sqlite3.Connection, cle: str, type_id: str | None = None) -> str:
    """Nom d'une propriété tel que l'écran des modèles l'affiche (``type_id`` : le nom qu'a une propriété calculée
    dans ce modèle)."""
    if cle.startswith(SORTE):
        calcul = cle[len(SORTE):]
        from omnipotent import proprietes_calculees
        if type_id and calcul in (c := proprietes_calculees.effectives(cx, type_id)):
            return c[calcul][0]
        return LIGNES_CALCULEES.get(calcul, calcul)
    if cle.startswith(AXE):
        r = cx.execute("SELECT libelle FROM axe WHERE code=?", (cle[len(AXE):],)).fetchone()
        return r[0] if r else cle[len(AXE):].capitalize()
    if cle.startswith(CHAMP):
        r = cx.execute("SELECT min(libelle) FROM champ WHERE code=?", (cle[len(CHAMP):],)).fetchone()
        return r[0] if r and r[0] else cle[len(CHAMP):]
    return libelle_lien(cx, cle)


def encart_du_modele(cx: sqlite3.Connection, type_code: str) -> dict:
    """L'encart d'un modèle pour l'écran des modèles : ses lignes dans l'ordre ({cle, libelle, propriete}) et
    d'où il vient (``herite_de`` : code du modèle parent qui le définit, None s'il est propre au modèle)."""
    tid = _type_id(cx, type_code)
    types = _types(cx)

    def lignes_de(entrees):
        lignes = []
        for e in entrees:
            cle = None if hors_encart(e) else cle_entree(e)
            if cle:
                nom = libelle_propriete(cx, cle, tid)
                lien = "lien" in e or "inverse" in e
                ligne = {"cle": cle, "libelle": e.get("libelle") or nom, "propriete": nom, "lien": lien}
                if lien:  # ce que la ligne montre de chaque fiche liée (None : l'affichage par défaut)
                    ligne["details"] = e.get("details")
                lignes.append(ligne)
        return lignes

    entrees, ou = encart_effectif(cx, tid)
    res = {"lignes": lignes_de(entrees), "propre": ou == tid, "couverts": couverts(cx, entrees),
           "herite_de": types[ou]["code"] if ou and ou != tid else None}
    parent = types[tid]["parent"]
    if parent:  # ce que « Reprendre celui du parent » donnerait, pour le montrer avant « Enregistrer »
        entrees_p, ou_p = encart_effectif(cx, parent)
        res["du_parent"] = {"lignes": lignes_de(entrees_p), "herite_de": types[ou_p]["code"] if ou_p else None}
    return res


def nouvel_encart(cx: sqlite3.Connection, type_id: str, lignes: list) -> list[dict]:
    """Entrées d'encart pour ces lignes (clés, ou {cle, libelle?}), dans cet ordre. Le libellé, ``max`` et
    ``compte`` d'une ligne déjà dans l'encart (du modèle ou hérité) sont gardés. Refuse une propriété inconnue,
    une ligne en double, ou une propriété que le modèle interdit."""
    avant = {cle_entree(e): e for e in encart_effectif(cx, type_id)[0]}
    types, propres = _types(cx), _regles_propres(cx)
    res, vues = [], set()
    for x in lignes:
        cle, libelle = (x, None) if isinstance(x, str) else (x.get("cle", ""), x.get("libelle"))
        cle = cle.strip()
        if cle in vues:
            raise ErreurModele(f"« {cle} » est deux fois dans l'encart")
        vues.add(cle)
        if cle == AXE + AXE_UNIVERS:
            raise ErreurModele("l'univers est toujours en tête de l'encart des fiches : il ne se coche pas")
        if cle.startswith(AXE):
            raise ErreurModele(f"« {libelle_propriete(cx, cle)} » est un tag : il est sur la ligne « Tags » de la "
                               "fiche, pas dans l'encart")
        if cle.startswith(SORTE):
            from omnipotent import proprietes_calculees
            if cle[len(SORTE):] not in (c := proprietes_calculees.effectives(cx, type_id)):
                raise ErreurModele(f"« {cle} » n'est pas une propriété calculée de ce modèle"
                                   + (f" (il a : {', '.join(SORTE + k for k in sorted(c))})" if c else ""))
        else:
            k = lire_cle(cx, cle)
            cle = texte_cle(_types_relation(cx), k) or cle  # orthographe exacte du code
            if _effective(types, propres, type_id, k)[0] == "interdit":
                raise ErreurModele(f"« {libelle_propriete(cx, cle)} » est interdit dans ce modèle : "
                                   "pas dans l'encart")
        e = dict(avant.get(cle) or entree_cle(cle))
        e["libelle"] = (libelle or "").strip() or e.get("libelle") or libelle_propriete(cx, cle, type_id)
        details = ... if isinstance(x, str) else x.get("details", ...)
        if details is not ...:
            if not ("lien" in e or "inverse" in e):
                raise ErreurModele(f"« {e['libelle']} » n'est pas un lien : rien à détailler")
            if details is None:  # retour à l'affichage par défaut
                e.pop("details", None)
            else:
                e["details"] = [_cle_detail(cx, d) for d in details]
        res.append(e)
    return res


# -- ce qu'une ligne de lien montre de chaque fiche liée (« Naissance » : sa date et son lieu) -------------
NOM = "nom"  # le nom de la fiche liée


def _cle_detail(cx: sqlite3.Connection, d: str) -> str:
    d = d.strip()
    if d == NOM:
        return d
    return texte_cle(_types_relation(cx), lire_cle(cx, d)) or d


def details_par_defaut(cx: sqlite3.Connection, e: dict) -> list[str]:
    """Ce qu'une ligne de lien montre sans réglage : pour un lien daté (naissance, apparition…), la date de
    l'événement et son lieu ; sinon le nom de la fiche liée (voir ``edition.encart``)."""
    if "lien" in e:
        r = cx.execute("SELECT role_temps FROM type_relation WHERE code=?", (e["lien"],)).fetchone()
        if r and r[0] in ("debut", "fin"):
            return [CHAMP + "début"] + [x[0] for x in cx.execute(
                "SELECT code FROM type_relation WHERE role_temps = 'lieu' ORDER BY code")]
    return [NOM]


def details_effectifs(cx: sqlite3.Connection, e: dict) -> list[str]:
    return e["details"] if e.get("details") is not None else details_par_defaut(cx, e)


def couverts(cx: sqlite3.Connection, entrees: list[dict]) -> dict[str, str]:
    """{propriété: libellé de la ligne qui la montre déjà} : un lien calculé « A puis B » (« Lieu de naissance » =
    le lieu de la naissance) est déjà dans l'encart si la ligne A y montre B. Pour ne pas le cocher deux fois."""
    lignes = {cle_entree(e): e for e in entrees if "lien" in e}
    res = {}
    for code, calcul in cx.execute("SELECT code, calcul FROM type_relation WHERE calcul IS NOT NULL"):
        chemin = json.loads(calcul)
        if len(chemin) == 2 and chemin[0] in lignes and chemin[1] in details_effectifs(cx, lignes[chemin[0]]):
            res[code] = lignes[chemin[0]].get("libelle") or chemin[0]
    return res


def modele_cible(cx: sqlite3.Connection, type_id: str, cle: str) -> str | None:
    """Le modèle des fiches qu'un lien relie aux fiches de ce modèle (sous-modèles compris) : le plus proche
    modèle commun des fiches réellement liées (« Naissance » : le modèle Naissance). None : aucune fiche liée."""
    types = _types(cx)
    k = lire_cle(cx, cle)
    if k[0].startswith("#"):
        return None
    ici, autre = ("source_id", "cible_id") if k[1] == "sortant" else ("cible_id", "source_id")
    famille = _descendance(types, type_id)
    place = ",".join("?" * len(famille))
    cibles = [r[0] for r in cx.execute(
        f"SELECT DISTINCT x.type_id FROM relation r JOIN objet o ON o.id = r.{ici} JOIN objet x ON x.id = r.{autre} "
        f"WHERE r.type_relation_id = ? AND o.type_id IN ({place}) AND x.supprime_le IS NULL", (k[0], *famille))]
    if not cibles:
        return None
    commun = _ascendance(types, cibles[0])
    for t in cibles[1:]:
        chaine = set(_ascendance(types, t))
        commun = [x for x in commun if x in chaine]
    return commun[0] if commun else None


def _usages_lies(cx: sqlite3.Connection, type_id: str, cle: str) -> tuple[int, dict[str, int]]:
    """(nombre de fiches liées par ce lien aux fiches du modèle, {propriété: combien d'entre elles l'ont})."""
    types = _types(cx)
    k = lire_cle(cx, cle)
    ici, autre = ("source_id", "cible_id") if k[1] == "sortant" else ("cible_id", "source_id")
    famille = _descendance(types, type_id)
    place = ",".join("?" * len(famille))
    cx.execute("DROP TABLE IF EXISTS temp.lies")
    cx.execute(f"CREATE TEMP TABLE lies AS SELECT DISTINCT r.{autre} AS id FROM relation r JOIN objet o ON o.id = r.{ici} "
               f"JOIN objet x ON x.id = r.{autre} WHERE r.type_relation_id = ? AND o.type_id IN ({place}) "
               "AND x.supprime_le IS NULL", (k[0], *famille))
    n = cx.execute("SELECT count(*) FROM lies").fetchone()[0]
    res: dict[str, int] = {}
    for code, sym, m in cx.execute(
            "SELECT t.code, t.symetrique, count(DISTINCT r.source_id) FROM relation r JOIN lies l ON l.id = r.source_id "
            "JOIN type_relation t ON t.id = r.type_relation_id GROUP BY t.id"):
        res[code] = m
    for code, sym, m in cx.execute(
            "SELECT t.code, t.symetrique, count(DISTINCT r.cible_id) FROM relation r JOIN lies l ON l.id = r.cible_id "
            "JOIN type_relation t ON t.id = r.type_relation_id GROUP BY t.id"):
        if sym:
            res[code] = max(res.get(code, 0), m)
        else:
            res[INVERSE + code] = m
    for code, m in cx.execute("SELECT c.code, count(DISTINCT v.objet_id) FROM valeur v JOIN lies l ON l.id = v.objet_id "
                              "JOIN champ c ON c.id = v.champ_id AND c.objet_id IS NULL GROUP BY c.code"):
        res[CHAMP + code] = m
    for code, m in cx.execute("SELECT a.code, count(DISTINCT c.objet_id) FROM classement c JOIN lies l ON l.id = c.objet_id "
                              "JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id GROUP BY a.code"):
        res[AXE + code] = m
    cx.execute("DROP TABLE lies")
    return n, res


def details_ligne(cx: sqlite3.Connection, type_code: str, cle: str) -> dict:
    """Pour déplier une ligne de lien de l'encart : le modèle des fiches liées et ses propriétés à choisir
    (les obligatoires d'abord, puis les facultatives que des fiches ont ; jamais les interdites), et celles
    que la ligne montre aujourd'hui."""
    tid = _type_id(cx, type_code)
    types = _types(cx)
    entrees = encart_effectif(cx, tid)[0]
    e = next((x for x in entrees if cle_entree(x) == cle), None) or entree_cle(cle)
    choisis = details_effectifs(cx, e)
    cible = modele_cible(cx, tid, cle)
    proprietes = [{"cle": NOM, "libelle": "Nom de la fiche liée", "regle": "obligatoire", "fiches": None}]
    autres = []
    if cible:
        from omnipotent.edition import libelles_types
        n_lies, usages = _usages_lies(cx, tid, cle)
        propres, trs = _regles_propres(cx), _types_relation(cx)
        candidates = set(usages) | {c for c in choisis if c != NOM}
        candidates |= {texte_cle(trs, k) for t in _ascendance(types, cible) for k, r in propres.get(t, {}).items()
                       if r == "obligatoire"} - {None}
        rang = {"obligatoire": 0, "facultatif": 1}
        liste = []
        for c in candidates:
            try:
                regle_ = _effective(types, propres, cible, lire_cle(cx, c))[0]
            except ErreurModele:
                continue
            if regle_ in rang:
                liste.append({"lien": c, "regle": regle_, "libelle": libelle_propriete(cx, c)})
        for p in sorted(liste, key=lambda p: (rang[p["regle"]], -usages.get(p["lien"], 0), p["libelle"])):
            d = {"cle": p["lien"], "libelle": p["libelle"], "regle": p["regle"], "fiches": usages.get(p["lien"], 0)}
            # les fiches liées l'ont souvent (une sur dix au moins), ou elle est obligatoire ou déjà choisie
            courante = p["regle"] == "obligatoire" or p["lien"] in choisis or 10 * d["fiches"] >= max(n_lies, 1)
            (proprietes if courante else autres if d["fiches"] else []).append(d)
        nom_cible = libelles_types(cx).get(types[cible]["code"], types[cible]["code"])
    else:
        nom_cible = None
    return {"cle": cle, "modele": nom_cible, "proprietes": proprietes, "autres": autres, "choisis": choisis,
            "par_defaut": e.get("details") is None, "defaut": details_par_defaut(cx, e)}
