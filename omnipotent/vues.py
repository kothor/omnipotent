"""Vues : tableaux de fiches d'un type, avec colonnes, tri et filtres au choix (comme les vues de Notion).

Une vue est elle-même une fiche (type « Vue », créé au premier besoin), avec deux champs : ``pour`` (le type
qu'elle montre) et ``definition`` (JSON : colonnes, tri, filtres). Elle est donc synchronisée et historisée
comme toute fiche.

Une colonne est un dictionnaire ``{"sorte": …, "code": …}`` :

- ``{"sorte": "champ", "code": "début"}`` : un champ déclaré du type (ou d'un type parent) ;
- ``{"sorte": "lien", "code": "Personnages:Culture"}`` : les fiches liées par ce type de relation
  (``"sens": "entrant"`` pour les liens qui arrivent sur la fiche) ;
- ``{"sorte": "axe", "code": "sorte"}`` : les termes de cet axe de classement ;
- ``{"sorte": "etat"}`` : état de rédaction ; ``{"sorte": "type"}`` : sous-type ;
- ``{"sorte": "univers"}`` : les noms des univers de la fiche, les plus précis ;
- ``{"sorte": "divergence", "code": "Thanarchy"}`` : la fiche existait-elle à la divergence de cette ligne
  temporelle (oui, non, sans date), calculé par ses dates (omnipotent/divergence.py) ; vide hors de l'univers
  parent.

Chaque ligne porte aussi ``univers`` : [{libelle, pastille}], montré en pastilles au début de la ligne.

Les brouillons (état « brouillon ») sont masqués, sauf si on les demande (``brouillons=True``, vue
« Mes brouillons ») ou si un filtre porte sur l'état ; le tableau donne leur nombre (``brouillons``).

Un filtre est une colonne plus ``"op"`` (contient, egal, vide, non_vide, avant, apres, a, na_pas) et ``"valeur"``
(divergence : ``egal`` à oui, non ou sans date).
Le tri : ``{"colonne": <colonne ou null pour le nom>, "sens": "asc" | "desc"}`` ; seules les colonnes champ,
état et type, et le nom, se trient.
"""

import json
import sqlite3

from omnipotent import divergence as dv
from omnipotent import edition as ed
from omnipotent import formes, modeles, tags
from omnipotent.organisation import AXE_UNIVERS, descendants
from omnipotent.temps import analyser_date

NB_LIES = 5  # fiches liées montrées par cellule (le total est donné)


TOUS = "*"  # « type » des listes d'un univers : toutes les fiches, quel que soit leur type
TYPES_TECHNIQUES = ("type:Type", "type:Vue")


def _types(cx, type_code: str) -> list[str]:
    if type_code == TOUS:
        return [r[0] for r in cx.execute(
            f"SELECT objet_id FROM type WHERE objet_id NOT IN ({','.join('?' * len(TYPES_TECHNIQUES))})",
            TYPES_TECHNIQUES)]
    return ed._sous_types(cx, ed.resoudre_type(cx, type_code))


