"""Propriétés calculées (Kothor, 20/12, PR 8 du chantier « tout devient propriété ») : comme une formule de Notion,
elles ne se saisissent pas, elles se lisent sur chaque fiche.

- celles de la table ``propriete_calculee`` : déclarées sur un modèle, valables pour ses sous-modèles ; l'encart les
  montre par la clé « sorte:<code> ». Chacune suit une RECETTE choisie dans un menu (Kothor, 21/12, fil « Définir ses
  propres calculs ») : « ecart » (années entre deux dates : Âge à la mort, Durée), « de-a » (deux dates bout à bout :
  la Date d'une période), « reprendre » (une valeur d'une fiche liée : la Date de la Naissance). Ses ``entrees`` : ce
  qu'elle lit, chacune un CHEMIN de propriétés (clés du modèle : « Personnages:Naissance », « champ:début »,
  « ~code »), la dernière étape donnant la valeur ; « role:debut » / « role:fin » : le Début ou la Fin de la fiche
  (Naissance, Apparition… ou la Date d'un événement, « ou date » compris). Le calcul se fait dans
  ``edition.recettes`` ;
- les liens calculés (« Lieu de naissance » = Naissance › Géographie, voir omnipotent/calculs.py) : des propriétés
  « fiches » que l'appli tient à jour.
"""

import json
import sqlite3

from omnipotent import modeles

# les recettes du menu, et leur nom à l'écran
RECETTES = {"ecart": "Écart en années", "de-a": "De … à …", "reprendre": "Reprendre", "compter": "Compter",
            "plus-ancien": "Le plus ancien", "plus-recent": "Le plus récent", "remonter": "Remonter"}
# recettes qui lisent des fiches (une entrée ou plus) et peuvent n'en garder qu'avec un tag (Kothor, 21/12, PR 2)
SUR_DES_FICHES = ("compter", "plus-ancien", "plus-recent")
# Remonter (Kothor, 21/12, PR 4) : suit la dernière étape de son entrée tant qu'elle mène plus haut (Élément parent),
# jusqu'aux fiches qui ont l'un de ses tags (le tag d'un modèle : Macro-région…), ou tout en haut sans tag
AVEC_TAGS = (*SUR_DES_FICHES, "remonter")
ROLE = "role:"
DEBUT_FIN = [[ROLE + "debut"], [ROLE + "fin"]]
# la recette des calculs d'avant les recettes (colonne vide) : leur code le dit
D_ORIGINE = {"duree": "ecart", "periode": "de-a"}


def _definition(code: str, libelle: str, recette: str | None, entrees: str | None, tags: str | None = None) -> dict:
    if not recette and code in D_ORIGINE:
        return {"code": code, "libelle": libelle, "recette": D_ORIGINE[code], "entrees": DEBUT_FIN, "tags": []}
    lus, entrees_ = json.loads(tags or "[]"), json.loads(entrees or "[]")
    # Remonter : un « jusqu'au tag » par entrée (Kothor, 22/12) : [[tags de l'entrée 1], [tags de l'entrée 2]…] ;
    # ``tags`` reste la liste de tous, ``tags_entrees`` les donne entrée par entrée (None : les mêmes pour toutes)
    par_entree = lus if lus and all(isinstance(x, list) for x in lus) else None
    tous = list(dict.fromkeys(t for x in lus for t in (x if isinstance(x, list) else [x])))
    return {"code": code, "libelle": libelle, "recette": recette, "entrees": entrees_, "tags": tous,
            "tags_entrees": par_entree}


def tags_de_l_entree(d: dict, i: int) -> list[str]:
    """Les tags qui valent pour l'entrée n° ``i`` (Remonter : chacune a son « jusqu'au tag »)."""
    par = d.get("tags_entrees")
    if par is None:
        return list(d.get("tags") or [])
    return list(par[i]) if i < len(par) else []


def definitions(cx: sqlite3.Connection, type_id: str) -> dict[str, dict]:
    """{code : {code, libelle, recette, entrees, tags}} des propriétés calculées que ce modèle déclare lui-même
    (``tags`` : ids des tags dont une fiche lue doit avoir l'un, pour Compter et Le plus ancien / récent)."""
    return {r[0]: _definition(*r) for r in cx.execute(
        "SELECT calcul, libelle, recette, entrees, tags FROM propriete_calculee WHERE type_id = ? ORDER BY calcul",
        (type_id,))}


