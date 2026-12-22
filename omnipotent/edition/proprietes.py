"""Le bloc « Propriétés » d'une fiche (Kothor, 18/12 : tout devient propriété) : les propriétés que son modèle
déclare (champs et liens « fiches · tag X »), dans l'ordre du modèle, chacune avec son type, son nombre (« 0 ou 1 »,
« exactement 1 », « 0 ou plus », « 1 ou plus ») et ce que la fiche y a. Un lien que le modèle ne déclare pas n'en
fait pas partie : il reste montré à part (« Autres liens »), jusqu'à la conversion des données."""

import json
import sqlite3

from omnipotent import cibles, modeles, ordre_modele, tags


def _nombre(regle: str, maximum: int | None, case: bool) -> str | None:
    """Le nombre d'une propriété (clé de ``NOMBRES`` dans l'interface) ; None pour une case à cocher."""
    if case:
        return None
    un = maximum == 1
    return ("1" if un else "1+") if regle == "obligatoire" else ("0-1" if un else "0+")


def _objets(groupes: dict, code: str) -> tuple[list[dict], int]:
    """Les fiches liées par ce type de lien, prises dans ``fiche()["relations"]`` (ou ``relations_entrantes``)."""
    objets, total = [], 0
    for g in groupes.values():
        if g["type_relation"] == code:
            objets += g["objets"]
            total += g["total"]
    return objets, total


def _compte(cx: sqlite3.Connection, famille: list[str], k: tuple, symetrique: bool = False) -> int:
    """Combien de fiches du modèle (sous-modèles compris) ont cette propriété : départage les propriétés que l'ordre
    du modèle ne place pas, comme sur la page Modèle (les plus remplies d'abord)."""
    place = ",".join("?" * len(famille))
    if k[0] == "#champ":
        return cx.execute(f"SELECT count(DISTINCT v.objet_id) FROM valeur v JOIN champ c ON c.id = v.champ_id JOIN objet o "
                          f"ON o.id = v.objet_id WHERE c.code = ? AND o.type_id IN ({place})", (k[1], *famille)).fetchone()[0]
    cotes = ("source_id", "cible_id") if symetrique else ("source_id",) if k[1] == "sortant" else ("cible_id",)
    union = " UNION ".join(f"SELECT r.{c} FROM relation r JOIN objet o ON o.id = r.{c} WHERE r.type_relation_id = ? "
                           f"AND o.type_id IN ({place})" for c in cotes)
    return cx.execute(f"SELECT count(*) FROM ({union})", [x for _ in cotes for x in (k[0], *famille)]).fetchone()[0]


# Plafond des valeurs d'une propriété calculée montrées dans le bloc Propriétés (comme l'encart).
PLAFOND_CALCUL = 50
# Hors de l'ordre du modèle, une propriété calculée passe avant les autres (Kothor, 21/12 : il ne la voyait pas).
PLAFOND_TRI = 10 ** 9


def _calculees(cx: sqlite3.Connection, o: str, ascendance: list[str], f: dict, types: dict) -> list[dict]:
    """Les propriétés calculées du modèle (Kothor, 21/12 : un calcul est une propriété comme les autres, visible même
    hors de l'encart), avec ce qu'elles donnent sur la fiche : ``nature`` « calcul », ``cle`` « sorte:code »,
    ``valeurs`` (format de l'encart) et ``total``. La Date d'une période (« periode ») est déjà sous le titre."""
    from omnipotent import proprietes_calculees
    from omnipotent.edition import recettes
    vues, res = set(), []
    for t in ascendance:  # le modèle d'abord : une déclaration plus proche l'emporte
        for code, d in proprietes_calculees.definitions(cx, t).items():
            if code in vues or code == "periode":
                continue
            vues.add(code)
            valeurs = recettes.calculer(cx, o, d, f.get("periode") or {})
            res.append({"cle": "sorte:" + code, "nature": "calcul", "code": code, "libelle": d["libelle"] or code,
                        "type": "calcul", "nombre": None, "minimum": 0, "tags": [], "manque": False,
                        "modele": types.get(t, {}).get("code"),
                        "valeurs": valeurs[:PLAFOND_CALCUL], "total": len(valeurs)})
    return res


