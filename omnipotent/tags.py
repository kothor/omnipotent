"""Tags : les termes de classement (« sorte:Guerre », « cadre:Histoire »…), sauf les univers, qui restent à part.

Un tag se pose sur une fiche (un classement, comme avant) ou sur un **modèle** :

- **obligatoire** : le modèle, ses sous-modèles et toutes leurs fiches ont le tag, sans rien écrire sur les fiches
  (la bataille de Waterloo est de l'Histoire parce que son modèle l'est) ;
- **interdit** : aucune fiche du modèle ne peut l'avoir ;
- **facultatif** : chaque fiche choisit (c'est le cas sans règle).

Un sous-modèle hérite des tags de ses parents et peut seulement durcir (un tag obligatoire ou interdit chez le
parent le reste). Un tag dit aussi avec quels autres tags il va dans un modèle : **obligatoire** (le modèle qui le
reçoit reçoit aussi l'autre), **interdit** (les deux ne vont pas ensemble dans un modèle), **facultatif** (permis,
dit explicitement). Tables ``tag_modele`` et ``tag_regle`` (migration 0015).
"""

import sqlite3
import unicodedata

from omnipotent.organisation import AXE_UNIVERS

AXE_MODELE = "modele"  # l'axe des tags de modèle (un par modèle, réservé à lui et à ses héritiers)

REGLES = ("obligatoire", "facultatif", "interdit")


class ErreurTag(ValueError):
    pass


# -- noms -------------------------------------------------------------------------------------------
def tag_id(cx: sqlite3.Connection, ref: str) -> str:
    """Le nom seul d'un tag (« Guerre » : plus de racines, Kothor 18/12 ; majuscules et accents ignorés), ou encore
    « axe:terme » (code de l'axe, libellé ou synonyme du terme) → id du terme ; ErreurTag sinon. Les univers ne
    sont pas des tags."""
    ref = " ".join((ref or "").split())
    trouve = par_nom(cx, ref)
    if trouve:
        return trouve
    if ":" not in ref:
        raise ErreurTag(f"tag inconnu : « {ref} » (créer : « terme \"{ref}\" --creer »)")
    axe, libelle = (x.strip() for x in ref.split(":", 1))
    if axe.casefold() == AXE_UNIVERS:
        raise ErreurTag("les univers ne sont pas des tags (ils restent à part)")
    r = cx.execute(
        "SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? COLLATE NOCASE AND (t.libelle = ? "
        "COLLATE NOCASE OR t.id IN (SELECT terme_id FROM synonyme WHERE texte = ? COLLATE NOCASE))",
        (axe, libelle, libelle)).fetchone()
    if not r:
        raise ErreurTag(f"tag inconnu : « {ref} » (créer : « terme \"{libelle}\" --creer »)")
    return r[0]


def cle_de_nom(texte: str) -> str:
    """Ce qui compare deux noms de tags : sans majuscules, sans accents, espaces réduits (« Âge » = « age »)."""
    sans = unicodedata.normalize("NFKD", (texte or "").casefold())
    return " ".join("".join(c for c in sans if not unicodedata.combining(c)).split())


def nom_pris(cx: sqlite3.Connection, libelle: str, sauf: str | None = None) -> str | None:
    """Tous les tags ont un nom différent (Kothor, 18/12), majuscules et accents ignorés, tags racines et tags des
    modèles compris (les univers ne sont pas des tags). Renvoie le nom du tag qui porte déjà ``libelle`` (autre
    que ``sauf``, id d'un terme ou d'un axe), sinon None."""
    cle = cle_de_nom(libelle)
    for tid, lib in cx.execute(
            "SELECT t.id, t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code != ? COLLATE NOCASE "
            "UNION ALL SELECT id, libelle FROM axe WHERE code != ? COLLATE NOCASE "
            # une racine devenue tag (``racines_en_tags``) n'est plus qu'un rangement : son nom est celui du tag
            "AND NOT EXISTS (SELECT 1 FROM terme t WHERE t.id = 'terme:tags:' || axe.libelle)",
            (AXE_UNIVERS, AXE_UNIVERS)):
        if tid != sauf and cle_de_nom(lib) == cle:
            return lib
    return None


