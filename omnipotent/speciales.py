"""Propriétés spéciales (Kothor, 18-20/12) : celles dont l'appli se sert elle-même (frise, carte, lignées,
sous-éléments). La liste est fixée par l'appli : l'utilisateur ne peut pas en créer, ni (pour l'instant, Kothor 20/12)
en donner une à un modèle à la main : elles viennent des familles de modèles (modèles verrouillés). Sur un modèle, on
peut la renommer (Début → « Naissance ») et régler son nombre ; son type ne change pas.

Une propriété spéciale se reconnaît à ce qu'elle est : un champ de code connu (la date « début » d'un événement,
« en cours ») ou un type de lien portant un rôle (``type_relation.role_temps``, voir ``edition.commun.ROLES_TEMPS``).
Plusieurs types de lien peuvent porter le même rôle (Naissance, Apparition, Début… pour « Début ») : la conversion
des données (PR 6 du chantier) les rangera dans un seul par modèle."""

import sqlite3

# l'ordre est celui de la liste affichée ; « plusieurs » : un modèle peut en avoir plusieurs (Hérite de et Scission
# de pour « Précédent », Kothor 20/12) ; « vers » : le modèle des fiches visées (« ici » : le modèle lui-même)
SPECIALES: tuple[dict, ...] = (
    {"code": "date", "libelle": "Date", "champ": "début", "type": "date",
     "usage": "la date d'un événement : place la fiche sur la frise"},
    {"code": "debut", "libelle": "Début", "role": "debut", "type": "fiches ou date", "vers": "Événement",
     "usage": "début de vie : la frise commence là"},
    {"code": "fin", "libelle": "Fin", "role": "fin", "type": "fiches ou date", "vers": "Événement",
     "usage": "fin de vie : la frise s'arrête là"},
    {"code": "en-cours", "libelle": "En cours", "champ": "en cours", "type": "booléen",
     "usage": "pas encore fini : la frise va jusqu'à aujourd'hui"},
    {"code": "lieu", "libelle": "Lieu", "role": "lieu", "type": "fiches", "vers": "Lieu",
     "usage": "où ça se passe : carte, régions au-dessus"},
    {"code": "lieu-debut", "libelle": "Lieu du début", "role": "lieu-debut", "type": "fiches", "vers": "Lieu",
     "calculee": True, "usage": "le lieu du Début (calculé)"},
    {"code": "lieu-fin", "libelle": "Lieu de la fin", "role": "lieu-fin", "type": "fiches", "vers": "Lieu",
     "calculee": True, "usage": "le lieu de la Fin (calculé)"},
    {"code": "parent", "libelle": "Élément parent", "role": "parent", "type": "fiches", "vers": "ici",
     "usage": "rangement en arbre (sous-éléments)"},
    {"code": "precedent", "libelle": "Précédent", "role": "precedent", "type": "fiches", "plusieurs": True,
     "usage": "lignée sur la frise"},
    {"code": "interlude", "libelle": "Interlude", "role": "interlude", "type": "fiches", "plusieurs": True,
     "usage": "pause dans une lignée, sur la frise"},
    {"code": "periode", "libelle": "Période", "role": "periode", "type": "fiches", "plusieurs": True,
     "usage": "les fiches d'une période, sur la frise"},
    {"code": "etape", "libelle": "Étape", "role": "etape", "type": "fiches", "plusieurs": True,
     "usage": "les fiches qui se succèdent dans celle-ci (régimes d'une entité) : une ligne de sa frise"},
    {"code": "statut", "libelle": "Statut de", "role": "statut", "type": "fiches", "plusieurs": True,
     "usage": "la fiche dont celle-ci est un état daté (niveau de souveraineté) : une ligne de sa frise"},
)
PAR_CODE = {s["code"]: s for s in SPECIALES}
# spéciales de lien qu'une famille impose à chacun de ses modèles (Kothor, 20/12) : une Entité a un début et une fin
# de vie, chacun sous le nom de son modèle (Naissance et Mort sur Personnage, Apparition et Disparition sur
# Faction…), « 0 ou 1 » (un sous-modèle peut la rendre obligatoire), jamais retirée
ROLES_IMPOSES = {"entite": ("debut", "fin")}
PAR_ROLE = {s["role"]: s for s in SPECIALES if "role" in s}
PAR_CHAMP = {s["champ"]: s for s in SPECIALES if "champ" in s}


def resume(s: dict) -> dict:
    """Ce que l'écran d'un modèle montre d'une ligne spéciale."""
    return {"code": s["code"], "libelle": s["libelle"], "usage": s["usage"], "calculee": bool(s.get("calculee")),
            "plusieurs": bool(s.get("plusieurs"))}