def colonnes_disponibles(cx: sqlite3.Connection, type_code: str) -> list[dict]:
    """Toutes les colonnes possibles pour un type : ses champs, les liens et classements que ses fiches
    utilisent, l'état, et la sorte s'il a des sous-types."""
    types = _types(cx, type_code)
    marques = ",".join("?" * len(types))
    res: list[dict] = []
    if len(types) > 1:
        res.append({"sorte": "type", "libelle": "Type" if type_code == TOUS else "Sous-type"})
    res.append({"sorte": "univers", "libelle": "Univers (noms)"})
    res.append({"sorte": "etat", "libelle": "État"})
    for li in dv.lignes(cx):  # calculées, pour les lignes dont la date de divergence est connue
        if li["date"]:
            res.append({"sorte": "divergence", "code": li["libelle"], "libelle": dv.LIBELLE.format(li["libelle"]),
                        "date": li["date"]})
    for c in ([] if type_code == TOUS else ed.lister_champs(cx, type_code)):
        res.append({"sorte": "champ", "code": c["code"], "libelle": c["code"], "nature": c["nature"]})
    # champs déclarés sur les sous-types
    for r in cx.execute(f"SELECT code, nature FROM champ WHERE type_id IN ({marques}) AND objet_id IS NULL ORDER BY code", types):
        if not any(x.get("sorte") == "champ" and x["code"] == r[0] for x in res):
            res.append({"sorte": "champ", "code": r[0], "libelle": r[0], "nature": r[1]})
    # double type (« fiches ou date ») : la valeur tapée a sa colonne, nommée autrement que celle des fiches liées
    doubles_ = {code: nature for code, nature in cx.execute(
        f"SELECT code, nature FROM champ WHERE lien_id IS NOT NULL AND objet_id IS NULL AND type_id IN ({marques})", types)}
    for c in res:
        if c.get("sorte") == "champ" and c["code"] in doubles_:
            c["libelle"] = f"{c['code']} ({doubles_[c['code']]} tapée)" if doubles_[c["code"]] == "date" \
                else f"{c['code']} ({doubles_[c['code']]} tapé)"
    for sens, col in (("sortant", "source_id"), ("entrant", "cible_id")):
        for r in cx.execute(
                "SELECT t.code, t.libelle, t.libelle_inverse, u.n FROM (SELECT r.type_relation_id, count(*) AS n "
                f"FROM objet o JOIN relation r ON r.{col} = o.id WHERE o.type_id IN ({marques}) "
                "GROUP BY r.type_relation_id) u JOIN type_relation t ON t.id = u.type_relation_id "
                "ORDER BY u.n DESC", types):
            libelle = r[1] if sens == "sortant" else (r[2] or f"{r[1]} (depuis {r[0].split(':', 1)[0]})")
            res.append({"sorte": "lien", "code": r[0], "sens": sens, "libelle": libelle, "usages": r[3]})
    # plus de racines (Kothor, 18/12) : une seule colonne « Tags », les tags posés sur la fiche (univers à part)
    res.append({"sorte": "tags", "libelle": "Tags"})
    # propriétés obligatoires du modèle : marquées, et proposées même si aucune fiche ne les a encore
    obligatoires = {_cle(c): c for c in _obligatoires(cx, type_code)}
    for c in res:
        if _cle(c) in obligatoires:
            c["obligatoire"] = True
            del obligatoires[_cle(c)]
    return res + list(obligatoires.values())


def colonnes_par_defaut(cx: sqlite3.Connection, type_code: str) -> list[dict]:
    """Vue « Toutes » : la sorte s'il y a des sous-types, les champs de date, puis une colonne pour chaque
    propriété obligatoire du modèle (l'univers est toujours là, en pastille au début de chaque ligne)."""
    dispo = colonnes_disponibles(cx, type_code)
    garder = lambda c: c["sorte"] == "type" or (c["sorte"] == "champ" and c.get("nature") == "date")
    res = [c for c in dispo if garder(c)]
    vues = {_cle(c) for c in res}
    res += [c for c in _obligatoires(cx, type_code) if _cle(c) not in vues]
    return [{k: v for k, v in c.items() if k in ("sorte", "code", "sens")} for c in res]


def _cle(c: dict) -> tuple:
    """Ce qui identifie une colonne (comme ``cle`` dans Liste.svelte)."""
    return c.get("sorte"), c.get("code") or "", (c.get("sens") or "sortant") if c.get("sorte") == "lien" else ""


def _obligatoires(cx: sqlite3.Connection, type_code: str) -> list[dict]:
    """Les colonnes des propriétés obligatoires du modèle du type (héritage compris), dans l'ordre de leur nom.
    Le classement « univers » n'en fait pas : il est déjà en pastille au début de chaque ligne."""
    if type_code == TOUS:
        return []
    res = []
    for k in modeles.obligatoires_type(cx, ed.resoudre_type(cx, type_code)):
        if k.startswith(modeles.AXE):
            if k[len(modeles.AXE):] == AXE_UNIVERS:
                continue
            c = {"sorte": "axe", "code": k[len(modeles.AXE):]}
        elif k.startswith(modeles.CHAMP):
            c = {"sorte": "champ", "code": k[len(modeles.CHAMP):]}
        elif k.startswith(modeles.INVERSE):
            c = {"sorte": "lien", "code": k[len(modeles.INVERSE):], "sens": "entrant"}
        else:
            c = {"sorte": "lien", "code": k, "sens": "sortant"}
        res.append({**c, "libelle": modeles.libelle_propriete(cx, k), "obligatoire": True})
    return sorted(res, key=lambda c: c["libelle"].casefold())


def _champ_ids(cx, types: list[str], code: str) -> list[str]:
    chaine = {t for ty in types for t in ed.ascendance(cx, ty)}
    return [r[0] for r in cx.execute(
        f"SELECT id FROM champ WHERE objet_id IS NULL AND code = ? AND type_id IN ({','.join('?' * len(chaine))})", (code, *chaine))]


