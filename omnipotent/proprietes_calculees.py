"""Propriétés calculées (Kothor, 20/12, PR 8 du chantier « tout devient propriété ») : comme une formule de Notion,
elles ne se saisissent pas, elles se lisent sur chaque fiche.

- celles de la table ``propriete_calculee`` : « duree » (Âge à la mort, Durée : années du début à la fin) et
  « periode » (Date : du début à la fin, ou la date d'un événement), déclarées sur un modèle, valables pour ses
  sous-modèles ; l'encart les montre par la clé « sorte:<calcul> » (calcul dans ``edition.lecture.encart``) ;
- les liens calculés (« Lieu de naissance » = Naissance › Géographie, voir omnipotent/calculs.py) : des propriétés
  « fiches » que l'appli tient à jour.
"""

import json
import sqlite3

from omnipotent import modeles


def propres(cx: sqlite3.Connection, type_id: str) -> dict[str, str]:
    """{calcul (« duree », « periode ») : nom} des propriétés calculées que ce modèle déclare lui-même."""
    return dict(cx.execute("SELECT calcul, libelle FROM propriete_calculee WHERE type_id = ? ORDER BY calcul",
                           (type_id,)))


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
    """Les propriétés calculées (Kothor, 20/12, PR 8) dans la liste d'un modèle : celles de la table
    ``propriete_calculee`` (Âge à la mort, Durée, Date), et ce que lit un lien calculé (« Lieu de naissance » :
    Naissance › Géographie). ``calcul`` : ce que la colonne Type en dit."""
    def ligne(role: str) -> dict | None:  # la ligne du début ou de la fin de vie (Naissance, Mort…)
        return next((x for x in proprietes if x.get("speciale_imposee") and (x.get("speciale") or {}).get("code")
                     == role), None)
    debut, fin = ligne("debut"), ligne("fin")
    date = next((x for x in proprietes if x["nature"] == "champ" and x["code"] == "début"), None)
    for calcul, (libelle, de) in sorted(effectives(cx, tid).items()):
        d, f = (debut or {}).get("libelle", "Début"), (fin or {}).get("libelle", "Fin")
        # ``entrees`` : ce que le calcul lit sur la fiche, vu du modèle (Kothor, 21/12 : la case Type ne montre que
        # ça) ; ``formule`` : le calcul exact, montré au clic
        if calcul == "duree":
            texte, n = f"durée de {d} à {f}", (fin or {}).get("fiches", 0)
            entrees, formule = [d, f], f"le nombre d'années entre « {d} » et « {f} »"
        elif debut or not date:
            texte, n = f"de {d} à {f}", (debut or {}).get("fiches", 0)
            entrees, formule = [d, f], f"les dates de « {d} » à « {f} »"
        else:  # un événement : sa date
            texte, n = f"sa {date['libelle']}", date["fiches"]
            entrees, formule = [date["libelle"]], f"la date tapée dans « {date['libelle']} »"
        proprietes.append({"lien": modeles.SORTE + calcul, "nature": "calcul", "code": calcul, "sens": None, "libelle": libelle,
                           "base": "", "calcule": True, "symetrique": False, "calcul": texte,
                           "entrees": entrees, "formule": formule,
                           "declaree": de == tid, "propre": "facultatif" if de == tid else None,
                           "herite_de": types[de]["code"] if de != tid else None, "fiches": n, **_SANS_REGLE})
    chemins = {code: json.loads(c) for code, c in cx.execute(
        "SELECT code, calcul FROM type_relation WHERE calcul IS NOT NULL")}
    sert = {}  # un lien dont un calcul se sert (Naissance pour Lieu de naissance) : son retrait est refusé
    for code, chemin in chemins.items():
        for etape in chemin:
            sert.setdefault(etape, []).append(modeles.libelle_lien(cx, code))
    for x in proprietes:
        chemin = chemins.get(x["code"]) if x["nature"] == "lien" else None
        if chemin:
            etapes = " › ".join(modeles.libelle_lien(cx, c) for c in chemin)
            x["calcul"] = etapes if x["sens"] == "sortant" else f"revers de « {modeles.libelle_lien(cx, x['code'])} »"
            x["entrees"], x["formule"] = _entrees_formule(cx, chemin, x["sens"] == "sortant", x["code"])
        if x["nature"] == "lien" and x["sens"] == "sortant" and x["code"] in sert:
            x["sert_a"] = sert[x["code"]]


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


def qui_lisent(cx: sqlite3.Connection, code: str) -> list[str]:
    """Les liens calculés dont le chemin passe par ce lien (sortant) : « Naissance » → [« Lieu de naissance »]."""
    return [modeles.libelle_lien(cx, c) for c, chemin in cx.execute(
        "SELECT code, calcul FROM type_relation WHERE calcul IS NOT NULL ORDER BY code") if code in json.loads(chemin)]