def par_nom(cx: sqlite3.Connection, libelle: str) -> str | None:
    """Le tag qui porte ce nom (majuscules et accents ignorés, comme ``nom_pris`` ; les univers ne sont pas des
    tags), ou None : depuis la fin des racines (Kothor, 18/12), un tag se désigne par son nom seul."""
    cle = cle_de_nom(libelle)
    for tid, lib in cx.execute("SELECT t.id, t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id "
                               "WHERE a.code != ? COLLATE NOCASE", (AXE_UNIVERS,)):
        if cle_de_nom(lib) == cle:
            return tid
    return None


def nom(cx: sqlite3.Connection, terme_id: str) -> str:
    """id du terme → « axe:Libellé »."""
    r = cx.execute("SELECT a.code, t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id WHERE t.id=?",
                   (terme_id,)).fetchone()
    return f"{r[0]}:{r[1]}" if r else terme_id


# -- règles entre tags ------------------------------------------------------------------------------
def regles_entre(cx: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """{tag: {autre tag: règle}}."""
    res: dict[str, dict[str, str]] = {}
    for t, autre, regle in cx.execute("SELECT terme_id, autre_id, regle FROM tag_regle"):
        res.setdefault(t, {})[autre] = regle
    return res


def entrainements(cx: sqlite3.Connection) -> dict:
    """Pour l'écran (chaînes de tags recalculées avant d'enregistrer) : {entraine: {tag: [tags qu'il entraîne]},
    noms: {tag: nom}}."""
    entraine: dict[str, list[str]] = {}
    for t, autre in cx.execute("SELECT terme_id, autre_id FROM tag_regle WHERE regle = 'obligatoire'"):
        entraine.setdefault(t, []).append(autre)
    ids = set(entraine) | {a for v in entraine.values() for a in v}
    return {"entraine": entraine, "noms": {k: nom_court(cx, k) for k in ids}}


def avec_les_obligatoires(cx: sqlite3.Connection, tags: set[str], regles: dict | None = None) -> set[str]:
    """Les tags, plus ceux qu'ils rendent obligatoires (de proche en proche)."""
    regles = regles_entre(cx) if regles is None else regles
    res, a_voir = set(tags), list(tags)
    while a_voir:
        for autre, regle in regles.get(a_voir.pop(), {}).items():
            if regle == "obligatoire" and autre not in res:
                res.add(autre)
                a_voir.append(autre)
    return res


def qui_entrainent(cx: sqlite3.Connection, terme_id: str, regles: dict | None = None) -> set[str]:
    """Le tag, plus ceux qui l'entraînent de proche en proche (A entraîne B qui entraîne ``terme_id``)."""
    regles = regles_entre(cx) if regles is None else regles
    res, a_voir = {terme_id}, [terme_id]
    while a_voir:
        k = a_voir.pop()
        for a, autres in regles.items():
            if autres.get(k) == "obligatoire" and a not in res:
                res.add(a)
                a_voir.append(a)
    return res


def incompatibles(cx: sqlite3.Connection, tags: set[str], regles: dict | None = None) -> list[tuple[str, str]]:
    """Paires (a, b) de ces tags qui ne vont pas ensemble (a interdit b)."""
    regles = regles_entre(cx) if regles is None else regles
    return sorted((a, b) for a in tags for b, regle in regles.get(a, {}).items() if regle == "interdit" and b in tags)


# -- tags des modèles -------------------------------------------------------------------------------
def _arbre(cx: sqlite3.Connection) -> dict[str, str | None]:
    return dict(cx.execute("SELECT objet_id, parent_id FROM type").fetchall())


def _ascendance(arbre: dict, tid: str) -> list[str]:
    chaine = []
    while tid and tid not in chaine and tid in arbre:
        chaine.append(tid)
        tid = arbre[tid]
    return chaine


def propres(cx: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """{modèle: {tag: règle}} : posés sur chaque modèle, sans héritage, plus le tag du modèle lui-même (obligatoire,
    jamais stocké dans tag_modele)."""
    res: dict[str, dict[str, str]] = {}
    for t, terme, regle in cx.execute("SELECT type_id, terme_id, regle FROM tag_modele"):
        res.setdefault(t, {})[terme] = regle
    for t, terme in tags_de_modeles(cx).items():
        res.setdefault(t, {})[terme] = "obligatoire"
    return res


def tags_de_modeles(cx: sqlite3.Connection) -> dict[str, str]:
    """{modèle: son tag} (Kothor, 16/12 : chaque modèle a son propre tag, du même nom, donné d'office à lui et à
    ses héritiers, réservé à eux)."""
    return dict(cx.execute("SELECT modele_id, id FROM terme WHERE modele_id IS NOT NULL"))


def modele_du_tag(cx: sqlite3.Connection, terme_id: str) -> str | None:
    """Le code du modèle dont c'est le tag, ou None pour un tag ordinaire."""
    r = cx.execute("SELECT t.code FROM terme x JOIN type t ON t.objet_id = x.modele_id WHERE x.id = ?",
                   (terme_id,)).fetchone()
    return r[0] if r else None


def du_modele(cx: sqlite3.Connection, type_id: str, propres_: dict | None = None,
              regles: dict | None = None, arbre: dict | None = None) -> dict[str, tuple[str, str | None]]:
    """{tag: (règle, modèle qui la pose ; None : rendu obligatoire par un autre tag)} qui s'appliquent au modèle :
    la règle du plus proche modèle de son ascendance, plus les tags que ses tags obligatoires rendent
    obligatoires."""
    propres_ = propres(cx) if propres_ is None else propres_
    arbre = _arbre(cx) if arbre is None else arbre
    res: dict[str, tuple[str, str | None]] = {}
    for t in _ascendance(arbre, type_id):
        for terme, regle in propres_.get(t, {}).items():
            res.setdefault(terme, (regle, t))
    obligatoires = {k for k, (r, _) in res.items() if r == "obligatoire"}
    for k in avec_les_obligatoires(cx, obligatoires, regles) - obligatoires:
        res[k] = ("obligatoire", None)
    return res


def lignes_modele(cx: sqlite3.Connection, type_id: str) -> list[dict]:
    """Les tags obligatoires d'un modèle, pour sa page : {id, libelle, chemin (« Nature › Histoire »), propre (posé
    sur ce modèle), herite_de (code du modèle parent qui le pose), entraine_par (libellé du tag qui le donne),
    attache (collé au précédent : il est entraîné par un tag de la même chaîne)}. Ordre : chaque tag posé ou hérité,
    suivi des tags qu'il entraîne de proche en proche (Kothor, 16/12 : la chaîne se touche)."""
    regles = regles_entre(cx)
    d = du_modele(cx, type_id, propres(cx), regles)
    codes = dict(cx.execute("SELECT objet_id, code FROM type"))
    origines = {k: (ou == type_id, codes.get(ou) if ou != type_id else None)
                for k, (r, ou) in d.items() if r == "obligatoire" and ou is not None}
    res = _lignes(cx, origines, regles)
    sien = tags_de_modeles(cx).get(type_id)
    for x in res:  # son propre tag (rouge) : ni posé ici à la main, ni retirable
        x["modele"] = x["id"] == sien
        if x["modele"]:
            x["propre"] = False
    return res


def lignes_fiche(cx: sqlite3.Connection, objet: str) -> list[dict]:
    """Les tags d'une fiche, en chaînes comme sur la page d'un modèle (Kothor, 16/12) : propre = posé à la main sur
    la fiche (classement non calculé), herite_de = code du modèle (le sien ou un parent) qui le rend obligatoire,
    puis les tags qu'ils entraînent."""
    regles = regles_entre(cx)
    tid = cx.execute("SELECT type_id FROM objet WHERE id = ?", (objet,)).fetchone()
    codes = dict(cx.execute("SELECT objet_id, code FROM type"))
    origines: dict[str, tuple[bool, str | None]] = {}
    if tid and tid[0]:
        for k, (r, ou) in du_modele(cx, tid[0], None, regles).items():
            if r == "obligatoire" and ou is not None:
                origines[k] = (False, codes.get(ou))
    for (k,) in cx.execute("SELECT c.terme_id FROM classement c JOIN terme t ON t.id = c.terme_id "
                           "JOIN axe a ON a.id = t.axe_id WHERE c.objet_id = ? AND a.code != 'univers' "
                           "AND c.provenance IS NOT 'calculé'", (objet,)):
        origines[k] = (True, origines.get(k, (False, None))[1])
    return _lignes(cx, origines, regles)


def _lignes(cx: sqlite3.Connection, origines: dict[str, tuple[bool, str | None]], regles: dict) -> list[dict]:
    """Chaînes de tags : ``origines`` = {tag posé : (propre, herite_de)} ; chaque chaîne part d'un tag posé
    qu'aucun autre tag présent n'entraîne, suivi de ceux qu'il entraîne de proche en proche."""
    obligatoires_ = avec_les_obligatoires(cx, set(origines), regles)

    def ligne(terme, par):
        r = cx.execute("SELECT t.libelle, a.libelle, t.parent_id FROM terme t JOIN axe a ON a.id = t.axe_id "
                       "WHERE t.id = ?", (terme,)).fetchone()
        if not r:
            return None
        chemin, q = [r[0]], r[2]
        while q:
            x = cx.execute("SELECT libelle, parent_id FROM terme WHERE id = ?", (q,)).fetchone()
            if not x:
                break
            chemin.append(x[0])
            q = x[1]
        chemin.append(r[1])
        propre, herite = origines.get(terme, (False, None))
        return {"id": terme, "libelle": r[0], "chemin": " › ".join(reversed(chemin[1:])),
                "propre": propre, "herite_de": herite,
                "entraine_par": nom_court(cx, par) if par else None, "attache": par is not None}

    def entraineurs(k):
        return [a for a in obligatoires_ if a != k and regles.get(a, {}).get(k) == "obligatoire"]

    # une chaîne part d'un tag posé ici ou hérité qu'aucun autre tag présent n'entraîne ; un tag à la fois
    # entraîné et posé ici (ou hérité) reste dans la chaîne, marqué « propre » (Kothor, 16/12 : pastille verte)
    def cle(k):
        return nom_court(cx, k).casefold()

    racines = sorted((k for k in origines if not entraineurs(k)), key=cle)
    res, vus = [], set()

    def suite(terme, niveau):  # les tags que ``terme`` entraîne, de proche en proche, collés derrière lui
        for autre in sorted((a for a, r in regles.get(terme, {}).items() if r == "obligatoire"), key=cle):
            if autre in obligatoires_ and autre not in vus:
                vus.add(autre)
                x = ligne(autre, terme)
                if x:
                    res.append({**x, "niveau": niveau})
                    suite(autre, niveau + 1)

    def depart(k):
        vus.add(k)
        x = ligne(k, None)
        if x:
            res.append({**x, "niveau": 0})
            suite(k, 1)

    for k in racines:
        depart(k)
    # par sûreté (boucle de tags tous posés, ou tag atteint par aucune chaîne) : il démarre sa propre chaîne
    for k in sorted(obligatoires_, key=lambda k: (k not in origines, cle(k))):
        if k not in vus:
            depart(k)
    return res


def chaine(cx: sqlite3.Connection, terme_id: str, regles: dict | None = None, vus: set | None = None,
           niveau: int = 1) -> list[dict]:
    """Les tags que ``terme_id`` entraîne de proche en proche (lui exclu), dans l'ordre où ils se suivent :
    {id, libelle, par (libellé du tag qui l'entraîne), niveau (1 : entraîné par ``terme_id`` lui-même)}."""
    regles = regles_entre(cx) if regles is None else regles
    vus = {terme_id} if vus is None else vus
    res = []
    for autre in sorted((a for a, r in regles.get(terme_id, {}).items() if r == "obligatoire"),
                        key=lambda k: nom_court(cx, k).casefold()):
        if autre not in vus:
            vus.add(autre)
            res.append({"id": autre, "libelle": nom_court(cx, autre), "par": nom_court(cx, terme_id),
                        "niveau": niveau})
            res.extend(chaine(cx, autre, regles, vus, niveau + 1))
    return res


def nom_court(cx: sqlite3.Connection, terme_id: str) -> str:
    r = cx.execute("SELECT libelle FROM terme WHERE id = ?", (terme_id,)).fetchone()
    return r[0] if r else terme_id


def obligatoires(cx: sqlite3.Connection, type_id: str) -> set[str]:
    return {k for k, (r, _) in du_modele(cx, type_id).items() if r == "obligatoire"}


def modeles_avec(cx: sqlite3.Connection, terme_id: str) -> list[str]:
    """Les modèles qui ont ce tag obligatoire (posé, hérité ou rendu obligatoire par un autre tag)."""
    p, regles, arbre = propres(cx), regles_entre(cx), _arbre(cx)
    if not any(terme_id in d for d in p.values()) and not any(terme_id in d for d in regles.values()):
        return []
    return sorted(t for t in arbre if du_modele(cx, t, p, regles, arbre).get(terme_id, ("",))[0] == "obligatoire")


def sql_a_le_tag(cx: sqlite3.Connection, alias: str, terme_id: str) -> tuple[str, list]:
    """Condition SQL « la fiche ``alias`` a ce tag » : classée ainsi ou avec un tag qui l'entraîne (de proche en
    proche : un tag posé à la main sur la fiche entraîne aussi les siens, Kothor 16/12), ou son modèle l'a
    obligatoire."""
    modeles_ = modeles_avec(cx, terme_id)
    termes = sorted(qui_entrainent(cx, terme_id))
    sql = f"{alias}.id IN (SELECT objet_id FROM classement WHERE terme_id IN ({','.join('?' * len(termes))}))"
    if modeles_:
        sql = f"({sql} OR {alias}.type_id IN ({','.join('?' * len(modeles_))}))"
    return sql, [*termes, *modeles_]


def ecarts_modele(cx: sqlite3.Connection, type_id: str, propres_: dict | None = None, regles: dict | None = None,
                  arbre: dict | None = None) -> list[str]:
    """Ce qui ne va pas dans les tags d'un modèle : deux tags obligatoires qui ne vont pas ensemble, un tag rendu
    obligatoire mais interdit. Phrases prêtes à afficher ; vide : tout va bien."""
    regles = regles_entre(cx) if regles is None else regles
    tags = du_modele(cx, type_id, propres_, regles, arbre)
    obl = {k for k, (r, _) in tags.items() if r == "obligatoire"}
    res = [f"« {nom(cx, a)} » ne va pas avec « {nom(cx, b)} »" for a, b in incompatibles(cx, obl, regles)]
    # un tag interdit par le modèle mais rendu obligatoire par un autre tag
    for k in avec_les_obligatoires(cx, obl, regles):
        if tags.get(k, ("",))[0] == "interdit":
            res.append(f"« {nom(cx, k)} » est interdit mais rendu obligatoire par un autre tag")
    return res


def modeles_en_ecart(cx: sqlite3.Connection) -> dict[str, list[str]]:
    """{modèle: écarts} pour tous les modèles qui en ont."""
    p, regles, arbre = propres(cx), regles_entre(cx), _arbre(cx)
    res = {}
    for t in arbre:
        e = ecarts_modele(cx, t, p, regles, arbre)
        if e:
            res[t] = e
    return res


# -- fiches -----------------------------------------------------------------------------------------
def interdit_pour(cx: sqlite3.Connection, objet: str, terme_id: str) -> str | None:
    """Le modèle qui interdit ce tag à la fiche (code), ou None."""
    r = cx.execute("SELECT type_id FROM objet WHERE id=?", (objet,)).fetchone()
    if not r:
        return None
    regle, ou = du_modele(cx, r[0]).get(terme_id, ("facultatif", None))
    if regle != "interdit":
        return None
    return cx.execute("SELECT code FROM type WHERE objet_id=?", (ou,)).fetchone()[0]


def defauts(cx: sqlite3.Connection, objet: str) -> list[dict]:
    """Tags interdits par le modèle et pourtant posés sur la fiche, au format de ``modeles.defauts_fiche``."""
    r = cx.execute("SELECT o.type_id, t.code FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE o.id=?",
                   (objet,)).fetchone()
    if not r:
        return []
    interdits = {k: ou for k, (regle, ou) in du_modele(cx, r[0]).items() if regle == "interdit"}
    if not interdits:
        return []
    res = []
    for (terme,) in cx.execute("SELECT DISTINCT terme_id FROM classement WHERE objet_id=?", (objet,)):
        if terme in interdits:
            code = cx.execute("SELECT code FROM type WHERE objet_id=?", (interdits[terme],)).fetchone()[0]
            res.append({"propriete": "tag:" + nom(cx, terme), "libelle": nom(cx, terme), "regle": "interdit",
                        "nombre": 1, "borne": None, "modele": code, "modele_libelle": code,
                        "message": f"Tag « {nom(cx, terme)} » interdit par le modèle « {code} »"})
    return res
