"""Lecture d'une fiche : valeurs affichées, note, durées, encart, relations, fichiers joints, texte."""

import json
import re
import sqlite3

from omnipotent import calendriers, choix, fichiers, formes, modeles, sujets, tableaux, tags
from omnipotent.edition.catalogue import (
    libelle_famille,
)
from omnipotent.edition.certitudes import (
    lister_certitudes,
)
from omnipotent.edition.changements import (
    resumer_changement,
)
from omnipotent.edition.commun import (
    ErreurEdition,
    ascendance,
    nom_principal,
    type_de,
)
from omnipotent.edition.univers import (
    pastilles_univers,
    univers_precis,
)
from omnipotent.temps import formater_date


def _citations_proprietes(cx: sqlite3.Connection, o: str, note: str | None, citations: list[dict]) -> list[dict]:
    """Citations des propriétés de la fiche ; numérote aussi ``citations`` (ordre d'apparition, voir
    ``citations.numeroter``) et leur donne la fiabilité de leur source."""
    from omnipotent.edition import citations as c_  # citations.py lit aussi ce fichier
    for c in citations:
        c["fiabilite"] = c_.fiabilite(cx, c["source_id"])[1]
    res = c_.citations_proprietes(cx, o)
    c_.numeroter(note, citations, res)
    return res


def _desaccords(cx: sqlite3.Connection, cites: list[dict]) -> list[dict]:
    """Les désaccords entre sources, avec le nombre de camps de chaque valeur (voir ``recoupement``)."""
    from omnipotent.edition import recoupement
    from omnipotent.edition.citations import desaccords
    res = desaccords(cites)
    recoupement.camps_des_desaccords(cx, res, cites)
    return res


def _situer(cx: sqlite3.Connection, cites: list[dict]) -> None:
    """D'où parle la source de chaque citation (« situee ») : les fiches qu'elle désigne (voir ``recoupement``)."""
    from omnipotent.edition import recoupement
    cache: dict = {}
    for c in cites:
        if c["source_id"] not in cache:
            cache[c["source_id"]] = recoupement.situee(cx, c["source_id"])
        c["situee"] = cache[c["source_id"]]


def _recoupements(cx: sqlite3.Connection, cites: list[dict]) -> list[dict]:
    from omnipotent.edition import recoupement
    return recoupement.recoupements(cx, cites)


def _valeur_affichee(v: sqlite3.Row) -> str:
    if v["date_giga"] is not None:
        return formater_date(v["date_giga"], v["date_reste"], v["date_precision"])
    if v["texte"] is not None:
        return v["texte"]
    if v["nombre"] is not None:
        return f"{v['nombre']:g}"
    return ""


def _date_champ(cx: sqlite3.Connection, o: str, code: str, tapee: bool = True) -> str | None:
    """La date « début » (ou « fin ») tapée sur la fiche : son champ de ce code, ou (``tapee``) la date tapée à la
    place de son événement de début (ou de fin) : le « ou date » de Naissance, Apparition… (Kothor, 20/12)."""
    role = formes.ROLES.get(code) if tapee else None
    v = cx.execute("SELECT v.* FROM valeur v JOIN champ c ON c.id = v.champ_id LEFT JOIN type_relation t "
                   "ON t.id = c.lien_id WHERE v.objet_id = ? AND (c.code = ? AND c.lien_id IS NULL OR t.role_temps = ?) "
                   "AND v.date_giga IS NOT NULL ORDER BY c.lien_id IS NULL DESC, v.id LIMIT 1",
                   (o, code, role)).fetchone()
    return _valeur_affichee(v) if v else None


def _date_effective(cx: sqlite3.Connection, o: str, code: str = "début") -> str | None:
    """La date « début » (ou « fin ») d'une fiche : la sienne, sinon celle de l'événement qui la commence (ou la
    termine), pour un événement prolongé (voir omnipotent/formes.py)."""
    propre = _date_champ(cx, o, code)
    if propre or code not in formes.ROLES:
        return propre
    v = cx.execute(f"SELECT * FROM valeur WHERE id = {formes.sql_valeur_liee('?', '?')}",
                   (o, formes.ROLES[code])).fetchone()
    return _valeur_affichee(v) if v else None


def _lieux(cx: sqlite3.Connection, o: str, role: str = "lieu") -> list[dict]:
    """Lieux d'un objet par ses liens de rôle « lieu » (ou « lieu-debut », « lieu-fin »)."""
    return [{"id": r[0], "nom": nom_principal(cx, r[0])} for r in cx.execute(
        "SELECT r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id JOIN objet x "
        "ON x.id = r.cible_id WHERE r.source_id = ? AND t.role_temps = ? AND x.supprime_le IS NULL "
        "ORDER BY r.ordre, r.id", (o, role))]