def definition(cx: sqlite3.Connection, type_id: str, code: str) -> dict | None:
    """La propriété calculée ``code`` telle que vaut pour ce modèle (déclarée sur lui ou un parent) ; une ligne
    d'encart d'avant les recettes (« duree », « periode ») sans déclaration garde sa recette d'avant."""
    for t in modeles._ascendance(modeles._types(cx), type_id):
        d = definitions(cx, t).get(code)
        if d:
            return d
    if code in D_ORIGINE:
        return _definition(code, modeles.LIGNES_CALCULEES[code], None, None)
    return None


def propres(cx: sqlite3.Connection, type_id: str) -> dict[str, str]:
    """{code : nom} des propriétés calculées que ce modèle déclare lui-même."""
    return {code: d["libelle"] for code, d in definitions(cx, type_id).items()}


def effectives(cx: sqlite3.Connection, type_id: str) -> dict[str, tuple[str, str]]:
    """{calcul : (nom, id du modèle qui la déclare)} : les propriétés calculées du modèle, les siennes et celles de
    ses parents (la plus proche déclaration donne le nom)."""
    res: dict[str, tuple[str, str]] = {}
    for t in modeles._ascendance(modeles._types(cx), type_id):
        for calcul, libelle in propres(cx, t).items():
            res.setdefault(calcul, (libelle, t))
    return res


# une ligne de propriété calculée a les clés d'une ligne ordinaire, sans règle ni nombre (elle ne se saisit pas)
_SANS_REGLE = {"minimum": 0, "minimum_propre": None, "minimum_de": None, "minimum_impose": 0,
               "minimum_impose_de": None, "trop_peu": 0, "maximum": None, "maximum_propre": None, "maximum_de": None,
               "maximum_impose": None, "maximum_impose_de": None, "trop": 0, "regle": "facultatif",
               "imposee": None, "heritee": modeles.PAR_DEFAUT, "heritee_de": None, "sans": 0, "defauts": 0,
               "verrouillee": None, "speciale": None}


def lignes(cx: sqlite3.Connection, tid: str, types: dict, proprietes: list[dict]) -> None:
    from omnipotent import tags as tags_
    """Les propriétés calculées (Kothor, 20/12, PR 8) dans la liste d'un modèle : celles de la table
    ``propriete_calculee`` (Âge à la mort, Durée, Date), et ce que lit un lien calculé (« Lieu de naissance » :
    Naissance › Géographie). ``calcul`` : ce que la colonne Type en dit."""
    def ligne(role: str) -> dict | None:  # la ligne du début ou de la fin de vie (Naissance, Mort…)
        return next((x for x in proprietes if x.get("speciale_imposee") and (x.get("speciale") or {}).get("code")
                     == role), None)
    debut, fin = ligne("debut"), ligne("fin")
    date = next((x for x in proprietes if x["nature"] == "champ" and x["code"] == "début"), None)
    for calcul, (libelle, de) in sorted(effectives(cx, tid).items()):
        d = definition(cx, de, calcul)
        texte, entrees, formule, n = _decrire(cx, tid, d, proprietes, debut, fin, date)
        proprietes.append({"lien": modeles.SORTE + calcul, "nature": "calcul", "code": calcul, "sens": None, "libelle": libelle,
                           "base": "", "calcule": True, "symetrique": False, "calcul": texte, "recette": d["recette"],
                           "entrees": entrees, "formule": formule,
                           "seulement_tags": [tags_.nom_court(cx, t) for t in d.get("tags") or []],
                           # ce que l'écran remet dans le réglage pour le changer (Kothor, 21/12) : les entrées par leur nom
                           "reglage": {"recette": d["recette"],
                                       "tags": [tags_de_l_entree(d, i) for i in range(len(d["entrees"]))]
                                       if d["recette"] == "remonter" else list(d.get("tags") or []),
                                       "entrees": [nom_chemin(cx, c, tid, proprietes) for c in d["entrees"]]}
                           if de == tid else None,
                           "declaree": de == tid, "propre": "facultatif" if de == tid else None,
                           "herite_de": types[de]["code"] if de != tid else None, "fiches": n, **_SANS_REGLE})
    chemins = {code: json.loads(c) for code, c in cx.execute(
        "SELECT code, calcul FROM type_relation WHERE calcul IS NOT NULL")}
    sert = {}  # un lien dont un calcul se sert (Naissance pour Lieu de naissance) : son retrait est refusé
    for code, chemin in chemins.items():
        for etape in chemin:
            sert.setdefault(etape, []).append(modeles.libelle_lien(cx, code))
    for libelle, entrees in cx.execute("SELECT libelle, entrees FROM propriete_calculee WHERE entrees IS NOT NULL"):
        for etape in {e for chemin in json.loads(entrees) for e in chemin}:
            if libelle not in sert.setdefault(etape, []):
                sert[etape].append(libelle)
    for x in proprietes:
        chemin = chemins.get(x["code"]) if x["nature"] == "lien" else None
        if chemin:
            etapes = " › ".join(modeles.libelle_lien(cx, c) for c in chemin)
            x["calcul"] = etapes if x["sens"] == "sortant" else f"revers de « {modeles.libelle_lien(cx, x['code'])} »"
            x["entrees"], x["formule"] = _entrees_formule(cx, chemin, x["sens"] == "sortant", x["code"])
            x["recette"] = "reprendre"  # un lien calculé : les fiches d'une fiche liée
        if x["nature"] == "lien" and x["sens"] == "sortant" and x["code"] in sert:
            x["sert_a"] = sert[x["code"]]


