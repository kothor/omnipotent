"""Le calcul d'une propriété calculée sur une fiche, selon sa recette (Kothor, 21/12, fil « Définir ses propres
calculs ») ; la définition (recette, entrées) est dans omnipotent/proprietes_calculees.py.

Une entrée est un chemin : on part de la fiche, chaque étape de lien mène aux fiches liées (corbeille exclue), la
dernière étape donne les valeurs : une propriété (« champ:début »), le Début ou la Fin d'une fiche (« role:debut »),
ou des fiches. Une fiche lue là où il faut une date donne sa date (celle de l'événement, ou de son début).
Plusieurs valeurs (Kothor, 21/12) : l'écart et « de … à … » prennent la date la plus ancienne pour le début et la
plus récente pour la fin ; « reprendre » les montre toutes ; « compter », « le plus ancien / récent » lisent les
fiches de toutes leurs entrées (une fiche lue deux fois compte une fois), et seulement celles qui ont l'un des tags
choisis, s'il y en a (les tags servent seulement à identifier des fiches, Kothor 21/12).
"""

import sqlite3

from omnipotent import modeles, tags
from omnipotent.edition.commun import nom_principal
from omnipotent.edition.lecture import (
    _date_effective,
    _date_parts,
    _valeur_affichee,
    duree_en_annees,
    texte_duree,
)
from omnipotent.proprietes_calculees import ROLE, SUR_DES_FICHES

PLAFOND_REMONTER = 50  # étages au plus (une boucle dans les données ne bloque rien)


def _champ(cx: sqlite3.Connection, x: str, code: str) -> list[dict]:
    return [{"texte": _valeur_affichee(v), "date": v["date_giga"] is not None} for v in cx.execute(
        "SELECT v.* FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = ? AND c.code = ? "
        "AND c.lien_id IS NULL ORDER BY v.id", (x, code))]


def _liees(cx: sqlite3.Connection, x: str, cle: str) -> list[str]:
    sortant = not cle.startswith(modeles.INVERSE)
    ici, autre = ("source_id", "cible_id") if sortant else ("cible_id", "source_id")
    return [r[0] for r in cx.execute(
        f"SELECT r.{autre} FROM relation r JOIN type_relation t ON t.id = r.type_relation_id JOIN objet y "
        f"ON y.id = r.{autre} WHERE r.{ici} = ? AND t.code = ? AND y.supprime_le IS NULL ORDER BY r.ordre, r.id",
        (x, cle.removeprefix(modeles.INVERSE)))]


def _tapees(cx: sqlite3.Connection, x: str, cle: str) -> list[dict]:
    """« Fiches ou date » : la valeur tapée à la place d'une fiche liée (la date de Naissance sans événement)."""
    if cle.startswith(modeles.INVERSE):
        return []
    return [{"texte": _valeur_affichee(v), "date": v["date_giga"] is not None} for v in cx.execute(
        "SELECT v.* FROM valeur v JOIN champ c ON c.id = v.champ_id JOIN type_relation t ON t.id = c.lien_id "
        "WHERE v.objet_id = ? AND t.code = ? AND c.lien_sens = 'sortant' ORDER BY v.id", (x, cle))]


def suivre(cx: sqlite3.Connection, o: str, chemin: list[str], periode: dict) -> list[dict]:
    """Les valeurs au bout du chemin depuis la fiche ``o`` : [{texte, date, id?}] (``id`` : une fiche)."""
    courant, res = [o], []
    for k, etape in enumerate(chemin):
        derniere = k == len(chemin) - 1
        if etape.startswith((ROLE, modeles.CHAMP)):
            for x in courant:
                if etape.startswith(ROLE):
                    role = etape[len(ROLE):]
                    texte = periode.get(role) if x == o and periode else _date_effective(
                        cx, x, "début" if role == "debut" else "fin")
                    if texte:
                        res.append({"texte": texte, "date": _date_parts(texte) is not None})
                else:
                    res += _champ(cx, x, etape[len(modeles.CHAMP):])
            return res  # une valeur : le chemin s'arrête là
        suivant = []
        for x in courant:
            suivant += [y for y in _liees(cx, x, etape) if y not in suivant]
            if derniere:
                res += _tapees(cx, x, etape)
        courant = suivant
    return [{"texte": nom_principal(cx, y), "id": y, "date": False} for y in courant] + res


def _cle_date(texte: str) -> tuple[int, int, int]:
    """Pour comparer des dates de précision différente (« 1871 », « 1871-05-10 ») : mois et jour absents = 0."""
    annee, mois, jour = _date_parts(texte)
    return annee, mois or 0, jour or 0


def _dates(cx: sqlite3.Connection, valeurs: list[dict]) -> list[str]:
    """Les dates d'une liste de valeurs : une fiche donne la sienne (celle de l'événement, ou de son début)."""
    res = []
    for v in valeurs:
        texte = _date_effective(cx, v["id"]) if v.get("id") else v["texte"]
        if texte and _date_parts(texte) is not None:
            res.append(texte)
    return res


def _bornes(cx: sqlite3.Connection, debuts: list[dict], fins: list[dict]) -> tuple[str | None, str | None, bool]:
    """(la date la plus ancienne des débuts, la plus récente des fins, la fin est une date) ; une fin qui n'est pas une
    date (« en cours ») est gardée telle quelle."""
    d, f = _dates(cx, debuts), _dates(cx, fins)
    debut = min(d, key=_cle_date) if d else None
    if f:
        return debut, max(f, key=_cle_date), True
    autre = next((v["texte"] for v in fins if not v.get("id") and v["texte"]), None)
    return debut, autre, False