# identifiant Notion laissé tel quel dans une note (« S1 `41c20a9f…` », « Royaume d'Angleterre (41220a9f…) »),
# hors des adresses de liens (précédé ou suivi d'un caractère d'URL ou de mot)
ID_NOTION_NU = re.compile(r"(?<![\w/%.\-#=\[])(\()?(`)?([0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12})"
                          r"(?![\w%\-]|\.md)(`)?(\))?")


def note_affichee(cx: sqlite3.Connection, markdown: str) -> str:
    """La note, avec les identifiants Notion nus remplacés par un lien vers la fiche, à son nom.

    Seulement pour l'affichage : la note enregistrée ne change pas. Quand le nom de la fiche est déjà
    écrit juste avant l'identifiant (« Royaume d'Angleterre (41220a9f…) », « « Haris » `39a20a9f…` »),
    ce nom devient le lien et l'identifiant disparaît. Un identifiant qui ne mène à aucune fiche devient
    « fiche introuvable » (l'identifiant reste lisible au survol).
    """
    if not markdown:
        return markdown or ""
    markdown = fichiers.note_avec_adresses(markdown)
    ids = {m.group(3).replace("-", "") for m in ID_NOTION_NU.finditer(markdown)}
    if not ids:
        return markdown
    cibles = {}
    for n in ids:
        r = cx.execute("SELECT id FROM objet WHERE notion_id=?", (n,)).fetchone()
        if r:
            cibles[n] = (r[0], nom_principal(cx, r[0]))
    sortie, pos = [], 0
    for m in ID_NOTION_NU.finditer(markdown):
        cible = cibles.get(m.group(3).replace("-", ""))
        if not cible:
            sortie, pos = ["".join(sortie) + markdown[pos:m.start()] + (m.group(1) or "")
                           + f'<abbr class="introuvable" title="identifiant Notion {m.group(3)} : aucune fiche ne l\'a">'
                           "fiche introuvable</abbr>" + (m.group(5) or "")], m.end()
            continue
        o, nom = cible
        avant = "".join(sortie) + markdown[pos:m.start()]
        texte = nom.replace("[", "\\[").replace("]", "\\]")
        lien = f"[{texte}](#/objet/{o})"
        parenthese_ouverte = bool(m.group(1)) and not m.group(5)
        parenthese_fermee = bool(m.group(5)) and not m.group(1)
        deja = re.search(re.escape(nom) + r"(\s*»)?(\s*,)?\s*$", avant, re.IGNORECASE)
        if deja:  # le nom est déjà écrit : c'est lui qui devient le lien
            avant = avant[:deja.start()] + lien + (deja.group(1) or "")
            if parenthese_ouverte:
                avant += " ("
            fin = ")" if parenthese_fermee else ""
        else:
            avant += ("(" if m.group(1) else "") + lien
            fin = ")" if m.group(5) else ""
        sortie, pos = [avant + fin], m.end()
    return "".join(sortie) + markdown[pos:]


def _date_parts(date: str | None) -> tuple[int, int | None, int | None] | None:
    m = re.match(r"^(-?\d+)(?:-(\d\d)(?:-(\d\d))?)?", date or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)) if m.group(2) else None, int(m.group(3)) if m.group(3) else None


def duree_en_annees(debut: str | None, fin: str | None) -> tuple[int, int] | None:
    """Années révolues entre deux dates (un âge) : (au moins, au plus).

    Les deux nombres sont égaux quand les dates suffisent à trancher (anniversaire passé ou non) ;
    sinon l'écart est d'un an : né le 7/11/1888 et mort en 1934 → 45 ou 46 ans.
    """
    a, b = _date_parts(debut), _date_parts(fin)
    if a is None or b is None:
        return None
    ecart = b[0] - a[0]
    if a[1] and b[1] and (a[1] != b[1] or (a[2] and b[2])):
        anniversaire_passe = (b[1], b[2] or 0) >= (a[1], a[2] or 0)
        n = ecart if anniversaire_passe else ecart - 1
        bornes = (n, n)
    else:
        bornes = (ecart - 1, ecart)
    if bornes[1] < 0:
        return None
    return max(0, bornes[0]), bornes[1]


def texte_duree(bornes: tuple[int, int]) -> str:
    bas, haut = bornes
    if haut == 0:
        return "moins d'un an"
    ans = f"an{'s' if haut > 1 else ''}"
    return f"{haut} {ans}" if bas == haut else f"{bas} ou {haut} {ans}"


ENCART_PLAFOND = 500  # au-delà, l'encart s'arrête et la liste complète reste dans la page