def nom_etape(cx: sqlite3.Connection, etape: str, tid: str | None = None, proprietes: list[dict] | None = None) -> str:
    """Le nom d'une étape d'un chemin, tel que le modèle l'affiche : « role:debut » → le nom de son Début (Naissance,
    Apparition… ; sinon « Début » ; sur une fiche liée, sans ``proprietes`` : « Date »), une clé → le nom de la
    propriété."""
    if etape.startswith(ROLE):
        role = etape[len(ROLE):]
        ligne = next((x for x in proprietes or [] if x.get("speciale_imposee")
                      and (x.get("speciale") or {}).get("code") == role), None)
        if ligne:
            return ligne["libelle"]
        return {"debut": "Date" if proprietes is None else "Début", "fin": "Fin"}.get(role, role)
    return modeles.libelle_propriete(cx, etape, tid)


def nom_chemin(cx: sqlite3.Connection, chemin: list[str], tid: str | None = None,
               proprietes: list[dict] | None = None) -> str:
    """« Naissance › Date » : les étapes d'une entrée, par leur nom."""
    return " › ".join(nom_etape(cx, e, tid, proprietes) if not k else nom_etape(cx, e) for k, e in enumerate(chemin))


def _decrire(cx: sqlite3.Connection, tid: str, d: dict, proprietes: list[dict], debut: dict | None, fin: dict | None,
             date: dict | None) -> tuple[str, list[str], str, int]:
    """Une propriété calculée vue du modèle : ce que dit la colonne Type, ses entrées (Kothor, 21/12 : la case Type
    ne montre qu'elles), sa formule en clair (au clic) et le nombre de fiches qui ont de quoi la calculer."""
    def fiches(chemin: list[str]) -> int:
        premiere = chemin[0] if chemin else ""
        if premiere.startswith(ROLE):
            ligne = debut if premiere == ROLE + "debut" else fin
        else:
            ligne = next((x for x in proprietes if x.get("lien") == premiere), None)
        return (ligne or {}).get("fiches", 0)
    noms = [nom_chemin(cx, c, tid, proprietes) for c in d["entrees"]]
    a, b = (noms + ["?", "?"])[:2]
    if d["recette"] == "ecart":
        return (f"durée de {a} à {b}", noms, f"le nombre d'années entre « {a} » et « {b} »",
                fiches(d["entrees"][1]) if len(d["entrees"]) > 1 else 0)
    if d["recette"] in SUR_DES_FICHES:
        liste = " + ".join(noms) or "?"
        filtre = ""
        if d.get("tags"):
            from omnipotent import tags as tags_
            filtre = " ou ".join(f"« {tags_.nom_court(cx, t)} »" for t in d["tags"])
        suite = f" qui ont le tag {filtre}" if filtre else ""
        dans = " et ".join(f"« {n} »" for n in noms)
        if d["recette"] == "compter":
            texte, formule = f"nombre de {liste}", f"le nombre de fiches dans {dans}{suite}"
        else:
            quand = "ancienne" if d["recette"] == "plus-ancien" else "récente"
            texte = f"{'le plus ancien' if d['recette'] == 'plus-ancien' else 'le plus récent'} de {liste}"
            formule = f"la fiche de {dans}{suite} à la date la plus {quand}"
        return (texte + (f" · tag {filtre}" if filtre else ""), noms, formule,
                fiches(d["entrees"][0]) if d["entrees"] else 0)
    def etapes_de(chemin: list[str]) -> list[str]:
        return [nom_etape(cx, e, tid, proprietes) if not k else nom_etape(cx, e) for k, e in enumerate(chemin)]
    if d["recette"] == "remonter":  # une entrée ou plus (Kothor, 21/12), chacune avec son « jusqu'au tag » (22/12)
        from omnipotent import tags as tags_
        parties, textes = [], []
        for i, chemin in enumerate(d["entrees"] or [[]]):
            etapes = etapes_de(chemin)
            arret = " ou ".join(f"« {tags_.nom_court(cx, t)} »" for t in tags_de_l_entree(d, i))
            textes.append(" › ".join(etapes) + (f" jusqu'au tag {arret}" if arret else ""))
            parties.append(f"suivre « {' › '.join(etapes)} », puis « {etapes[-1] if etapes else '?'} » encore et "
                           + (f"encore, jusqu'à une fiche qui a le tag {arret}" if arret else "encore, jusqu'en haut"))
        texte = "remonter " + " + ".join(textes)
        premieres = list(dict.fromkeys(etapes_de(c)[0] for c in d["entrees"] if c))
        return texte, premieres, " ; et ".join(parties), max((fiches(c) for c in d["entrees"]), default=0)
    if d["recette"] == "de-a":
        if d["entrees"] == DEBUT_FIN and not debut and date:  # un événement : sa date
            return f"sa {date['libelle']}", [date["libelle"]], f"la date tapée dans « {date['libelle']} »", date["fiches"]
        return f"de {a} à {b}", noms, f"les dates de « {a} » à « {b} »", fiches(d["entrees"][0]) if d["entrees"] else 0
    formules = []  # Reprendre : une entrée ou plus, leurs valeurs à la suite
    for chemin in d["entrees"] or [[]]:
        etapes = etapes_de(chemin)
        f = f"« {etapes[-1]} »" if etapes else "?"
        for n in reversed(etapes[:-1]):
            f += f" de la fiche mise dans « {n} »"
        formules.append(f)
    premieres = list(dict.fromkeys(etapes_de(c)[0] for c in d["entrees"] if c))
    return (" + ".join(" › ".join(etapes_de(c)) for c in d["entrees"]), premieres, ", puis ".join(formules),
            max((fiches(c) for c in d["entrees"]), default=0))