def _valeur_sql(cx, ids: list[str], code: str) -> tuple[str, list]:
    """(expression SQL, paramètres) : id de la valeur du champ (ids ``ids``) de la fiche « o », la première ;
    pour « début » et « fin » d'un événement prolongé (sans date propre), celle de son événement de début ou de
    fin (omnipotent/formes.py)."""
    propre = (f"(SELECT v.id FROM valeur v WHERE v.objet_id = o.id AND v.champ_id IN ({','.join('?' * len(ids))}) "
              "ORDER BY v.id LIMIT 1)")
    if code not in formes.ROLES:
        return propre, list(ids)
    datees = formes.types_dates(cx) or [""]
    liee = (f"CASE WHEN o.type_id IN ({','.join('?' * len(datees))}) "
            f"THEN {formes.sql_valeur_liee('o.id', '?')} END")
    return f"coalesce({propre}, {liee})", [*ids, *datees, formes.ROLES[code]]


def _divergence(cx, code: str, memo: dict) -> dict[str, str]:
    """Calcul « existait à la divergence », fait une seule fois par tableau (filtre et colonne)."""
    if code not in memo:
        memo[code] = dv.etats(cx, code)
    return memo[code]


def _condition(cx, types: list[str], f: dict, memo: dict | None = None) -> tuple[str, list]:
    """Condition SQL (sur l'objet « o ») d'un filtre."""
    sorte, op, valeur = f.get("sorte"), f.get("op", "contient"), f.get("valeur") or ""
    if sorte == "univers" and op in ("a", "na_pas") and valeur:  # comme la barre de gauche (lignes temporelles)
        cond, p = ed.condition_univers(cx, valeur)
        return (("NOT " + cond) if op == "na_pas" else cond, p)
    if sorte == "univers":  # les univers sont les termes d'un axe
        sorte, f = "axe", {**f, "code": AXE_UNIVERS}
    like = "%" + valeur.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    if sorte == "etat":
        return ("o.etat_redaction = ?", [valeur]) if op == "egal" else ("o.etat_redaction LIKE ? ESCAPE '\\'", [like])
    if sorte == "type":
        return ("o.type_id IN (SELECT objet_id FROM type WHERE code LIKE ? ESCAPE '\\')", [like])
    if sorte == "champ":
        ids = _champ_ids(cx, types, f["code"])
        if not ids:
            return ("0", [])
        dans = f"v.champ_id IN ({','.join('?' * len(ids))})"
        existe = f"EXISTS (SELECT 1 FROM valeur v WHERE v.objet_id = o.id AND {dans}"
        vid, p = _valeur_sql(cx, ids, f["code"])  # date d'un événement prolongé comprise
        if op == "vide":
            return (f"{vid} IS NULL", p)
        if op == "non_vide":
            return (f"{vid} IS NOT NULL", p)
        if op in ("avant", "apres"):
            try:
                giga, reste = analyser_date(valeur).instant.en_paire()
            except ValueError as e:
                raise ed.ErreurEdition(f"filtre : {e}") from None
            cmp = "<" if op == "avant" else ">="
            return (f"EXISTS (SELECT 1 FROM valeur v WHERE v.id = {vid} AND (v.date_giga, v.date_reste) {cmp} (?, ?))",
                    [*p, giga, reste])
        if op == "egal":
            return (existe + " AND (v.texte = ? COLLATE NOCASE OR v.nombre = ?))", [*ids, valeur, valeur])
        return (existe + " AND v.texte LIKE ? ESCAPE '\\')", [*ids, like])
    if sorte == "tags":  # « a le tag X » : posé, entraîné par un tag posé, ou obligatoire pour son modèle
        if op in ("a", "na_pas") and valeur:
            tid = tags.par_nom(cx, valeur)
            if not tid:
                raise ed.ErreurEdition(f"tag inconnu : « {valeur} »")
            cond, p = tags.sql_a_le_tag(cx, "o", tid)
            return (("NOT " + cond) if op == "na_pas" else cond, p)
        return ("1", [])  # pas encore de tag choisi : le filtre ne retire rien
    if sorte == "axe":
        existe = ("EXISTS (SELECT 1 FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
                  "WHERE c.objet_id = o.id AND a.code = ?")
        if op in ("vide", "na_pas") and not valeur:
            return ("NOT " + existe + ")", [f["code"]])
        if op == "non_vide":
            return (existe + ")", [f["code"]])
        # un terme compte avec ses sous-termes (« Univers réels » comprend Thanarchy…) et les tags qui l'entraînent
        # (les racines devenues tags ont mis leur arbre à plat, Kothor 18/12)
        terme = cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? "
                           "AND t.libelle = ? COLLATE NOCASE", (f["code"], valeur)).fetchone()
        ids = sorted(set(descendants(cx, terme[0])) | tags.qui_entrainent(cx, terme[0])) if terme else [""]
        cond = f"EXISTS (SELECT 1 FROM classement c WHERE c.objet_id = o.id AND c.terme_id IN ({','.join('?' * len(ids))}))"
        return (("NOT " + cond) if op == "na_pas" else cond, ids)
    if sorte == "divergence":
        if valeur not in (dv.OUI, dv.NON, dv.SANS_DATE):
            raise ed.ErreurEdition(f"filtre « {dv.LIBELLE.format(f.get('code'))} » : oui, non ou sans date")
        ids = [o for o, v in _divergence(cx, f.get("code") or "", {} if memo is None else memo).items() if v == valeur]
        return ("o.id IN (SELECT value FROM json_each(?))", [json.dumps(ids)])
    if sorte == "lien":
        ici, autre = ("source_id", "cible_id") if f.get("sens", "sortant") == "sortant" else ("cible_id", "source_id")
        existe = (f"EXISTS (SELECT 1 FROM relation r JOIN type_relation tr ON tr.id = r.type_relation_id "
                  f"JOIN objet x ON x.id = r.{autre} WHERE r.{ici} = o.id AND tr.code = ? AND x.supprime_le IS NULL")
        if op == "vide":
            return ("NOT " + existe + ")", [f["code"]])
        if op == "non_vide":
            return (existe + ")", [f["code"]])
        if op == "sous":  # la fiche nommée ou une fiche rangée sous elle, à tout niveau (rôle parent, Kothor 22/12)
            from omnipotent.edition import hierarchie
            hierarchie.verifier_haut(cx, valeur.strip())
            cond, p = hierarchie.sql_sous(cx, f"r.{autre}", valeur.strip(), compris=True)
            return (existe + f" AND {cond})", [f["code"], *p])
        return (existe + f" AND EXISTS (SELECT 1 FROM nom n WHERE n.objet_id = r.{autre} AND n.texte LIKE ? "
                "ESCAPE '\\'))", [f["code"], like])
    raise ed.ErreurEdition(f"filtre inconnu : {f}")