def encart(cx: sqlite3.Connection, o: str, f: dict) -> list[dict]:
    """L'encart de la fiche (comme l'infobox de Wikipédia), d'après la définition de son type.

    La définition (colonne ``encart`` du type, ou du plus proche parent qui en a une) est une liste
    d'entrées, chacune d'une sorte : ``lien`` (fiches liées par ce type de lien ; un lien daté —
    naissance, apparition… — donne « date · lieu »), ``inverse`` (fiches qui lient celle-ci ;
    ``compte`` : leur nombre seulement), ``axe`` (classements sur cet axe), ``champ``, ``sorte``
    (une propriété calculée du modèle, par son code : « periode », « duree »… ; calculée selon sa recette) ; ``univers``
    (toujours en tête). Elle se règle dans l'écran des modèles (colonne « Dans l'encart »). ``max`` : nombre de
    lignes visibles (4 par défaut) ; la liste est donnée en entier (jusqu'à ENCART_PLAFOND) et
    l'interface fait défiler le reste. Renvoie [{libelle, valeurs: [[{texte, id?, date?}…]…], max, reste}] ;
    une entrée vide n'est pas montrée.
    """
    definition = None
    for t in ascendance(cx, f["_type_id"]):
        r = cx.execute("SELECT encart FROM type WHERE objet_id=?", (t,)).fetchone()
        if r and r[0]:
            definition = json.loads(r[0])
            break
    lignes = []
    # l'univers est toujours en tête, à part (Kothor, 20/12) ; les tags (Sorte, Forme…) n'y vont plus : ils sont sur
    # la ligne « Tags » de la fiche. Seules les propriétés du modèle et les lignes calculées restent.
    for e in [{"sorte": "univers", "libelle": "Univers"}] + [x for x in definition or []
                                                            if not modeles.hors_encart(x)]:
        valeurs, total = [], 0
        maxi = e.get("max", 4)
        if "lien" in e or "inverse" in e:
            sortant = "lien" in e
            ici, autre = ("source_id", "cible_id") if sortant else ("cible_id", "source_id")
            rows = cx.execute(
                f"SELECT r.{autre}, t.role_temps FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                f"JOIN objet x ON x.id = r.{autre} WHERE r.{ici} = ? AND t.code = ? AND x.supprime_le IS NULL "
                "ORDER BY r.ordre, r.id", (o, e.get("lien") or e.get("inverse"))).fetchall()
            total = len(rows)
            if e.get("compte"):
                valeurs = [[{"texte": f"{total:,}".replace(",", "\u202f")}]] if total else []
                total = len(valeurs)
            else:
                # la propriété telle quelle : le nom de chaque fiche liée (Kothor, 21/12 : plus de « date · lieu »
                # ni de détails à choisir ; ce qui se calcule passe par une propriété calculée)
                valeurs = [[{"texte": nom_principal(cx, autre_id), "id": autre_id}]
                           for autre_id, _ in rows[:ENCART_PLAFOND]]
            if sortant and not e.get("compte"):  # « fiches ou date » : la valeur tapée à la place d'une fiche
                for v in cx.execute("SELECT v.* FROM valeur v JOIN champ c ON c.id = v.champ_id JOIN type_relation t "
                                    "ON t.id = c.lien_id WHERE v.objet_id = ? AND t.code = ? AND c.lien_sens = "
                                    "'sortant' ORDER BY v.id", (o, e["lien"])).fetchall():
                    valeurs.append([{"texte": _valeur_affichee(v), "date": v["date_giga"] is not None}])
                    total += 1
        elif "axe" in e:
            termes = [c["terme"] for c in f["classements_detail"] if c["axe_code"] == e["axe"]]
            total = len(termes)
            valeurs = [[{"texte": x}] for x in termes[:ENCART_PLAFOND]]
        elif "champ" in e:
            vals = [c["valeur"] for c in f["champs"] if c["champ"] == e["champ"]]
            total = len(vals)
            valeurs = [[{"texte": v, "date": bool(re.match(r"^-?\d+(-\d\d){0,2}$", v))
                         and e.get("nature") == "date"}] for v in vals[:ENCART_PLAFOND]]
            if vals and cx.execute("SELECT 1 FROM champ c JOIN valeur v ON v.champ_id = c.id WHERE v.objet_id = ? "
                                   "AND c.code = ? AND c.nature = 'choix'", (o, e["champ"])).fetchone():
                valeurs = [[{"texte": x, "option": True} for x in choix.lire(v)] for v in vals[:ENCART_PLAFOND]]
        elif e.get("sorte") == "univers":
            valeurs = [[{"texte": u, "pastille": f.get("pastilles", {}).get(u)}] for u in f["univers"]]
            total = len(valeurs)
        elif e.get("sorte"):  # une propriété calculée : sa recette (omnipotent/edition/recettes.py)
            from omnipotent import proprietes_calculees
            from omnipotent.edition import recettes
            d = proprietes_calculees.definition(cx, f["_type_id"], e["sorte"])
            valeurs = recettes.calculer(cx, o, d, f["periode"])[:ENCART_PLAFOND] if d else []
            total = len(valeurs)
        if valeurs:
            reste = max(0, total - len(valeurs))
            # ce que l'encart montre en entier (même en défilant) n'est plus répété dans la page
            cache = {k: e[k] for k in ("lien", "inverse", "axe", "champ", "sorte") if k in e} if not reste else {}
            lignes.append({"libelle": e.get("libelle", ""), "valeurs": valeurs, "max": maxi,
                           "reste": reste, "cache": cache})
    return lignes