def roles(cx: sqlite3.Connection) -> dict[str, str]:
    """{id du type de lien: rôle} pour les types de lien qui portent un rôle spécial."""
    return {tr: r for tr, r in cx.execute("SELECT id, role_temps FROM type_relation WHERE role_temps IS NOT NULL")
            if r in PAR_ROLE}


def de_la_ligne(x: dict, roles_: dict[str, str], ids: dict[str, str]) -> dict | None:
    """La propriété spéciale d'une ligne de ``modeles.modele`` (None : ordinaire). Un lien spécial l'est dans le
    sens où la fiche le porte (la Naissance d'un personnage, pas « Naissance de » sur l'événement)."""
    if x["nature"] == "champ":
        s = PAR_CHAMP.get(x["code"])
        return resume(s) if s and x.get("valeur") == s["type"] else None
    if x["nature"] != "lien" or x["sens"] != "sortant":
        return None
    role = roles_.get(ids.get(x["code"], ""))
    return resume(PAR_ROLE[role]) if role else None


def imposees(cx: sqlite3.Connection) -> dict[str, list[str]]:
    """{code du modèle: [libellés des spéciales]} : les modèles racines dont la famille impose une propriété spéciale
    (la Date d'Événement). Leurs sous-modèles en héritent : ils ne sont pas dans la liste (cadenas du menu de gauche
    seulement sur ceux qui l'imposent directement, Kothor 20/12)."""
    from omnipotent import modeles
    roles_ = roles(cx)
    res: dict[str, list[str]] = {}
    for code, famille in cx.execute("SELECT code, famille FROM type WHERE parent_id IS NULL AND famille IS NOT NULL"):
        noms = set()
        for (a, b), regle in modeles.regles_de_famille(cx, famille).items():
            s = None if regle != "obligatoire" else PAR_CHAMP.get(b) if a == "#champ" else PAR_ROLE.get(roles_.get(a, ""))
            if s and b == "sortant" or s and a == "#champ":
                noms.add(s["libelle"])
        noms |= {PAR_ROLE[r]["libelle"] for r in ROLES_IMPOSES.get(famille, ())}
        if noms:
            res[code] = sorted(noms)
    return res


def ligne_virtuelle(s: dict, famille: str) -> dict:
    """La ligne d'une spéciale imposée sur la racine de la famille (Entité ne fait que regrouper : chaque branche a
    sa propriété à elle) : en rouge, pour dire que tous ses modèles l'ont."""
    from omnipotent import familles
    return {"lien": f"speciale:{s['code']}", "nature": "speciale", "code": s["code"], "sens": None,
            "libelle": s["libelle"], "valeur": s["type"], "base": "", "calcule": False, "symetrique": False,
            "regle": "facultatif", "propre": None, "maximum": 1, "fiches": 0, "defauts": 0,
            "verrouillee": familles.LIBELLES[famille], "speciale": resume(s)}


def liste(cx: sqlite3.Connection) -> list[dict]:
    """La liste du mode « Propriétés spéciales » (consultation) : chaque spéciale, la famille qui l'impose, et les
    modèles qui l'ont avec le nom qu'elle y porte (les plus utilisés d'abord)."""
    from omnipotent import modeles
    imposee: dict[str, list[str]] = {}
    for code, noms in imposees(cx).items():
        for n in noms:
            imposee.setdefault(n, []).append(code)
    roles_ = roles(cx)
    par_role: dict[str, list[dict]] = {}
    for tr, libelle, type_code, n in cx.execute(
            "SELECT t.id, t.libelle, ty.code, count(*) FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
            "JOIN objet o ON o.id = r.source_id JOIN type ty ON ty.objet_id = o.type_id "
            "WHERE t.role_temps IS NOT NULL AND o.supprime_le IS NULL GROUP BY t.id, ty.code ORDER BY count(*) DESC"):
        if tr in roles_:
            par_role.setdefault(roles_[tr], []).append({"modele": type_code, "nom": libelle, "fiches": n})
    types = modeles._types(cx)
    res = []
    for s in SPECIALES:
        if "champ" in s:
            ont = [{"modele": types[t]["code"], "nom": libelle, "fiches": n} for t, libelle, n in cx.execute(
                "SELECT ch.type_id, ch.libelle, (SELECT count(DISTINCT v.objet_id) FROM valeur v WHERE v.champ_id = ch.id) "
                "FROM champ ch WHERE ch.code = ? AND ch.nature = ? AND ch.objet_id IS NULL AND ch.lien_id IS NULL",
                (s["champ"], s["type"])) if t in types
                and modeles.verrouillees(cx, t)[1].get(("#champ", s["champ"])) != "interdit"]
            ont.sort(key=lambda x: -x["fiches"])
        else:
            ont = par_role.get(s["role"], [])
        res.append({**resume(s), "type": s["type"], "vers": s.get("vers"),
                    "imposee_par": imposee.get(s["libelle"], []), "modeles": ont})
    return res