def tableau(cx: sqlite3.Connection, type_code: str, colonnes: list[dict] | None = None, tri: dict | None = None,
            filtres: list[dict] = (), recherche: str | None = None, decalage: int = 0, limite: int = 100,
            univers: str | None = None, brouillons: bool = False, etat: str | None = None) -> dict:
    """Une page du tableau : total, puis pour chaque fiche son nom et la valeur de chaque colonne.

    ``brouillons`` : ne montrer que les brouillons (vue « Mes brouillons ») ; sinon ils sont masqués, sauf
    si un filtre porte sur l'état. ``brouillons`` dans le résultat : combien la liste en compte (masqués ou non).
    ``etat`` : seulement les fiches de cet état (onglets Validées, À relire, Brouillons) ; ``etats`` dans le
    résultat : combien la liste en compte de chaque état, pour les onglets.
    """
    types = _types(cx, type_code)
    colonnes = colonnes_par_defaut(cx, type_code) if colonnes is None else colonnes
    where = [f"o.type_id IN ({','.join('?' * len(types))})", "o.supprime_le IS NULL"]
    params: list = list(types)
    if recherche and recherche.strip():
        where.append("EXISTS (SELECT 1 FROM nom n WHERE n.objet_id = o.id AND n.texte LIKE ? ESCAPE '\\')")
        params.append("%" + recherche.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    memo: dict = {}
    for f in filtres:
        cond, p = _condition(cx, types, f, memo)
        where.append(cond)
        params += p
    cond, p = ed.condition_univers(cx, univers)  # univers choisi dans la barre de gauche
    where.append(cond)
    params += p
    avant_etat = " AND ".join(where)
    par_etat = dict(cx.execute(f"SELECT o.etat_redaction, count(*) FROM objet o WHERE {avant_etat} "
                               "GROUP BY o.etat_redaction", params).fetchall())
    nb_brouillons = par_etat.get("brouillon", 0)
    if etat:  # onglet d'un état (Validées, À relire, Brouillons)
        where.append("o.etat_redaction = ?")
        params.append(etat)
    elif brouillons:
        where.append("o.etat_redaction = 'brouillon'")
    elif not any(f.get("sorte") == "etat" for f in filtres):
        where.append("o.etat_redaction != 'brouillon'")
    clause = " AND ".join(where)
    total = cx.execute(f"SELECT count(*) FROM objet o WHERE {clause}", params).fetchone()[0]

    nom = "(SELECT texte FROM nom WHERE objet_id = o.id ORDER BY sorte != 'principal', id LIMIT 1)"
    sens = "DESC" if (tri or {}).get("sens") == "desc" else "ASC"
    col = (tri or {}).get("colonne")
    ordre = f"{nom} COLLATE NOCASE {sens}"
    tri_params: list = []
    if col and col.get("sorte") == "etat":
        ordre = f"o.etat_redaction {sens}, " + ordre
    elif col and col.get("sorte") == "type":
        ordre = f"(SELECT code FROM type WHERE objet_id = o.type_id) {sens}, " + ordre
    elif col and col.get("sorte") == "champ":
        ids = _champ_ids(cx, types, col["code"]) or [""]
        vid, p = _valeur_sql(cx, ids, col["code"])  # date d'un événement prolongé comprise

        def sous(colonne: str) -> str:
            return f"(SELECT {colonne} FROM valeur v WHERE v.id = {vid})"
        # sans valeur : toujours à la fin ; puis dates, nombres, textes
        ordre = (f"{vid} IS NULL, {sous('v.date_giga')} {sens}, {sous('v.date_reste')} {sens}, "
                 f"{sous('v.nombre')} {sens}, {sous('v.texte')} COLLATE NOCASE {sens}, {ordre}")
        tri_params = p * 5
    lignes = cx.execute(f"SELECT o.id, {nom}, o.type_id, o.etat_redaction FROM objet o WHERE {clause} "
                        f"ORDER BY {ordre} LIMIT ? OFFSET ?", [*params, *tri_params, limite, decalage]).fetchall()
    ids = [r[0] for r in lignes]
    codes_types = dict(cx.execute("SELECT objet_id, code FROM type").fetchall())
    pastilles = ed.pastilles_univers(cx)
    leurs_univers = ed.univers_precis(cx, ids)
    textes = ed.introductions(cx, ids)
    resultat = [{"id": r[0], "nom": r[1] or r[0], "introduction": textes.get(r[0], ""), "valeurs": [],
                 "univers": [{"libelle": u, "pastille": pastilles.get(u)} for u in leurs_univers.get(r[0], [])]}
                for r in lignes]
    marques = ",".join("?" * len(ids))
    for c in colonnes:
        valeurs: dict[str, object] = {}
        if not ids:
            pass
        elif c["sorte"] == "etat":
            valeurs = {r[0]: r[3] for r in lignes}
        elif c["sorte"] == "type":
            valeurs = {r[0]: codes_types.get(r[2], "") for r in lignes}
        elif c["sorte"] == "univers":
            valeurs = leurs_univers
        elif c["sorte"] == "divergence":
            calcul = _divergence(cx, c.get("code") or "", memo)
            valeurs = {o: calcul[o] for o in ids if o in calcul}
        elif c["sorte"] == "champ":
            champs = _champ_ids(cx, types, c["code"])
            if champs:
                vid, p = _valeur_sql(cx, champs, c["code"])  # date d'un événement prolongé comprise
                for v in cx.execute(f"SELECT o.id AS fiche, v.* FROM objet o JOIN valeur v ON v.id = {vid} "
                                    f"WHERE o.id IN ({marques})", [*p, *ids]):
                    valeurs[v["fiche"]] = ed._valeur_affichee(v)
                if c["code"] == formes.FIN:  # pas de fin : peut-être pas fini
                    for o in ids:
                        if o not in valeurs and formes.en_cours(cx, o):
                            valeurs[o] = "en cours"
        elif c["sorte"] == "axe":
            for r in cx.execute("SELECT c.objet_id, t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id "
                                f"JOIN axe a ON a.id = t.axe_id WHERE a.code = ? AND c.objet_id IN ({marques}) "
                                "ORDER BY t.libelle", [c["code"], *ids]):
                valeurs.setdefault(r[0], []).append(r[1])
        elif c["sorte"] == "tags":
            for r in cx.execute("SELECT c.objet_id, t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id "
                                f"JOIN axe a ON a.id = t.axe_id WHERE a.code != ? AND c.objet_id IN ({marques}) "
                                "ORDER BY t.libelle", [AXE_UNIVERS, *ids]):
                if r[1] not in valeurs.setdefault(r[0], []):
                    valeurs[r[0]].append(r[1])
        elif c["sorte"] == "lien":
            ici, autre = ("source_id", "cible_id") if c.get("sens", "sortant") == "sortant" else ("cible_id", "source_id")
            for r in cx.execute(f"SELECT r.{ici}, r.{autre} FROM relation r JOIN type_relation t "
                                f"ON t.id = r.type_relation_id JOIN objet x ON x.id = r.{autre} "
                                f"WHERE t.code = ? AND x.supprime_le IS NULL AND r.{ici} IN ({marques}) "
                                "ORDER BY r.ordre, r.id", [c["code"], *ids]):
                cellule = valeurs.setdefault(r[0], {"objets": [], "total": 0})
                cellule["total"] += 1
                if len(cellule["objets"]) < NB_LIES:
                    cellule["objets"].append({"id": r[1], "nom": ed.nom_principal(cx, r[1])})
        for ligne in resultat:
            ligne["valeurs"].append(valeurs.get(ligne["id"]))
    # colonnes des propriétés obligatoires du modèle : marquées (la liste montre leurs cases vides)
    obligatoires = {_cle(c) for c in _obligatoires(cx, type_code)}
    colonnes = [{**{k: v for k, v in c.items() if k != "obligatoire"}, **({"obligatoire": True} if _cle(c) in obligatoires
                 else {})} for c in colonnes]
    return {"total": total, "colonnes": colonnes, "lignes": resultat, "brouillons": nb_brouillons, "etats": par_etat,
            "libelle": univers if type_code == TOUS and univers else ed.libelles_types(cx).get(type_code, type_code)}


# -- vues enregistrées --------------------------------------------------------------------------------

def _assurer_type_vue(e: ed.Edition) -> None:
    """Le type « Vue » et ses deux champs, créés au premier besoin (ce sont des données, pas du code)."""
    cx = e.cx
    if not cx.execute("SELECT 1 FROM type WHERE code = 'Vue'").fetchone():
        cx.execute("INSERT OR IGNORE INTO objet (id, type_id) VALUES ('type:Vue', 'type:Type')")
        cx.execute("INSERT INTO type (objet_id, code) VALUES ('type:Vue', 'Vue')")
        # historisé : la fiche du type part ainsi avec le prochain envoi
        e._historiser("type:Vue", "création", None, {"type": "Type", "code": "Vue"})
    for code in ("pour", "definition"):
        cx.execute("INSERT OR IGNORE INTO champ (id, type_id, code, libelle, nature) VALUES (?, 'type:Vue', ?, ?, 'texte')",
                   (f"champ:Vue:{code}", code, code))


def lister_vues(cx: sqlite3.Connection, type_code: str) -> list[dict]:
    if not cx.execute("SELECT 1 FROM type WHERE code = 'Vue'").fetchone():
        return []
    res = []
    for r in cx.execute(
            "SELECT o.id FROM objet o JOIN valeur p ON p.objet_id = o.id AND p.champ_id = 'champ:Vue:pour' "
            "WHERE o.type_id = 'type:Vue' AND o.supprime_le IS NULL AND p.texte = ? ORDER BY o.cree_le, o.id",
            (type_code,)):
        d = cx.execute("SELECT texte FROM valeur WHERE objet_id = ? AND champ_id = 'champ:Vue:definition'",
                       (r[0],)).fetchone()
        res.append({"id": r[0], "nom": ed.nom_principal(cx, r[0]), "definition": json.loads(d[0]) if d else {}})
    return res


def creer_vue(e: ed.Edition, type_code: str, nom: str, definition: dict) -> str:
    ed.resoudre_type(e.cx, type_code)
    e.cx.execute("BEGIN")
    try:
        _assurer_type_vue(e)
        e.cx.execute("COMMIT")
    except BaseException:
        e.cx.execute("ROLLBACK")
        raise
    return e.creer("Vue", nom, champs={"pour": type_code, "definition": json.dumps(definition, ensure_ascii=False)})


def modifier_vue(e: ed.Edition, vue_id: str, nom: str | None = None, definition: dict | None = None) -> str:
    champs = {"definition": json.dumps(definition, ensure_ascii=False)} if definition is not None else None
    return e.modifier(vue_id, nom=nom, champs=champs)