LISTE_LONGUE = 6  # à partir de combien de fiches liées une liste s'affiche en tableau


DATE_DANS_LE_NOM = re.compile(r"\s*\((~|vers |env\. ?)?(-?\d{1,9})\)$")  # « Précariat pakistanais (~2020) »


def _detailler(cx: sqlite3.Connection, g: dict) -> None:
    """Une longue liste de fiches liées devient un tableau : date et champs de chaque fiche.

    La date est celle de la fiche (champ « début »), sinon celle écrite à la fin de son nom
    (« (~2020) » : « vers 2020 », et le nom s'affiche sans elle). Les champs repris sont ceux que
    la moitié au moins des fiches ont (« Total (fin) » pour des populations).
    """
    comptes: dict[str, int] = {}
    for lie in g["objets"]:
        lie["champs"] = {}
        for v in cx.execute("SELECT c.code, v.* FROM valeur v JOIN champ c ON c.id = v.champ_id "
                            "WHERE v.objet_id=? AND v.date_giga IS NULL ORDER BY c.code, v.id", (lie["id"],)):
            if v["code"] not in lie["champs"]:
                lie["champs"][v["code"]] = _valeur_affichee(v)
                comptes[v["code"]] = comptes.get(v["code"], 0) + 1
        if not lie.get("date"):
            # une faction, un personnage… : dates de ses événements de début et de fin (apparition, mort…)
            for r in cx.execute(
                    "SELECT t.role_temps, v.date_giga, v.date_reste, v.date_precision FROM relation r "
                    "JOIN type_relation t ON t.id = r.type_relation_id JOIN valeur v ON v.objet_id = r.cible_id "
                    "JOIN champ c ON c.id = v.champ_id AND c.code = 'début' WHERE r.source_id=? "
                    "AND t.role_temps IN ('debut', 'fin') AND v.date_giga IS NOT NULL ORDER BY r.id, v.id",
                    (lie["id"],)):
                lie.setdefault(r[0], formater_date(r[1], r[2], r[3]))
            m = DATE_DANS_LE_NOM.search(lie["nom"])
            if m and not (lie.get("debut") or lie.get("fin")):
                lie["date_nom"] = ("vers " if m.group(1) else "") + m.group(2)
                lie["nom_court"] = lie["nom"][:m.start()]
    g["colonnes"] = sorted(c for c, n in comptes.items() if 2 * n >= len(g["objets"]))[:3]
    dates = sum(1 for x in g["objets"] if x.get("date") or x.get("debut") or x.get("fin") or x.get("date_nom"))
    g["tableau"] = bool(g["colonnes"]) or 2 * dates >= len(g["objets"])
    if g["tableau"]:  # dans l'ordre chronologique (début, sinon fin), les fiches sans date à la fin
        g["objets"].sort(key=lambda x: _cle_date(x.get("date") or x.get("debut") or x.get("fin")))


def _cle_date(texte: str | None) -> tuple:
    if not texte:
        return (1, 0, 0, 0)
    m = re.match(r"^(-?\d+)(?:-(\d\d))?(?:-(\d\d))?", texte)
    return (0, int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0)) if m else (1, 0, 0, 0)