def de_la_fiche(cx: sqlite3.Connection, o: str, f: dict) -> list[dict]:
    """Les propriétés du modèle de la fiche ``o`` (``f`` : ce que ``fiche()`` en a déjà lu). Chacune : ``cle``
    (« champ:code », « CODE », « ~CODE »), ``nature`` (« champ » ou « lien »), ``code``, ``libelle``, ``type`` (nature
    du champ, ou « fiches »), ``nombre``, ``minimum``, ``tags`` (filtre des fiches : [{id, libelle}]), ``valeur`` (un
    champ) ou ``objets`` et ``total`` (un lien), ``manque`` (moins que le minimum), ``modele`` (qui la déclare)."""
    r = cx.execute("SELECT type_id FROM objet WHERE id = ?", (o,)).fetchone()
    types = modeles._types(cx)
    if not r or r[0] not in types:
        return []
    tid = r[0]
    propres, trs = modeles._regles_propres(cx), modeles._types_relation(cx)
    maximums, minimums = modeles._limites_propres(cx), modeles._limites_propres(cx, "minimum")
    filtres, cases = cibles.propres(cx), modeles._booleens(cx)
    ascendance = modeles._ascendance(types, tid)
    cles = {k for t in ascendance for d in (propres, maximums, filtres) for k in d.get(t, {})}
    champs = {code: (libelle, nature, json.loads(opts or "[]"), bool(multiple))
              for code, libelle, nature, opts, multiple in cx.execute(
        f"SELECT code, min(libelle), min(nature), min(options), max(multiple) FROM champ WHERE objet_id IS NULL AND lien_id IS NULL AND type_id IN "
        f"({','.join('?' * len(ascendance))}) GROUP BY code", ascendance)}
    valeurs = {c["champ"]: c["valeur"] for c in f["champs"]}
    from omnipotent import doubles
    ou_valeur = doubles.du_modele(cx, ascendance)  # double type : une valeur à la place d'une fiche
    res = []
    from omnipotent.edition import hierarchie
    arbre = set(hierarchie.types_parent(cx))
    for k in cles:
        if k[0] == "#axe" or (k[0] == "#champ" and k[1] not in champs):
            continue  # les classements (tags) restent à part ; un champ disparu n'est plus une propriété
        if k[1] == "entrant" and k[0] in arbre:
            continue  # les sous-éléments (rôle parent, en face) : dans leur bloc en arbre, pas dans les propriétés
        texte = modeles.texte_cle(trs, k)
        regle, ou = modeles._effective(types, propres, tid, k)
        if not texte or regle == "interdit":
            continue  # une ancienne interdiction : pas une propriété (non déclarée)
        maximum, ou_max = modeles._limite(types, maximums, tid, k)
        filtre, ou_filtre = cibles.effectif(types, filtres, tid, k)
        mini = modeles._minimum(types, propres, minimums, tid, k)[0]
        # un champ n'a qu'une valeur (« 0 ou 1 » ou « exactement 1 ») ; un choix multiple, plusieurs options
        un = (None if champs[k[1]][3] else 1) if k[0] == "#champ" else maximum
        ligne = {"cle": texte, "nombre": _nombre(regle, un, k in cases), "minimum": mini,
                 "modele": types.get(ou or ou_max or ou_filtre or tid, {}).get("code")}
        if k[0] == "#champ":
            libelle, nature, opts, multiple = champs[k[1]]
            v = valeurs.get(k[1])
            ligne |= {"nature": "champ", "code": k[1], "libelle": libelle or k[1], "type": nature, "tags": [],
                      "options": opts, "multiple": multiple,
                      "valeur": v, "manque": mini > 0 and k not in cases and not v}
        else:
            tr = trs[k[0]]
            objets, total = _objets(f["relations"] if k[1] == "sortant" else f["relations_entrantes"], tr["code"])
            if tr["symetrique"]:  # un lien symétrique se lit dans les deux sens
                autres, n = _objets(f["relations_entrantes"], tr["code"])
                objets, total = objets + [x for x in autres if x not in objets], total + n
            ligne |= {"nature": "lien", "code": tr["code"], "sens": k[1], "libelle": modeles.libelle_propriete(cx, texte),
                      "type": "fiches", "calcule": tr["calcule"], "symetrique": tr["symetrique"],
                      "tags": [{"id": i, "libelle": tags.nom_court(cx, i)} for i in filtre],
                      "objets": objets, "total": total, "manque": total < mini}
            d = ou_valeur.get(k)
            if d:  # « fiches ou date » (double type) : la valeur tapée compte comme une fiche liée
                v = valeurs.get(d["code"])
                ligne |= {"ou_valeur": {"type": d["nature"], "code": d["code"], "valeur": v},
                          "manque": total + (1 if v else 0) < mini}
        res.append((ligne, k))
    res += [(ligne, None) for ligne in _calculees(cx, o, ascendance, f, types)]
    rang = {c: i for i, c in enumerate(ordre_modele.effectif(cx, tid)[0])}
    famille = modeles._descendance(types, tid)
    # l'ordre du modèle ; à défaut, celui de sa page : obligatoires d'abord, puis les plus remplies, puis le nom
    res.sort(key=lambda x: (rang.get(x[0]["cle"], len(rang)), x[0]["nombre"] not in ("1", "1+"),
                            0 if x[0]["cle"] in rang else -PLAFOND_TRI if x[1] is None  # un calcul : en tête
                            else -_compte(cx, famille, x[1], x[0].get("symetrique", False)),
                            x[0]["libelle"].casefold()))
    return [ligne for ligne, _ in res]


def pointent_ici(cx: sqlite3.Connection, o: str, limite: int | None = 50) -> list[dict]:
    """Toutes les fiches qui pointent vers celle-ci (Kothor, 18/12 : toujours montrées, liens doubles compris), par
    propriété de la fiche d'où le lien part : [{libelle, type_relation, objets: [{id, nom}], total}], par nom."""
    from omnipotent.edition import hierarchie
    from omnipotent.edition.commun import nom_principal
    groupes: dict[str, dict] = {}
    arbre = set(hierarchie.types_parent(cx))  # les sous-éléments ont leur bloc en arbre
    for tr, code, libelle, source in cx.execute(
            "SELECT t.id, t.code, t.libelle, r.source_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
            "JOIN objet s ON s.id = r.source_id WHERE r.cible_id = ? AND s.supprime_le IS NULL ORDER BY t.libelle, r.id",
            (o,)):
        if tr in arbre:
            continue
        g = groupes.setdefault(tr, {"libelle": libelle, "type_relation": code, "objets": [], "total": 0})
        g["total"] += 1
        if limite is None or len(g["objets"]) < limite:
            g["objets"].append({"id": source, "nom": nom_principal(cx, source)})
    for g in groupes.values():
        g["objets"].sort(key=lambda x: x["nom"].casefold())
    return sorted(groupes.values(), key=lambda g: (g["libelle"].casefold(), g["type_relation"]))