def _avec_un_tag(cx: sqlite3.Connection, ids: list[str], termes: list[str]) -> list[str]:
    """Les fiches de ``ids`` qui ont l'un des tags (posé, entraîné, ou du modèle), dans le même ordre."""
    if not ids or not termes:
        return ids
    gardees: set[str] = set()
    for t in termes:
        condition, params = tags.sql_a_le_tag(cx, "o", t)
        gardees |= {r[0] for r in cx.execute(f"SELECT o.id FROM objet o WHERE o.id IN ({','.join('?' * len(ids))}) "
                                              f"AND {condition}", (*ids, *params))}
    return [x for x in ids if x in gardees]


def _sur_des_fiches(cx: sqlite3.Connection, definition: dict, entrees: list[list[dict]]) -> list[list[dict]]:
    """Compter, Le plus ancien, Le plus récent (Kothor, 21/12, PR 2) : les fiches au bout de toutes les entrées (une
    fiche lue deux fois compte une fois), gardées si elles ont l'un des tags."""
    ids = list(dict.fromkeys(v["id"] for valeurs in entrees for v in valeurs if v.get("id")))
    ids = _avec_un_tag(cx, ids, definition.get("tags") or [])
    if definition["recette"] == "compter":
        return [[{"texte": f"{len(ids):,}".replace(",", "\u202f")}]] if ids else []
    datees = [(d, x) for x in ids if (d := _date_effective(cx, x)) and _date_parts(d) is not None]
    if not datees:
        return []
    choix = min if definition["recette"] == "plus-ancien" else max
    date, x = choix(datees, key=lambda p: _cle_date(p[0]))
    return [[{"texte": date, "date": True, "id": x}, {"texte": nom_principal(cx, x), "id": x}]]


def _remonter(cx: sqlite3.Connection, definition: dict, depart: list[dict]) -> list[list[dict]]:
    """Remonter (Kothor, 21/12, PR 4) : depuis ``depart`` (l'entrée sans sa dernière étape), suivre cette étape
    encore et encore ;
    s'arrêter aux fiches qui ont l'un des tags (gardées), ou, sans tag, aux fiches tout en haut (sans rien au-dessus).
    Une fiche atteinte par deux chemins compte une fois."""
    etape = definition["entrees"][0][-1]
    termes = definition.get("tags") or []
    courant = list(dict.fromkeys(v["id"] for v in depart if v.get("id")))
    trouvees, vues = [], set()
    for _ in range(PLAFOND_REMONTER):
        if not courant:
            break
        arrivees = set(_avec_un_tag(cx, courant, termes)) if termes else set()
        suivant = []
        for x in courant:
            if x in vues:
                continue
            vues.add(x)
            if x in arrivees:
                trouvees.append(x)
                continue
            dessus = _liees(cx, x, etape)
            if not dessus and not termes:
                trouvees.append(x)
            suivant += [y for y in dessus if y not in vues and y not in suivant]
        courant = suivant
    return [[{"texte": nom_principal(cx, x), "id": x}] for x in dict.fromkeys(trouvees)]


def calculer(cx: sqlite3.Connection, o: str, definition: dict, periode: dict) -> list[list[dict]]:
    """Ce que montre la propriété calculée sur la fiche ``o`` (format des lignes de l'encart : une liste de valeurs,
    chacune une liste de morceaux {texte, date?, id?}) ; vide : rien à calculer."""
    entrees = [suivre(cx, o, c, periode) for c in definition["entrees"]]
    recette = definition["recette"]
    if recette in ("ecart", "de-a") and len(entrees) == 2:
        debut, fin, fin_date = _bornes(cx, *entrees)
        if recette == "ecart":
            bornes = duree_en_annees(debut, fin if fin_date else None)
            return [[{"texte": texte_duree(bornes)}]] if bornes else []
        if not (debut or fin):
            return []
        return [[{"texte": debut or "?", "date": bool(debut)}] + ([{"texte": fin, "date": fin_date}] if fin else [])]
    if recette in SUR_DES_FICHES:
        return _sur_des_fiches(cx, definition, entrees)
    if recette == "remonter" and definition["entrees"]:  # on part d'avant la dernière étape (la fiche elle-même
        # si l'entrée n'en a qu'une) : une Géographie qui est déjà une Macro-région compte ; plusieurs entrées
        # (Kothor, 21/12) : chacune remonte, une fiche atteinte deux fois compte une fois
        res = []
        from omnipotent.proprietes_calculees import tags_de_l_entree
        for i, chemin in enumerate(definition["entrees"]):  # chacune jusqu'à son tag (Kothor, 22/12)
            for v in _remonter(cx, {**definition, "entrees": [chemin], "tags": tags_de_l_entree(definition, i)},
                               suivre(cx, o, chemin[:-1], periode)):
                if v not in res:
                    res.append(v)
        return res
    if recette == "reprendre" and entrees:  # plusieurs entrées : leurs valeurs à la suite, sans doublon
        res = []
        for valeurs in entrees:
            for v in valeurs:
                x = [{k: v[k] for k in ("texte", "id", "date") if k in v and (k != "id" or v[k])}]
                if x not in res:
                    res.append(x)
        return res
    return []