def fiche(cx: sqlite3.Connection, o: str, limite_relations: int | None = 50, entrantes: bool = True,
          avec_encart: bool = True) -> dict:
    """Tout ce qu'on sait d'un objet, sous une forme lisible."""
    obj = cx.execute("SELECT * FROM objet WHERE id=?", (o,)).fetchone()
    if not obj:
        raise ErreurEdition(f"objet inconnu : {o}")
    note = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (o,)).fetchone()
    champs = [{"champ": v["code"], "valeur": _valeur_affichee(v)} for v in cx.execute(
        "SELECT c.code, v.* FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id=? ORDER BY c.code, v.id",
        (o,))]
    lignes_classement = cx.execute(
        "SELECT a.code, t.libelle, c.provenance, a.libelle FROM classement c JOIN terme t ON t.id = c.terme_id "
        "JOIN axe a ON a.id = t.axe_id WHERE c.objet_id=? ORDER BY a.code, t.libelle", (o,)).fetchall()
    classements = [f"{r[0]}:{r[1]}" + (" (calculé)" if r[2] == "calculé" else "") for r in lignes_classement]
    classements_detail = [{"ref": f"{r[0]}:{r[1]}", "axe": r[3] or r[0], "axe_code": r[0], "terme": r[1],
                           "calcule": r[2] == "calculé"}
                          for r in lignes_classement]
    # pour une source : les fiches qui la citent (directement, ou par un de leurs liens)
    citant = ("SELECT DISTINCT o.id FROM citation c LEFT JOIN relation r ON c.cible_table = 'relation' "
              "AND r.id = CAST(c.cible_id AS INTEGER) JOIN objet o ON o.id = CASE c.cible_table "
              "WHEN 'objet' THEN c.cible_id WHEN 'valeur' THEN (SELECT v.objet_id FROM valeur v "
              "WHERE v.id = CAST(c.cible_id AS INTEGER)) ELSE r.source_id END WHERE c.source_id=? AND o.supprime_le IS NULL")
    cite_total = cx.execute(f"SELECT count(*) FROM ({citant})", (o,)).fetchone()[0]
    cite_par = [{"id": r[0], "nom": nom_principal(cx, r[0]), "type": type_de(cx, r[0])}
                for r in cx.execute(citant + (" LIMIT ?" if limite_relations else ""),
                                    (o, limite_relations) if limite_relations else (o,))]

    deja: set[str] = set()  # fiches déjà liées en sortant

    def groupes(sql: str, sens: str) -> dict[str, dict]:
        res: dict[str, dict] = {}
        for r in cx.execute(sql, (o,)):
            autre = r["cible_id"] if sens == "sortant" else r["source_id"]
            if sens == "entrant" and autre in deja:
                continue  # déjà affiché dans l'autre sens (Mort → « Mort de Makhno », qui la lie en retour)
            libelle = r["libelle"] if sens == "sortant" else (r["libelle_inverse"] or r["libelle"])
            if sens == "entrant" and not r["libelle_inverse"] and not r["symetrique"]:
                # pas de libellé inverse : le lien d'origine, avec la base d'où il vient (« Histoire:Personnages »)
                origine = r["code"].split(":", 1)[0] if ":" in r["code"] else r["code"]
                libelle = f"{r['libelle']} (depuis {origine})"
            g = res.setdefault(libelle, {"type_relation": r["code"], "objets": [], "total": 0})
            g["total"] += 1
            if limite_relations is None or len(g["objets"]) < limite_relations:
                lie = {"id": autre, "nom": nom_principal(cx, autre)}
                if r["dg"] is not None:
                    lie["date"] = formater_date(r["dg"], r["dr"], r["dp"])
                if sens == "sortant" and r["role_temps"] in ("debut", "fin"):
                    # naissance, mort, apparition… : on affiche la date et le lieu de l'événement
                    g["role"] = r["role_temps"]
                    lie["date"] = _date_effective(cx, autre, "début")
                    lie["lieux"] = _lieux(cx, autre)
                g["objets"].append(lie)
        return res

    # les liens vers des fiches de la corbeille sont masqués (ils reviennent si on les restaure)
    # les fiches liées datées (événements…) viennent dans l'ordre chronologique, les autres ensuite
    # (la sienne, sinon celle de son événement de début : événement prolongé)
    propre = ("(SELECT v.id FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = a.id "
              "AND c.code = 'début' AND v.date_giga IS NOT NULL ORDER BY v.id LIMIT 1)")
    datees = ",".join("'" + t.replace("'", "''") + "'" for t in formes.types_dates(cx)) or "''"
    liee = formes.sql_valeur_liee("a.id", "'debut'")
    liee = f"CASE WHEN a.type_id IN ({datees}) THEN {liee} END"

    def date(col: str) -> str:
        return f"(SELECT v.{col} FROM valeur v WHERE v.id = coalesce({propre}, {liee}))"

    base = ("SELECT r.*, t.code, t.libelle, t.libelle_inverse, t.symetrique, t.role_temps, "
            f"{date('date_giga')} AS dg, {date('date_reste')} AS dr, "
            f"{date('date_precision')} AS dp FROM relation r "
            "JOIN type_relation t ON t.id = r.type_relation_id JOIN objet a ON a.id = r.{autre} "
            "WHERE a.supprime_le IS NULL AND r.{ici}=? ORDER BY t.libelle, dg IS NULL, dg, dr, r.ordre, r.id")
    sortantes = groupes(base.format(autre="cible_id", ici="source_id"), "sortant")
    deja.update(r[0] for r in cx.execute("SELECT cible_id FROM relation WHERE source_id=?", (o,)))
    entrantes = groupes(base.format(autre="source_id", ici="cible_id"), "entrant") if entrantes else {}
    for g in [*sortantes.values(), *entrantes.values()]:
        if len(g["objets"]) >= LISTE_LONGUE and not g.get("role"):
            _detailler(cx, g)
    # « Lieu de naissance » rejoint « Naissance » (affiché « 1888 · Houlaïpole ») au lieu d'être répété
    for role in ("debut", "fin"):
        evenement = next((g for g in sortantes.values() if g.get("role") == role), None)
        lieux = _lieux(cx, o, f"lieu-{role}")
        if evenement and lieux:
            for lie in evenement["objets"]:
                lie["lieux"] += [x for x in lieux if x not in lie["lieux"]]
            for libelle in [k for k, g in sortantes.items() if g["type_relation"] in {
                    r[0] for r in cx.execute("SELECT code FROM type_relation WHERE role_temps=?", (f"lieu-{role}",))}]:
                del sortantes[libelle]
    # dates de la fiche : les siennes (événement), sinon celles de ses événements de début et de fin
    periode = {"debut": _date_champ(cx, o, "début", False), "fin": _date_champ(cx, o, "fin", False)}
    periode["propre"] = bool(periode["debut"] or periode["fin"])  # dates de l'événement lui-même
    # sinon celles de ses événements de début et de fin ; jamais en plus de ses propres dates : un événement
    # daté qui clôt une période (« Fin de période : … (1867–1917) ») ne prend pas la date de cette période
    for role in ("debut", "fin"):
        if not periode["propre"] and not periode[role]:
            evenement = next((g for g in sortantes.values() if g.get("role") == role), None)
            periode[role] = next((x["date"] for x in evenement["objets"] if x.get("date")), None) if evenement else None
        if not periode["propre"] and not periode[role]:  # la date tapée à la place de l'événement (Naissance…)
            periode[role] = _date_champ(cx, o, "début" if role == "debut" else "fin")
    if not periode["fin"] and formes.en_cours(cx, o):  # pas fini (événement prolongé, période…)
        periode["fin"], periode["en_cours"] = "en cours", True
    # univers de la fiche : les plus précis (« Divergence : Thanarchy » plutôt que « Univers réels »)
    univers = univers_precis(cx, [o]).get(o, [])
    citations = [{"source": nom_principal(cx, r["source_id"]), "source_id": r["source_id"],
                  "localisation": r["localisation"], "extrait": r["extrait"], "traduction": r["traduction"],
                  "commentaire": r["commentaire"], "role": r["role"], "rang": r["rang"]}
                 for r in cx.execute("SELECT * FROM citation WHERE cible_table='objet' AND cible_id=? "
                                     "ORDER BY rang IS NULL, rang, id", (o,))]
    jeux: dict[tuple, str | None] = {}
    for c in citations:  # source avec un jeu de données joint, et repère de ligne : lien vers la ligne
        if tableaux.est_repere(c["localisation"]):
            k = (c["source_id"], tableaux.separer(c["localisation"])[0])
            if k not in jeux:
                jeux[k] = jeu_de_donnees(cx, *k)
            if jeux[k]:
                c["tableau"] = jeux[k]
    cites_proprietes = _citations_proprietes(cx, o, note[0] if note else None, citations)
    historique = [{"le": r["le"], "auteur": r["auteur"], "action": r["action"],
                   "resume": resumer_changement(cx, r["action"], r["avant"], r["apres"], r["auteur"])}
                  for r in cx.execute("SELECT le, auteur, action, avant, apres FROM historique WHERE table_nom='objet' "
                                      "AND ligne_id=? ORDER BY id DESC LIMIT 5", (o,))]
    resultat = {
        "id": o, "notion_id": obj["notion_id"], "type": type_de(cx, o), "_type_id": obj["type_id"],
        "type_libelle": libelle_famille(cx, obj["type_id"]),
        "noms": [{"texte": r[0], "sorte": r[1]} for r in cx.execute(
            "SELECT texte, sorte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id", (o,))],
        "etat_redaction": obj["etat_redaction"], "statut_canonique": obj["statut_canonique"],
        "champs": champs, "classements": classements, "classements_detail": classements_detail,
        # propriétés déclarées par la fiche elle-même (aucune autre fiche ne les a)
        "proprietes_fiche": [{"code": r[0], "nature": r[1]} for r in cx.execute(
            "SELECT code, nature FROM champ WHERE objet_id = ? ORDER BY code COLLATE NOCASE", (o,))],
        "univers": univers, "pastilles": {u: p for u, p in pastilles_univers(cx).items() if u in univers},
        "periode": periode,
        "cite_par": cite_par, "cite_par_total": cite_total,
        "relations": sortantes, "relations_entrantes": entrantes,
        "note": note[0] if note else "", "note_affichee": note_affichee(cx, note[0] if note else ""),
        "article": sujets.decouper(note[0] if note else ""),
        "citations": citations,
        "citations_proprietes": cites_proprietes,
        "desaccords": _desaccords(cx, cites_proprietes),
        "recoupements": _recoupements(cx, cites_proprietes),
        "historique": historique, "modifie_le": obj["modifie_le"], "supprime_le": obj["supprime_le"],
    }
    resultat["fichiers"] = fichiers_joints(cx, o, resultat["note"])
    _situer(cx, citations + cites_proprietes)  # d'où parle chaque source : « camp : … »
    if not avec_encart:  # photo pour l'historique (Edition._etat) : seulement les données de la fiche, sans ce que
        # l'écran calcule pour l'afficher (ordre des propriétés, encart, sous-éléments…) : ~0,6 s de moins par photo,
        # soit des heures sur une correction en masse de milliers de fiches (Kothor, 22/12, régions recopiées)
        resultat |= {"dates_calendriers": [], "encart": [], "defauts": [], "obligatoires": [], "tags": [],
                     "proprietes": [], "pointent_ici": [], "parents": [], "sous_elements": {}}
        del resultat["_type_id"]
        return resultat
    resultat["article_affiche"] = sujets.a_afficher(resultat["note_affichee"])
    resultat["certitudes"] = lister_certitudes(cx)
    resultat["dates_calendriers"] = calendriers.dates_de_la_fiche(cx, o)
    resultat["encart"] = encart(cx, o, resultat) if avec_encart else []
    resultat["defauts"] = modeles.defauts_fiche(cx, o)
    resultat["obligatoires"] = modeles.obligatoires_fiche(cx, o)
    resultat["tags"] = tags.lignes_fiche(cx, o)
    from omnipotent.edition import proprietes
    resultat["proprietes"] = proprietes.de_la_fiche(cx, o, resultat)
    resultat["pointent_ici"] = proprietes.pointent_ici(cx, o, limite_relations)
    from omnipotent.edition import hierarchie  # sous-éléments (rôle parent) : fils des parents, bloc en arbre
    resultat["parents"] = hierarchie.chemins(cx, o)
    resultat["sous_elements"] = {"titre": hierarchie.titre(cx, o),
                                 "total": len(hierarchie.enfants_ids(cx, o, hierarchie.types_parent(cx))),
                                 "possible": hierarchie.a_une_hierarchie(cx, o),
                                 # codes des types de lien au rôle parent : leurs liens entrants sont dans ce bloc,
                                 # pas parmi les liens « à plat » du mode Modifier
                                 "types": [r[0] for r in cx.execute(
                                     "SELECT code FROM type_relation WHERE role_temps = ?", (hierarchie.ROLE,))]}
    del resultat["_type_id"]
    return resultat


