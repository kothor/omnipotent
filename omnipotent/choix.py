"""Propriété « choix » (Kothor, 21/12, PR 9) : une liste d'options (des textes) définie sur le modèle ; une fiche en
choisit une, ou plusieurs si la propriété est « 0 ou plus » / « 1 ou plus » (``champ.multiple``). La valeur d'une
fiche est le texte de ses options, dans l'ordre de la liste, séparées par « , » (lisible tel quel dans une liste,
une recherche, l'historique) : une option ne contient donc jamais de virgule."""

import json
import sqlite3

NATURE = "choix"
SEPARATEUR = ", "


class ErreurChoix(ValueError):
    pass


def options(cx: sqlite3.Connection, champ_id: str) -> list[str]:
    r = cx.execute("SELECT options FROM champ WHERE id = ?", (champ_id,)).fetchone()
    return json.loads(r[0]) if r and r[0] else []


def lire(texte: str | None) -> list[str]:
    """Les options d'une valeur (« Macro-région, Région » → [« Macro-région », « Région »])."""
    return [x.strip() for x in (texte or "").split(",") if x.strip()]


def nettoyer_options(liste: list, libelle: str) -> list[str]:
    """La liste d'options d'une propriété, espaces resserrés ; refus d'une option vide, avec une virgule ou en
    double (casse ignorée)."""
    res: list[str] = []
    for x in liste or []:
        o = " ".join(str(x).split())
        if not o:
            raise ErreurChoix(f"« {libelle} » : une option ne peut pas être vide")
        if "," in o:
            raise ErreurChoix(f"« {libelle} » : l'option « {o} » ne peut pas contenir de virgule (elle sépare les "
                              "options choisies)")
        if o.casefold() in (y.casefold() for y in res):
            raise ErreurChoix(f"« {libelle} » : l'option « {o} » est en double")
        res.append(o)
    return res


def valeur(opts: list[str], multiple: bool, texte: str, libelle: str) -> str:
    """Le texte à écrire pour ``texte`` (une option, ou plusieurs séparées par des virgules) : chaque option écrite
    comme dans la liste (casse ignorée), sans doublon, dans l'ordre de la liste ; vide : aucune. Refus d'une option
    inconnue, ou de plusieurs si la propriété n'en prend qu'une."""
    par_cle = {o.casefold(): o for o in opts}
    choisies = []
    for x in lire(texte):
        o = par_cle.get(" ".join(x.split()).casefold())
        if o is None:
            raise ErreurChoix(f"« {x} » n'est pas une option de « {libelle} » (au choix : {', '.join(opts) or 'aucune'})")
        if o not in choisies:
            choisies.append(o)
    if len(choisies) > 1 and not multiple:
        raise ErreurChoix(f"« {libelle} » : une seule option (reçu {len(choisies)} : {', '.join(choisies)})")
    return SEPARATEUR.join(sorted(choisies, key=opts.index))


def utilisations(cx: sqlite3.Connection, champ_ids: list[str]) -> dict[str, int]:
    """Combien de fiches (hors corbeille) ont choisi chaque option : {option (casse ignorée) : n}."""
    n: dict[str, int] = {}
    place = ",".join("?" * len(champ_ids))
    for (texte,) in cx.execute(f"SELECT v.texte FROM valeur v JOIN objet o ON o.id = v.objet_id WHERE v.champ_id IN "
                               f"({place}) AND o.supprime_le IS NULL", champ_ids):
        for x in lire(texte):
            n[x.casefold()] = n.get(x.casefold(), 0) + 1
    return n


def completer_lignes(cx: sqlite3.Connection, famille: list[str], proprietes: list[dict]) -> None:
    """Page Modèle : sur chaque ligne choix, combien de fiches du modèle (sous-modèles compris) ont choisi chaque
    option (``options_fiches`` : {option : n}) ; le × d'une option choisie est refusé dès le clic."""
    place = ",".join("?" * len(famille))
    for x in proprietes:
        if x.get("nature") != "champ" or x.get("valeur") != NATURE:
            continue
        n: dict[str, int] = {}
        for (texte,) in cx.execute(f"SELECT v.texte FROM valeur v JOIN champ c ON c.id = v.champ_id JOIN objet o ON "
                                   f"o.id = v.objet_id WHERE c.code = ? AND o.supprime_le IS NULL AND o.type_id IN "
                                   f"({place})", (x["code"], *famille)):
            for o in lire(texte):
                n[o] = n.get(o, 0) + 1
        x["options_fiches"] = n