def _entrees_formule(cx: sqlite3.Connection, chemin: list[str], sortant: bool, code: str) -> tuple[list[str], str]:
    """Un lien calculé, vu du modèle : la propriété qu'il lit sur la fiche (la première étape ; dans l'autre sens, le
    revers de la dernière) et sa formule en clair : « Géographie » de la fiche mise dans « Mort »."""
    noms = [modeles.libelle_lien(cx, c) for c in chemin]
    if not sortant:
        return ([modeles.libelle_lien(cx, modeles.INVERSE + chemin[-1])],
                f"les fiches dont « {modeles.libelle_lien(cx, code)} » est celle-ci")
    formule = f"« {noms[-1]} »"
    for n in reversed(noms[:-1]):
        formule += f" de la fiche mise dans « {n} »"
    return [noms[0]], formule


def qui_lisent(cx: sqlite3.Connection, code: str, sens: str | None = None) -> list[str]:
    """Les calculs qui lisent ce lien : liens calculés dont le chemin passe par lui (« Naissance » →
    [« Lieu de naissance »]) et propriétés calculées dont une entrée passe par lui, à n'importe quelle étape.
    ``sens`` : « sortant » (le lien lui-même) ou « entrant » (son revers, « ~code ») ; None : les deux. Un code
    « champ:… » : une propriété tapée."""
    cles = {"sortant": (code,), "entrant": (modeles.INVERSE + code,)}.get(sens, (code, modeles.INVERSE + code))
    res = [] if sens == "entrant" else [modeles.libelle_lien(cx, c) for c, chemin in cx.execute(
        "SELECT code, calcul FROM type_relation WHERE calcul IS NOT NULL ORDER BY code") if code in json.loads(chemin)]
    for libelle, entrees in cx.execute("SELECT libelle, entrees FROM propriete_calculee WHERE entrees IS NOT NULL "
                                       "ORDER BY libelle"):
        if libelle not in res and any(e in cles for chemin in json.loads(entrees) for e in chemin):
            res.append(libelle)
    return res


def refus_lu(cx: sqlite3.Connection, nom: str, code: str, sens: str | None = None) -> str:
    """Le refus quand on veut retirer ce qu'un calcul lit (Kothor, 21/12 : un changement du modèle visé ne doit pas
    casser un calcul) ; vide : rien ne le lit."""
    calculs = qui_lisent(cx, code, sens)
    return (f"« {nom} » sert au calcul de " + ", ".join(f"« {c} »" for c in calculs)
            + " : on ne peut pas la retirer (changer ou retirer le calcul d'abord)") if calculs else ""