def fichiers_joints(cx: sqlite3.Connection, o: str, note: str = "") -> list[dict]:
    """Les fichiers joints à la fiche ; ``dans_la_note`` : la note l'affiche déjà (la page ne le répète pas) ;
    ``tableau`` : un jeu de données (CSV, TSV, TAB), que l'interface affiche en tableau."""
    affiches = fichiers.dans_la_note(note)
    res = []
    for r in cx.execute("SELECT chemin, type_mime, legende FROM piece_jointe WHERE objet_id=? ORDER BY id", (o,)):
        x = {"chemin": r["chemin"], "type_mime": r["type_mime"], "legende": r["legende"],
             "url": fichiers.URL + r["chemin"], "image": (r["type_mime"] or "").startswith("image/"),
             "dans_la_note": r["chemin"] in affiches}
        if tableaux.est_tableau(r["chemin"]):
            x["tableau"] = True
        res.append(x)
    return res


def jeux_de_donnees(cx: sqlite3.Connection, source: str) -> list[tuple[str, str | None]]:
    """(chemin, légende) des jeux de données joints à une source, le plus récent d'abord."""
    return [(r[0], r[1]) for r in cx.execute("SELECT chemin, legende FROM piece_jointe WHERE objet_id=? "
                                             "ORDER BY id DESC", (source,)) if tableaux.est_tableau(r[0])]


def jeu_de_donnees(cx: sqlite3.Connection, source: str, fichier: str | None = None) -> str | None:
    """Le chemin du jeu de données joint à une source : celui dont la légende est ``fichier`` (majuscules
    indifférentes), sinon le plus récent ; None s'il n'y en a pas (ou pas de ce nom)."""
    jeux = jeux_de_donnees(cx, source)
    if fichier:
        return next((c for c, leg in jeux if (leg or "").strip().lower() == fichier.strip().lower()), None)
    return jeux[0][0] if jeux else None


def fiches_du_fichier(cx: sqlite3.Connection, chemin: str) -> list[dict]:
    """Les fiches (sources) auxquelles un fichier est joint, avec sa légende."""
    return [{"id": r[0], "nom": nom_principal(cx, r[0]), "legende": r[1]} for r in cx.execute(
        "SELECT p.objet_id, p.legende FROM piece_jointe p JOIN objet o ON o.id=p.objet_id "
        "WHERE p.chemin=? AND o.supprime_le IS NULL ORDER BY p.id", (chemin,))]


def fiche_en_texte(f: dict) -> str:
    lignes = [f"# {f['noms'][0]['texte'] if f['noms'] else f['id']}"
              + (f"   [DANS LA CORBEILLE depuis le {f['supprime_le']}]" if f.get("supprime_le") else ""),
              f"id : {f['id']}   type : {f['type']}   état : {f['etat_redaction']}   statut : {f['statut_canonique']}"]
    autres = [n["texte"] + (f" ({n['sorte']})" if n["sorte"] != "alias" else "") for n in f["noms"][1:]]
    if autres:
        lignes.append("autres noms : " + " ; ".join(autres))
    if f.get("defauts"):
        lignes.append("\n## Écarts au modèle")
        lignes += [f"- {d['message']} (modèle « {d['modele_libelle']} »)" for d in f["defauts"]]
    dc = f.get("dates_calendriers") or {}
    for nom in [c for c in dc.get("calendriers", []) if c != "Grégorien"]:
        d = next((x["texte"] for x in dc["debut"] if x["calendrier"] == nom), None)
        fin = next((x["texte"] for x in dc["fin"] if x["calendrier"] == nom), None)
        if d or fin:
            lignes.append(f"{nom} : {d or '?'}" + (f" – {fin}" if fin else ""))
    if f["champs"]:
        lignes.append("\n## Champs")
        lignes += [f"- {c['champ']} : {c['valeur']}" for c in f["champs"]]
    if f["classements"]:
        lignes.append("\n## Classements")
        lignes += [f"- {c}" for c in f["classements"]]
    for titre, cle in (("Relations", "relations"), ("Relations entrantes", "relations_entrantes")):
        if f[cle]:
            lignes.append(f"\n## {titre}")
            for libelle, g in f[cle].items():
                noms = ", ".join(f"{x['nom']} [{x['id']}]" for x in g["objets"])
                reste = g["total"] - len(g["objets"])
                lignes.append(f"- {libelle} : {noms}" + (f" … et {reste} autres (--tout)" if reste else ""))
    if f["note"]:
        lignes += ["\n## Note", f["note"]]
    if f.get("fichiers"):
        lignes.append("\n## Fichiers joints")
        lignes += [f"- {x['legende'] or '(sans légende)'} : fichier:{x['chemin']}"
                   + (" (affiché dans la note)" if x["dans_la_note"] else "") for x in f["fichiers"]]
    if f["citations"]:
        lignes.append("\n## Sources")
        for c in f["citations"]:
            tete = f"{c['rang']}." if c["rang"] else "-"
            lignes.append(f"{tete} {c['source']}" + (f" — {c['localisation']}" if c["localisation"] else "")
                          + (f" [{c['role']}]" if c["role"] not in ("confirme", None) else ""))
            lignes += [f"   {x}" for x in (c["extrait"], c["traduction"], c["commentaire"]) if x]
    if f.get("citations_proprietes"):
        lignes.append("\n## Sources des propriétés")
        for c in f["citations_proprietes"]:
            tete = f"{c['rang']}." if c["rang"] else "-"
            dit = f" — dit : {c['valeur_citee']}" if c.get("valeur_citee") else ""
            lignes.append(f"{tete} {c['sur']} ({c['valeur']}){dit} : {c['source']}"
                          + (f" — {c['localisation']}" if c["localisation"] else "")
                          + (f" [{c['role']}]" if c["role"] not in ("confirme", None) else ""))
            lignes += [f"   {x}" for x in (c["extrait"], c["traduction"], c["commentaire"]) if x]
        for r in f.get("recoupements", []):  # camps : sources qui ne remontent à aucune fiche commune
            situees = f" dont {r['non_situees']} non située(s)" if r["non_situees"] else ""
            lignes.append(f"   {r['sur']} ({r['valeur']}) : {r['sources']} source(s), {r['camps']} camp(s){situees}")
        for d in f.get("desaccords", []):
            autres = " ; ".join(f"{a['valeur']} ({a['camps']} camp(s))" for a in d["autres"])
            lignes.append(f"   désaccord sur {d['sur']} : retenue {d['retenue']} ({d['camps']} camp(s)) ; autres : {autres}")
    if f["historique"]:
        lignes.append("\n## Derniers changements")
        lignes += [f"- {h['le']} {h['auteur']} : {h['resume']}" for h in f["historique"]]
    return "\n".join(lignes)
