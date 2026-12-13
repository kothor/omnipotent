"""Lecture et édition de la base, pour la ligne de commande (et plus tard l'interface).

Toute modification passe par ``Edition`` : elle se fait dans une transaction, met à jour la
recherche plein texte et laisse une ligne d'historique (auteur, avant, après) sur l'objet.
Un objet ainsi modifié n'est plus écrasé par un nouvel import Notion.

Rien n'est codé en dur : types, champs, axes, termes et types de relations sont lus dans les
catalogues de la base. Ce module refuse ce qui n'y figure pas, sauf demande explicite
(``creer_champ``).
"""

import json
import re
import sqlite3
import uuid

from omnipotent import calendriers
from omnipotent import lignes as lignes_temporelles
from omnipotent.organisation import AXE_UNIVERS
from omnipotent.temps import Instant, analyser_date, formater_date

ESPACE = uuid.UUID("6f6d6e69-706f-7465-6e74-2d6e6f74696f")  # le même que l'import (sources par URL)
MAINTENANT = "strftime('%Y-%m-%dT%H:%M:%SZ','now')"


class ErreurEdition(Exception):
    """Demande impossible : référence inconnue ou ambiguë, valeur illisible…"""


# -- lecture ----------------------------------------------------------------------------------------

def nom_principal(cx: sqlite3.Connection, o: str) -> str:
    r = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id", (o,)).fetchone()
    return r[0] if r else o


def resoudre(cx: sqlite3.Connection, ref: str) -> str:
    """Identifiant d'un objet à partir de son identifiant, de son identifiant Notion ou de son nom exact."""
    ref = ref.strip()
    if cx.execute("SELECT 1 FROM objet WHERE id=?", (ref,)).fetchone():
        return ref
    hexa = ref.replace("-", "").lower()
    if re.fullmatch(r"[0-9a-f]{32}", hexa):
        r = cx.execute("SELECT id FROM objet WHERE notion_id=?", (hexa,)).fetchone()
        if r:
            return r[0]
    ids = [r[0] for r in cx.execute("SELECT DISTINCT objet_id FROM nom WHERE texte = ? COLLATE NOCASE", (ref,))]
    if len(ids) == 1:
        return ids[0]
    if not ids:
        raise ErreurEdition(f"aucun objet « {ref} » (chercher d'abord avec « chercher »)")
    def indices(i: str) -> str:  # quelques classements, pour reconnaître le bon (univers…)
        termes = [r[0] for r in cx.execute("SELECT DISTINCT t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id "
                                           "WHERE c.objet_id=? ORDER BY t.libelle LIMIT 4", (i,))]
        return f" — {', '.join(termes)}" if termes else ""
    choix = "\n".join(f"  {i}  [{type_de(cx, i)}] {nom_principal(cx, i)}{indices(i)}" for i in ids[:20])
    raise ErreurEdition(f"« {ref} » désigne {len(ids)} objets, préciser l'identifiant :\n{choix}")


def type_de(cx: sqlite3.Connection, o: str) -> str:
    r = cx.execute("SELECT t.code FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE o.id=?", (o,)).fetchone()
    return r[0] if r else "?"


def resoudre_type(cx: sqlite3.Connection, code: str) -> str:
    r = cx.execute("SELECT objet_id FROM type WHERE code = ? COLLATE NOCASE", (code.strip(),)).fetchone()
    if not r:
        raise ErreurEdition(f"type inconnu : « {code} » (liste : « types »)")
    return r[0]


def ascendance(cx: sqlite3.Connection, type_id: str) -> list[str]:
    """Le type, puis ses parents jusqu'à la racine."""
    chaine = []
    while type_id and type_id not in chaine:
        chaine.append(type_id)
        r = cx.execute("SELECT parent_id FROM type WHERE objet_id=?", (type_id,)).fetchone()
        type_id = r[0] if r else None
    return chaine


def _sous_types(cx: sqlite3.Connection, type_id: str) -> list[str]:
    return [r[0] for r in cx.execute(
        "WITH RECURSIVE t(id) AS (SELECT ? UNION SELECT type.objet_id FROM type JOIN t ON type.parent_id = t.id) "
        "SELECT id FROM t", (type_id,))]


SANS_UNIVERS = "(sans univers)"


def condition_univers(cx: sqlite3.Connection, univers: str | None, alias: str = "o") -> tuple[str, list]:
    """Condition SQL : l'objet est classé dans cet univers ou un de ses sous-univers, ou en hérite (ligne
    temporelle : ce que sa ligne parente contient avant la divergence, voir omnipotent/lignes.py).

    ``univers`` : libellé d'un terme de l'axe « univers », ou « (sans univers) ». Vide : pas de filtre.
    """
    if not univers:
        return "1", []
    classe = (f"EXISTS (SELECT 1 FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
              f"WHERE c.objet_id = {alias}.id AND a.code = ?")
    if univers == SANS_UNIVERS:
        return "NOT " + classe + ")", [AXE_UNIVERS]
    return lignes_temporelles.condition(cx, _terme_univers(cx, univers), alias)


def _terme_univers(cx: sqlite3.Connection, univers: str) -> str:
    terme = cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? AND t.libelle = ?",
                       (AXE_UNIVERS, univers)).fetchone()
    if not terme:
        raise ErreurEdition(f"univers inconnu : {univers}")
    return terme[0]


def univers_precis(cx: sqlite3.Connection, ids: list[str]) -> dict[str, list[str]]:
    """Univers de chaque fiche, les plus précis seulement (« Divergence : Thanarchy » plutôt que
    « Univers réels » quand la fiche est classée dans les deux)."""
    if not ids:
        return {}
    parents = dict(cx.execute("SELECT t.libelle, p.libelle FROM terme t JOIN terme p ON p.id = t.parent_id "
                              "JOIN axe a ON a.id = t.axe_id WHERE a.code = ?", (AXE_UNIVERS,)).fetchall())
    classes: dict[str, list[str]] = {}
    for i in range(0, len(ids), 500):
        lot = ids[i:i + 500]
        for o, libelle in cx.execute(
                "SELECT c.objet_id, t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a "
                f"ON a.id = t.axe_id WHERE a.code = ? AND c.objet_id IN ({','.join('?' * len(lot))}) "
                "ORDER BY t.libelle", (AXE_UNIVERS, *lot)):
            classes.setdefault(o, []).append(libelle)
    res = {}
    for o, univers in classes.items():
        englobants = set()
        for u in univers:
            p = parents.get(u)
            while p and p not in englobants:
                englobants.add(p)
                p = parents.get(p)
        res[o] = [u for u in univers if u not in englobants]
    return res


# une couleur (« #9b59b6 », « purple ») éventuellement suivie d'un symbole, ou un émoji seul (« 🟣 »)
PASTILLE = re.compile(r"^(?:(#[0-9a-fA-F]{3,8}|[a-zA-Z]+)(?:\s+(\S.{0,3}))?|[^\sa-zA-Z0-9#]{1,4})$")


def pastilles_univers(cx: sqlite3.Connection) -> dict[str, str]:
    """{libellé de l'univers: pastille} ; sans pastille enregistrée, celle de CONFIG["pastilles_univers"]
    (icônes Notion), sinon celle de son parent le plus proche."""
    from omnipotent.notion.importer import CONFIG
    defaut = CONFIG.get("pastilles_univers", {})
    termes = {r[0]: (r[1], r[2], r[3] or defaut.get(r[1])) for r in cx.execute(
        "SELECT t.id, t.libelle, t.parent_id, t.pastille FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ?",
        (AXE_UNIVERS,))}
    res = {}
    for libelle, parent, pastille in termes.values():
        vus = set()
        while not pastille and parent in termes and parent not in vus:
            vus.add(parent)
            _, parent, pastille = termes[parent]
        if pastille:
            res[libelle] = pastille
    return res


def poser_pastille(cx: sqlite3.Connection, univers: str, pastille: str | None) -> None:
    """Change la pastille d'un univers (« 🟣 », « #c0392b », « #c0392b ☭ » ; vide : celle par défaut)."""
    pastille = (pastille or "").strip() or None
    if pastille and not PASTILLE.match(pastille):
        raise ErreurEdition(f"pastille illisible : « {pastille} » (attendu une couleur, par ex. #c0392b, "
                            "éventuellement suivie d'un symbole)")
    n = cx.execute("UPDATE terme SET pastille=? WHERE libelle=? AND axe_id IN (SELECT id FROM axe WHERE code=?)",
                   (pastille, univers, AXE_UNIVERS)).rowcount
    if not n:
        raise ErreurEdition(f"univers inconnu : {univers}")
    cx.commit()


def lister_univers(cx: sqlite3.Connection) -> list[dict]:
    """Les univers en arbre (ordre d'affichage, avec leur profondeur), leur pastille et le nombre de fiches ;
    pour une ligne temporelle, sa ligne parente et sa date de divergence (ou « à part »)."""
    pastilles = pastilles_univers(cx)
    termes = cx.execute("SELECT t.id, t.libelle, t.parent_id, (SELECT count(*) FROM classement c JOIN objet o "
                        "ON o.id = c.objet_id WHERE c.terme_id = t.id AND o.supprime_le IS NULL) FROM terme t "
                        "JOIN axe a ON a.id = t.axe_id WHERE a.code = ? ORDER BY t.libelle", (AXE_UNIVERS,)).fetchall()
    decl = lignes_temporelles.lignes(cx)
    enfants: dict = {}
    for t in termes:
        enfants.setdefault(t[2], []).append(t)
    res: list[dict] = []
    racines = {d["parente"] for d in decl.values()}

    def parcourir(parent, profondeur):
        for t in enfants.get(parent, []):
            u = {"libelle": t[1], "profondeur": profondeur, "fiches": t[3], "pastille": pastilles.get(t[1])}
            d = decl.get(t[0])
            if d and d["parente"]:
                u["parente"], u["divergence"] = d["parente_libelle"], d["divergence_texte"]
            elif d and t[0] not in racines:
                u["a_part"] = True  # ligne sans parente : ni mélangée à l'univers au-dessus, ni héritée
            res.append(u)
            parcourir(t[0], profondeur + 1)
    parcourir(None, 0)
    return res


def chercher(cx: sqlite3.Connection, texte: str, type_code: str | None = None, limite: int = 20,
             univers: str | None = None) -> list[dict]:
    """Recherche plein texte (noms d'abord, puis notes), accents et casse ignorés."""
    mots = [m for m in re.split(r"\s+", texte.strip()) if m]
    if not mots:
        return []
    requete = " ".join('"' + m.replace('"', '""') + '"' for m in mots)
    sql = ("SELECT r.objet_id, bm25(recherche, 0, 10, 1) AS score FROM recherche r "
           "JOIN objet o ON o.id = r.objet_id WHERE recherche MATCH ? AND o.supprime_le IS NULL")
    params: list = [requete]
    if type_code:
        types = _sous_types(cx, resoudre_type(cx, type_code))
        sql += f" AND o.type_id IN ({','.join('?' * len(types))})"
        params += types
    cond, p = condition_univers(cx, univers)
    sql += " AND " + cond
    params += p
    sql += " ORDER BY score LIMIT ?"
    params.append(limite)
    resultats = []
    terme = _terme_univers(cx, univers) if univers and univers != SANS_UNIVERS else None
    for o, _ in cx.execute(sql, params).fetchall():
        r = {"id": o, "type": type_de(cx, o), "nom": nom_principal(cx, o)}
        if terme and (source := lignes_temporelles.herite_de(cx, o, terme)):
            r["herite"] = source  # visible ici par héritage d'une ligne parente
        resultats.append(r)
    exact = texte.strip().casefold()
    resultats.sort(key=lambda r: r["nom"].casefold() != exact)  # le nom exact en tête
    return resultats


def lister(cx: sqlite3.Connection, type_code: str, decalage: int = 0, limite: int = 100,
           filtre: str | None = None) -> dict:
    """Objets d'un type (sous-types compris), par ordre alphabétique, page par page."""
    types = _sous_types(cx, resoudre_type(cx, type_code))
    marques = ",".join("?" * len(types))
    sql = (f"FROM objet o JOIN nom n ON n.objet_id = o.id AND n.sorte = 'principal' "
           f"JOIN type t ON t.objet_id = o.type_id WHERE o.type_id IN ({marques}) AND o.supprime_le IS NULL")
    params: list = list(types)
    if filtre and filtre.strip():
        sql += " AND n.texte LIKE ? ESCAPE '\\'"
        params.append("%" + filtre.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    total = cx.execute(f"SELECT count(DISTINCT o.id) {sql}", params).fetchone()[0]
    lignes = cx.execute(f"SELECT o.id, t.code, min(n.texte) AS nom {sql} GROUP BY o.id "
                        f"ORDER BY nom COLLATE NOCASE LIMIT ? OFFSET ?", [*params, limite, decalage]).fetchall()
    objets = [{"id": r[0], "type": r[1], "nom": r[2], "dates": {}} for r in lignes]
    # colonnes de dates : les champs de nature « date » remplis sur cette page (début, fin…)
    par_id = {o["id"]: o for o in objets}
    colonnes: list[str] = []
    if objets:
        for v in cx.execute(
                "SELECT v.objet_id, c.code, v.* FROM valeur v JOIN champ c ON c.id = v.champ_id "
                f"WHERE c.nature = 'date' AND v.objet_id IN ({','.join('?' * len(objets))}) "
                "ORDER BY c.code = 'fin', c.code, v.id", list(par_id)):
            par_id[v[0]]["dates"].setdefault(v[1], _valeur_affichee(v))
            if v[1] not in colonnes:
                colonnes.append(v[1])
    return {"total": total, "objets": objets, "colonnes": colonnes, "sous_types": len(types) > 1}


def _valeur_affichee(v: sqlite3.Row) -> str:
    if v["date_giga"] is not None:
        return formater_date(v["date_giga"], v["date_reste"], v["date_precision"])
    if v["texte"] is not None:
        return v["texte"]
    if v["nombre"] is not None:
        return f"{v['nombre']:g}"
    return ""


def _date_champ(cx: sqlite3.Connection, o: str, code: str) -> str | None:
    v = cx.execute("SELECT v.* FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = ? AND c.code = ? "
                   "AND v.date_giga IS NOT NULL ORDER BY v.id LIMIT 1", (o, code)).fetchone()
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


def _annees(date: str | None) -> int | None:
    m = re.match(r"^(-?\d+)", date or "")
    return int(m.group(1)) if m else None


ENCART_PLAFOND = 500  # au-delà, l'encart s'arrête et la liste complète reste dans la page


def encart(cx: sqlite3.Connection, o: str, f: dict) -> list[dict]:
    """L'encart de la fiche (comme l'infobox de Wikipédia), d'après la définition de son type.

    La définition (colonne ``encart`` du type, ou du plus proche parent qui en a une) est une liste
    d'entrées, chacune d'une sorte : ``lien`` (fiches liées par ce type de lien ; un lien daté —
    naissance, apparition… — donne « date · lieu »), ``inverse`` (fiches qui lient celle-ci ;
    ``compte`` : leur nombre seulement), ``axe`` (classements sur cet axe), ``champ``, ``periode``
    (dates de la fiche), ``duree`` (années entre début et fin), ``univers``. ``max`` : nombre de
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
    for e in definition or []:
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
                for autre_id, role in rows[:ENCART_PLAFOND]:
                    if sortant and role in ("debut", "fin"):
                        date = _date_champ(cx, autre_id, "début")
                        lieux = _lieux(cx, autre_id) + _lieux(cx, o, f"lieu-{role}")
                        vus = []
                        for x in lieux:
                            if x not in vus:
                                vus.append(x)
                        valeurs.append([{"texte": date or "date inconnue", "id": autre_id, "date": bool(date)}]
                                       + [{"texte": x["nom"], "id": x["id"]} for x in vus[:2]])
                    else:
                        valeurs.append([{"texte": nom_principal(cx, autre_id), "id": autre_id}])
        elif "axe" in e:
            termes = [c["terme"] for c in f["classements_detail"] if c["axe_code"] == e["axe"]]
            total = len(termes)
            valeurs = [[{"texte": x}] for x in termes[:ENCART_PLAFOND]]
        elif "champ" in e:
            vals = [c["valeur"] for c in f["champs"] if c["champ"] == e["champ"]]
            total = len(vals)
            valeurs = [[{"texte": v, "date": bool(re.match(r"^-?\d+(-\d\d){0,2}$", v))
                         and e.get("nature") == "date"}] for v in vals[:ENCART_PLAFOND]]
        elif e.get("sorte") == "periode":
            d, fin = f["periode"].get("debut"), f["periode"].get("fin")
            if d or fin:
                valeurs = [[{"texte": d or "?", "date": bool(d)}] + ([{"texte": fin, "date": True}] if fin else [])]
            total = len(valeurs)
        elif e.get("sorte") == "duree":
            a, b = _annees(f["periode"].get("debut")), _annees(f["periode"].get("fin"))
            if a is not None and b is not None and b >= a:
                valeurs = [[{"texte": f"{b - a} an{'s' if b - a > 1 else ''}"}]]
            total = len(valeurs)
        elif e.get("sorte") == "univers":
            valeurs = [[{"texte": u, "pastille": f.get("pastilles", {}).get(u)}] for u in f["univers"]]
            total = len(valeurs)
        if valeurs:
            reste = max(0, total - len(valeurs))
            # ce que l'encart montre en entier (même en défilant) n'est plus répété dans la page
            cache = {k: e[k] for k in ("lien", "inverse", "axe", "champ", "sorte") if k in e} if not reste else {}
            lignes.append({"libelle": e.get("libelle", ""), "valeurs": valeurs, "max": maxi,
                           "reste": reste, "cache": cache})
            if e.get("sorte") == "periode":  # la même date dans les autres calendriers de l'univers
                dc = f.get("dates_calendriers") or {}
                for nom in [c for c in dc.get("calendriers", []) if c != "Grégorien"]:
                    d = next((x["texte"] for x in dc["debut"] if x["calendrier"] == nom), None)
                    fin = next((x["texte"] for x in dc["fin"] if x["calendrier"] == nom), None)
                    if d or fin:
                        lignes.append({"libelle": f"{e.get('libelle', '')} ({nom})", "max": maxi, "reste": 0,
                                       "cache": {}, "valeurs": [[{"texte": d or "?"}] + ([{"texte": fin}] if fin else [])]})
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
              "WHEN 'objet' THEN c.cible_id ELSE r.source_id END WHERE c.source_id=? AND o.supprime_le IS NULL")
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
                    lie["date"] = _date_champ(cx, autre, "début")
                    lie["lieux"] = _lieux(cx, autre)
                g["objets"].append(lie)
        return res

    # les liens vers des fiches de la corbeille sont masqués (ils reviennent si on les restaure)
    # les fiches liées datées (événements…) viennent dans l'ordre chronologique, les autres ensuite
    date = ("(SELECT v.{col} FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = a.id "
            "AND c.code = 'début' AND v.date_giga IS NOT NULL ORDER BY v.id LIMIT 1)")
    base = ("SELECT r.*, t.code, t.libelle, t.libelle_inverse, t.symetrique, t.role_temps, "
            f"{date.format(col='date_giga')} AS dg, {date.format(col='date_reste')} AS dr, "
            f"{date.format(col='date_precision')} AS dp FROM relation r "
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
    periode = {"debut": _date_champ(cx, o, "début"), "fin": _date_champ(cx, o, "fin")}
    periode["propre"] = bool(periode["debut"] or periode["fin"])  # dates de l'événement lui-même
    for role in ("debut", "fin"):
        if not periode[role]:
            evenement = next((g for g in sortantes.values() if g.get("role") == role), None)
            periode[role] = next((x["date"] for x in evenement["objets"] if x.get("date")), None) if evenement else None
    # univers de la fiche : les plus précis (« Divergence : Thanarchy » plutôt que « Univers réels »)
    univers = univers_precis(cx, [o]).get(o, [])
    citations = [{"source": nom_principal(cx, r["source_id"]), "source_id": r["source_id"],
                  "localisation": r["localisation"], "extrait": r["extrait"], "traduction": r["traduction"],
                  "commentaire": r["commentaire"], "role": r["role"], "rang": r["rang"]}
                 for r in cx.execute("SELECT * FROM citation WHERE cible_table='objet' AND cible_id=? "
                                     "ORDER BY rang IS NULL, rang, id", (o,))]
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
        "univers": univers, "pastilles": {u: p for u, p in pastilles_univers(cx).items() if u in univers},
        "periode": periode, "ligne": _ligne_de(cx, o),
        "cite_par": cite_par, "cite_par_total": cite_total,
        "relations": sortantes, "relations_entrantes": entrantes,
        "note": note[0] if note else "", "note_affichee": note_affichee(cx, note[0] if note else ""),
        "citations": citations,
        "historique": historique, "modifie_le": obj["modifie_le"], "supprime_le": obj["supprime_le"],
    }
    resultat["dates_calendriers"] = calendriers.dates_de_la_fiche(cx, o)
    resultat["encart"] = encart(cx, o, resultat) if avec_encart else []
    del resultat["_type_id"]
    return resultat


def _ligne_de(cx: sqlite3.Connection, o: str) -> dict | None:
    """Si la fiche est celle d'un univers déclaré comme ligne temporelle : sa parente et sa date de divergence."""
    r = cx.execute("SELECT parente_id, divergence_giga, divergence_reste, divergence_precision FROM ligne_temporelle "
                   "WHERE objet_id=?", (o,)).fetchone()
    if not r:
        return None
    return {"parente": nom_principal(cx, r[0]) if r[0] else None, "parente_id": r[0],
            "divergence": formater_date(r[1], r[2], r[3]) if r[1] is not None else None}


def fiche_en_texte(f: dict) -> str:
    lignes = [f"# {f['noms'][0]['texte'] if f['noms'] else f['id']}"
              + (f"   [DANS LA CORBEILLE depuis le {f['supprime_le']}]" if f.get("supprime_le") else ""),
              f"id : {f['id']}   type : {f['type']}   état : {f['etat_redaction']}   statut : {f['statut_canonique']}"]
    autres = [n["texte"] + (f" ({n['sorte']})" if n["sorte"] != "alias" else "") for n in f["noms"][1:]]
    if autres:
        lignes.append("autres noms : " + " ; ".join(autres))
    if f.get("ligne"):
        lignes.append(f"ligne temporelle : part de {f['ligne']['parente']}"
                      + (f" le {f['ligne']['divergence']}" if f["ligne"]["divergence"] else "")
                      if f["ligne"]["parente"] else "ligne temporelle à part (ni mélangée ni héritée)")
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
    if f["citations"]:
        lignes.append("\n## Sources")
        for c in f["citations"]:
            tete = f"{c['rang']}." if c["rang"] else "-"
            lignes.append(f"{tete} {c['source']}" + (f" — {c['localisation']}" if c["localisation"] else "")
                          + (f" [{c['role']}]" if c["role"] not in ("confirme", None) else ""))
            lignes += [f"   {x}" for x in (c["extrait"], c["traduction"], c["commentaire"]) if x]
    if f["historique"]:
        lignes.append("\n## Derniers changements")
        lignes += [f"- {h['le']} {h['auteur']} : {h['resume']}" for h in f["historique"]]
    return "\n".join(lignes)


def libelles_types(cx: sqlite3.Connection) -> dict[str, str]:
    """{code du type: nom affiché}. Le nom de la fiche du type s'il a été changé (« Modifier » sur la fiche
    du type), sinon celui de CONFIG["libelles_types"] (ex. « Événement » s'affiche « Histoire », comme la
    base Notion), sinon le code."""
    from omnipotent.notion.importer import CONFIG
    defaut = CONFIG.get("libelles_types", {})
    res = {}
    for code, nom in cx.execute("SELECT t.code, (SELECT texte FROM nom WHERE objet_id = t.objet_id "
                                "ORDER BY sorte != 'principal', id LIMIT 1) FROM type t"):
        res[code] = nom if nom and nom != code else defaut.get(code, code)
    return res


def libelle_famille(cx: sqlite3.Connection, type_id: str) -> str:
    """Nom affiché du type d'une fiche, avec sa famille : « Histoire · ponctuel » pour un Événement ponctuel,
    « Histoire » pour un Événement, « Personnage » pour un Personnage."""
    libelles = libelles_types(cx)
    codes = [r[0] for t in ascendance(cx, type_id) for r in cx.execute("SELECT code FROM type WHERE objet_id=?", (t,))]
    if not codes:
        return ""
    racine, code = libelles.get(codes[-1], codes[-1]), codes[0]
    if len(codes) == 1:
        return racine
    precis = libelles.get(code, code)
    if precis.startswith(codes[-1] + " "):  # « Événement ponctuel » → « ponctuel »
        precis = precis[len(codes[-1]) + 1:]
    return f"{racine} · {precis}"


def lister_types(cx: sqlite3.Connection, univers: str | None = None) -> list[dict]:
    cond, p = condition_univers(cx, univers)
    comptes = dict(cx.execute(f"SELECT type_id, count(*) FROM objet o WHERE supprime_le IS NULL AND {cond} "
                              "GROUP BY type_id", p).fetchall())
    libelles = libelles_types(cx)
    types = [{"code": r[0], "libelle": libelles.get(r[0], r[0]), "parent": r[1], "objets": comptes.get(r[2], 0)}
             for r in cx.execute("SELECT t.code, p.code, t.objet_id FROM type t LEFT JOIN type p "
                                 "ON p.objet_id = t.parent_id")]
    return sorted(types, key=lambda t: t["libelle"].casefold())  # dans l'ordre des noms affichés


def lister_champs(cx: sqlite3.Connection, type_code: str) -> list[dict]:
    chaine = ascendance(cx, resoudre_type(cx, type_code))
    return [{"code": r[0], "nature": r[1], "type": r[2]} for r in cx.execute(
        f"SELECT c.code, c.nature, t.code FROM champ c JOIN type t ON t.objet_id = c.type_id "
        f"WHERE c.type_id IN ({','.join('?' * len(chaine))}) ORDER BY c.code", chaine)]


def lister_types_relation(cx: sqlite3.Connection, pour: str | None = None) -> list[dict]:
    """Types de relation, avec le nombre d'usages ; ``pour`` = un objet : ceux que son type utilise déjà."""
    if pour:  # compter d'abord les liens des objets de ce type (index), puis nommer les types de relation
        type_id = cx.execute("SELECT type_id FROM objet WHERE id=?", (resoudre(cx, pour),)).fetchone()[0]
        types = _sous_types(cx, ascendance(cx, type_id)[-1])  # toute la famille du type (racine comprise)
        sql = ("SELECT t.code, t.libelle, t.libelle_inverse, t.symetrique, u.n FROM "
               "(SELECT r.type_relation_id, count(*) AS n FROM objet s JOIN relation r ON r.source_id = s.id "
               f" WHERE s.type_id IN ({','.join('?' * len(types))}) GROUP BY r.type_relation_id) u "
               "JOIN type_relation t ON t.id = u.type_relation_id ORDER BY t.code")
        params: list = types
    else:
        sql = ("SELECT t.code, t.libelle, t.libelle_inverse, t.symetrique, count(r.id) FROM type_relation t "
               "LEFT JOIN relation r ON r.type_relation_id = t.id GROUP BY t.id ORDER BY t.code")
        params = []
    return [{"code": r[0], "libelle": r[1], "libelle_inverse": r[2], "symetrique": bool(r[3]), "usages": r[4]}
            for r in cx.execute(sql, params)]


def lister_termes(cx: sqlite3.Connection, axe: str) -> list[str]:
    return [r[0] for r in cx.execute(
        "SELECT t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? ORDER BY t.libelle", (axe,))]


def corbeille(cx: sqlite3.Connection) -> list[dict]:
    """Fiches supprimées, les plus récentes d'abord."""
    return [{"id": r[0], "type": type_de(cx, r[0]), "nom": nom_principal(cx, r[0]), "supprime_le": r[1]}
            for r in cx.execute("SELECT id, supprime_le FROM objet WHERE supprime_le IS NOT NULL "
                                "ORDER BY supprime_le DESC, id")]


def historique(cx: sqlite3.Connection, o: str, limite: int = 20) -> list[dict]:
    return [{**dict(r), "resume": resumer_changement(cx, r["action"], r["avant"], r["apres"], r["auteur"])}
            for r in cx.execute("SELECT le, auteur, action, avant, apres FROM historique WHERE table_nom='objet' "
                                "AND ligne_id=? ORDER BY id DESC LIMIT ?", (o, limite))]


def _nom_ou_id(cx: sqlite3.Connection, o: str) -> str:
    r = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal', id LIMIT 1", (o,)).fetchone()
    return r[0] if r else o


def resumer_changement(cx: sqlite3.Connection, action: str, avant: str | dict | None, apres: str | dict | None,
                       auteur: str = "", maximum: int = 6) -> str:
    """Ce qu'un changement de l'historique a fait, en clair : « note modifiée ; lien ajouté : Géographie → Asie du sud ».

    Compare les deux photos de la fiche (avant / après). Un lien se reconnaît à la fiche visée, pas au libellé
    de son type : un libellé renommé depuis n'est pas pris pour un lien retiré puis ajouté.
    """
    if action == "création":
        return "fiche créée"
    a = json.loads(avant) if isinstance(avant, str) else (avant or {})
    b = json.loads(apres) if isinstance(apres, str) else (apres or {})
    if not a and not b:
        return "réimport depuis Notion (sans détail)" if auteur == "import" else action
    res: list[str] = []
    if a.get("supprimee") != b.get("supprimee"):
        res.append("mise à la corbeille" if b.get("supprimee") else "sortie de la corbeille")
    noms_a = [n["texte"] for n in a.get("noms", [])]
    noms_b = [n["texte"] for n in b.get("noms", [])]
    if noms_a[:1] != noms_b[:1] and noms_a and noms_b:
        res.append(f"nom : {noms_a[0]} → {noms_b[0]}")
    res += [f"autre nom ajouté : {n}" for n in noms_b[1:] if n not in noms_a]
    res += [f"autre nom retiré : {n}" for n in noms_a[1:] if n not in noms_b]
    if a.get("type") != b.get("type") and a.get("type") and b.get("type"):
        res.append(f"type : {a['type']} → {b['type']}")
    if a.get("etat_redaction") != b.get("etat_redaction") and a.get("etat_redaction") and b.get("etat_redaction"):
        res.append(f"état : {a['etat_redaction']} → {b['etat_redaction']}")
    champs_a = {c["champ"]: c["valeur"] for c in a.get("champs", [])}
    champs_b = {c["champ"]: c["valeur"] for c in b.get("champs", [])}
    for c in sorted(set(champs_a) | set(champs_b)):
        x, y = champs_a.get(c), champs_b.get(c)
        if x == y:
            continue
        res.append(f"{c} : {y}" if x is None else f"{c} retiré" if y is None else f"{c} : {x} → {y}")
    if (a.get("note") or "") != (b.get("note") or ""):
        res.append("note ajoutée" if not a.get("note") else "note effacée" if not b.get("note") else "note modifiée")
    terme = lambda c: c.split(":", 1)[-1]
    cl_a, cl_b = set(a.get("classements", [])), set(b.get("classements", []))
    res += [f"classement ajouté : {terme(c)}" for c in sorted(cl_b - cl_a)]
    res += [f"classement retiré : {terme(c)}" for c in sorted(cl_a - cl_b)]
    liens_a = {(o, k) for k, ids in a.get("relations", {}).items() for o in ids}
    liens_b = {(o, k) for k, ids in b.get("relations", {}).items() for o in ids}
    ids_a, ids_b = {o for o, _ in liens_a}, {o for o, _ in liens_b}
    res += [f"lien ajouté : {k} → {_nom_ou_id(cx, o)}" for o, k in sorted(liens_b) if o not in ids_a]
    res += [f"lien retiré : {k} → {_nom_ou_id(cx, o)}" for o, k in sorted(liens_a) if o not in ids_b]
    src_a = {tuple(c) for c in a.get("citations", [])}
    src_b = {tuple(c) for c in b.get("citations", [])}
    res += [f"source ajoutée : {c[1] or _nom_ou_id(cx, c[0])}" for c in sorted(src_b - src_a, key=str)]
    res += [f"source retirée : {c[1] or _nom_ou_id(cx, c[0])}" for c in sorted(src_a - src_b, key=str)]
    if a.get("ligne") != b.get("ligne"):
        lb = b.get("ligne")
        res.append("n'est plus une ligne temporelle" if lb is None
                   else f"ligne temporelle : part de {_nom_ou_id(cx, lb['parente'])}"
                   + (f" le {lb['divergence']}" if lb.get("divergence") else "") if lb["parente"]
                   else "ligne temporelle à part")
    if not res:
        return ("réimport depuis Notion" if auteur == "import" else action) + " (sans changement visible)"
    if len(res) > maximum:
        res = res[:maximum] + [f"et {len(res) - maximum} autres changements"]
    return " ; ".join(res)


# -- édition ----------------------------------------------------------------------------------------

class Edition:
    """Modifications d'un auteur, chacune dans une transaction, avec historique."""

    def __init__(self, cx: sqlite3.Connection, auteur: str):
        if not auteur.strip():
            raise ErreurEdition("l'auteur est obligatoire")
        self.cx, self.auteur = cx, auteur.strip()

    # outils internes ----------------------------------------------------------------------------
    def _transaction(self, fonction, *args, **kw):
        self.cx.execute("BEGIN")
        try:
            resultat = fonction(*args, **kw)
            self.cx.execute("COMMIT")
            return resultat
        except BaseException:
            self.cx.execute("ROLLBACK")
            raise

    def _etat(self, o: str) -> dict:
        """Photo compacte de l'objet pour l'historique (sans les relations entrantes)."""
        f = fiche(self.cx, o, limite_relations=None, entrantes=False, avec_encart=False)
        return {"type": f["type"], "noms": f["noms"], "etat_redaction": f["etat_redaction"],
                "supprimee": bool(f["supprime_le"]),
                "champs": f["champs"], "classements": f["classements"], "note": f["note"],
                "relations": {k: [x["id"] for x in g["objets"]] for k, g in f["relations"].items()},
                "citations": [[c["source_id"], c["localisation"]] for c in f["citations"]],
                **({"ligne": {"parente": f["ligne"]["parente_id"], "divergence": f["ligne"]["divergence"]}}
                   if f["ligne"] else {})}

    def _historiser(self, o: str, action: str, avant: dict | None, apres: dict | None) -> None:
        dump = lambda x: None if x is None else json.dumps(x, ensure_ascii=False, sort_keys=True)
        self.cx.execute("INSERT INTO historique (auteur, table_nom, ligne_id, action, avant, apres) "
                        "VALUES (?, 'objet', ?, ?, ?, ?)", (self.auteur, o, action, dump(avant), dump(apres)))
        self.cx.execute(f"UPDATE objet SET modifie_le={MAINTENANT} WHERE id=?", (o,))

    def _rafraichir_recherche(self, o: str) -> None:
        self.cx.execute("DELETE FROM recherche WHERE objet_id=?", (o,))
        self.cx.execute(
            "INSERT INTO recherche (objet_id, noms, note) SELECT ?, "
            "(SELECT group_concat(texte, ' ') FROM nom WHERE objet_id=?), "
            "coalesce((SELECT markdown FROM note WHERE objet_id=?), '')", (o, o, o))

    def _pas_supprime(self, o: str) -> None:
        if self.cx.execute("SELECT supprime_le FROM objet WHERE id=?", (o,)).fetchone()[0]:
            raise ErreurEdition(f"« {nom_principal(self.cx, o)} » est dans la corbeille : la restaurer d'abord")

    def _champ(self, o: str, code: str, creer: bool, exemple: str) -> sqlite3.Row:
        type_id = self.cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0]
        chaine = ascendance(self.cx, type_id)
        marques = ",".join("?" * len(chaine))
        r = self.cx.execute(f"SELECT * FROM champ WHERE type_id IN ({marques}) AND (code = ? COLLATE NOCASE "
                            f"OR libelle = ? COLLATE NOCASE)", (*chaine, code, code)).fetchone()
        if r:
            return r
        if not creer:
            raise ErreurEdition(f"le type « {type_de(self.cx, o)} » n'a pas de champ « {code} » "
                                f"(liste : « champs {type_de(self.cx, o)} » ; pour le créer : --creer-champ)")
        racine = chaine[-1]  # le champ est déclaré sur le type racine : tous les sous-types en héritent
        nature = "nombre" if _nombre(exemple) is not None else "texte"
        cid = f"champ:{racine[5:]}:{code}"
        self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature) VALUES (?,?,?,?,?)",
                        (cid, racine, code, code, nature))
        return self.cx.execute("SELECT * FROM champ WHERE id=?", (cid,)).fetchone()

    def _poser_valeur(self, o: str, code: str, valeur: str, creer: bool) -> None:
        champ = self._champ(o, code, creer, valeur)
        self.cx.execute("DELETE FROM valeur WHERE objet_id=? AND champ_id=? AND debut_giga IS NULL "
                        "AND fin_giga IS NULL AND selon_id IS NULL", (o, champ["id"]))
        if champ["nature"] == "date":  # « 1917-11-07 », ou dans un calendrier : « Julien:1917-10-25 »
            try:
                secondes, precision = calendriers.lire_date(self.cx, valeur)
            except ValueError as e:
                raise ErreurEdition(str(e)) from None
            giga, reste = Instant(secondes).en_paire()
            self.cx.execute("INSERT INTO valeur (objet_id, champ_id, date_giga, date_reste, date_precision) "
                            "VALUES (?,?,?,?,?)", (o, champ["id"], giga, reste, precision))
        else:
            self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte, nombre) VALUES (?,?,?,?)",
                            (o, champ["id"], valeur, _nombre(valeur)))

    def _terme(self, ref: str) -> str:
        if ":" not in ref:
            raise ErreurEdition(f"classement attendu sous la forme axe:terme, reçu « {ref} »")
        axe, libelle = (x.strip() for x in ref.split(":", 1))
        r = self.cx.execute(
            "SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? AND (t.libelle = ? COLLATE NOCASE "
            "OR t.id IN (SELECT terme_id FROM synonyme WHERE texte = ? COLLATE NOCASE))", (axe, libelle, libelle)
        ).fetchone()
        if not r:
            raise ErreurEdition(f"terme inconnu : « {libelle} » dans l'axe « {axe} » (liste : « termes {axe} »)")
        return r[0]

    def _source(self, ref: str) -> tuple[str, str | None]:
        """Une URL (crée au besoin la source « Page web ») ou un objet existant."""
        if re.match(r"https?://", ref):
            sid = "source:" + str(uuid.uuid5(ESPACE, ref))
            if not self.cx.execute("SELECT 1 FROM objet WHERE id=?", (sid,)).fetchone():
                type_page = resoudre_type(self.cx, "Page web")
                self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?,?)", (sid, type_page))
                self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (sid, ref))
                self.cx.execute("INSERT OR IGNORE INTO champ (id, type_id, code, libelle, nature) "
                                "VALUES ('champ:Source:url', 'type:Source', 'url', 'url', 'texte')")
                self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte) VALUES (?, 'champ:Source:url', ?)",
                                (sid, ref))
                self._historiser(sid, "création", None, {"url": ref})
                self._rafraichir_recherche(sid)
            return sid, ref
        return resoudre(self.cx, ref), None

    def _citer(self, cible_table: str, cible_id: str, sources: list[str], extrait: str | None) -> None:
        for ref in sources:
            sid, url = self._source(ref)
            rang = self.cx.execute("SELECT coalesce(max(rang), 0) + 1 FROM citation WHERE cible_table=? "
                                   "AND cible_id=?", (cible_table, cible_id)).fetchone()[0]
            self.cx.execute("INSERT INTO citation (source_id, cible_table, cible_id, localisation, extrait, "
                            "consulte_le, rang) VALUES (?,?,?,?,?, date('now'), ?)",
                            (sid, cible_table, cible_id, url, extrait, rang))

    def _type_relation(self, ref: str, source: str) -> tuple[str, bool]:
        """(identifiant, inversé ?) d'après le code, le libellé ou le libellé inverse."""
        r = self.cx.execute("SELECT id FROM type_relation WHERE code = ? COLLATE NOCASE", (ref,)).fetchone()
        if r:
            return r[0], False
        trouves = [(x[0], False) for x in self.cx.execute(
            "SELECT id FROM type_relation WHERE libelle = ? COLLATE NOCASE", (ref,))]
        trouves += [(x[0], True) for x in self.cx.execute(
            "SELECT id FROM type_relation WHERE libelle_inverse = ? COLLATE NOCASE", (ref,))]
        if len(trouves) > 1:  # départager par l'usage : le type de relation déjà employé par ce type d'objet
            type_id = self.cx.execute("SELECT type_id FROM objet WHERE id=?", (source,)).fetchone()[0]
            col = {False: "source_id", True: "cible_id"}
            usages = [t for t in trouves if self.cx.execute(
                f"SELECT 1 FROM relation r JOIN objet o ON o.id = r.{col[t[1]]} "
                "WHERE r.type_relation_id=? AND o.type_id=? LIMIT 1", (t[0], type_id)).fetchone()]
            if len(usages) == 1:
                return usages[0]
            codes = ", ".join(self.cx.execute("SELECT code FROM type_relation WHERE id=?", (t[0],)).fetchone()[0]
                              for t in trouves)
            raise ErreurEdition(f"« {ref} » est ambigu, préciser le code parmi : {codes}")
        if not trouves:
            raise ErreurEdition(f"type de relation inconnu : « {ref} » (liste : « types-relation --pour <objet> »)")
        return trouves[0]

    # opérations ---------------------------------------------------------------------------------
    def creer(self, type_code: str, nom: str, note: str | None = None, champs: dict[str, str] | None = None,
              classements: list[str] = (), sources: list[str] = (), extrait: str | None = None,
              etat: str = "validée", creer_champ: bool = False) -> str:
        def faire() -> str:
            if not nom.strip():
                raise ErreurEdition("le nom est obligatoire")
            type_id = resoudre_type(self.cx, type_code)
            o = str(uuid.uuid4())
            self.cx.execute("INSERT INTO objet (id, type_id, etat_redaction) VALUES (?,?,?)", (o, type_id, etat))
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, nom.strip()))
            if note:
                self.cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)", (o, note))
            for code, valeur in (champs or {}).items():
                self._poser_valeur(o, code, valeur, creer_champ)
            for ref in classements:
                self.cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, self._terme(ref)))
            self._citer("objet", o, list(sources), extrait)
            self._rafraichir_recherche(o)
            self._historiser(o, "création", None, self._etat(o))
            return o
        return self._transaction(faire)

    def modifier(self, ref: str, nom: str | None = None, alias: list[str] = (), retirer_alias: list[str] = (),
                 note: str | None = None, ajout_note: str | None = None, champs: dict[str, str] | None = None,
                 retirer_champs: list[str] = (), classer: list[str] = (), declasser: list[str] = (),
                 etat: str | None = None, type_code: str | None = None, sources: list[str] = (),
                 extrait: str | None = None, creer_champ: bool = False) -> str:
        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            avant = self._etat(o)
            cx = self.cx
            if nom is not None:
                if not nom.strip():
                    raise ErreurEdition("le nom ne peut pas être vide")
                r = cx.execute("SELECT id FROM nom WHERE objet_id=? AND sorte='principal' ORDER BY id", (o,)).fetchone()
                if r:
                    cx.execute("UPDATE nom SET texte=? WHERE id=?", (nom.strip(), r[0]))
                else:
                    cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, nom.strip()))
            for a in alias:
                cx.execute("INSERT INTO nom (objet_id, texte, sorte) VALUES (?,?, 'alias')", (o, a.strip()))
            for a in retirer_alias:
                if not cx.execute("DELETE FROM nom WHERE objet_id=? AND sorte != 'principal' AND texte=?",
                                  (o, a)).rowcount:
                    raise ErreurEdition(f"pas d'autre nom « {a} » sur cette fiche")
            if note is not None or ajout_note:
                texte = note if note is not None else ""
                if ajout_note:
                    ancien = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (o,)).fetchone()
                    base = texte if note is not None else (ancien[0] if ancien else "")
                    texte = (base.rstrip() + "\n\n" + ajout_note) if base.strip() else ajout_note
                cx.execute("DELETE FROM note WHERE objet_id=?", (o,))
                if texte.strip():
                    cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)", (o, texte))
            if type_code:
                cx.execute("UPDATE objet SET type_id=? WHERE id=?", (resoudre_type(cx, type_code), o))
            for code, valeur in (champs or {}).items():
                self._poser_valeur(o, code, valeur, creer_champ)
            for code in retirer_champs:
                champ = self._champ(o, code, False, "")
                cx.execute("DELETE FROM valeur WHERE objet_id=? AND champ_id=?", (o, champ["id"]))
            for t in classer:
                terme = self._terme(t)
                if not cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id=? AND provenance='manuel'",
                                  (o, terme)).fetchone():
                    cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, terme))
            for t in declasser:
                if not cx.execute("DELETE FROM classement WHERE objet_id=? AND terme_id=?",
                                  (o, self._terme(t))).rowcount:
                    raise ErreurEdition(f"la fiche n'est pas classée « {t} »")
            if etat:
                cx.execute("UPDATE objet SET etat_redaction=? WHERE id=?", (etat, o))
            self._citer("objet", o, list(sources), extrait)
            apres = self._etat(o)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._rafraichir_recherche(o)
            self._historiser(o, "modification", avant, apres)
            return o
        return self._transaction(faire)

    def lier(self, source_ref: str, type_ref: str, cible_ref: str, sources: list[str] = (),
             extrait: str | None = None) -> str:
        def faire() -> str:
            s, c = resoudre(self.cx, source_ref), resoudre(self.cx, cible_ref)
            self._pas_supprime(s)
            self._pas_supprime(c)
            tr, inverse = self._type_relation(type_ref, s)
            if inverse:
                s, c = c, s
            sym = self.cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (tr,)).fetchone()[0]
            if sym:
                s, c = min(s, c), max(s, c)
            if self.cx.execute("SELECT 1 FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                               (tr, s, c)).fetchone():
                raise ErreurEdition("ce lien existe déjà")
            avant = self._etat(s)
            ordre = self.cx.execute("SELECT coalesce(max(ordre), -1) + 1 FROM relation WHERE source_id=? "
                                    "AND type_relation_id=?", (s, tr)).fetchone()[0]
            rid = self.cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id, ordre) "
                                  "VALUES (?,?,?,?)", (tr, s, c, ordre)).lastrowid
            self._citer("relation", str(rid), list(sources), extrait)
            self._historiser(s, "modification", avant, self._etat(s))
            return s
        return self._transaction(faire)

    def delier(self, source_ref: str, type_ref: str, cible_ref: str) -> str:
        def faire() -> str:
            s, c = resoudre(self.cx, source_ref), resoudre(self.cx, cible_ref)
            tr, inverse = self._type_relation(type_ref, s)
            if inverse:
                s, c = c, s
            avant = self._etat(s)
            ids = [r[0] for r in self.cx.execute(
                "SELECT id FROM relation WHERE type_relation_id=? AND ((source_id=? AND cible_id=?) "
                "OR (source_id=? AND cible_id=? AND (SELECT symetrique FROM type_relation WHERE id=?)))",
                (tr, s, c, c, s, tr))]
            if not ids:
                raise ErreurEdition("ce lien n'existe pas")
            for rid in ids:
                self.cx.execute("DELETE FROM citation WHERE cible_table='relation' AND cible_id=?", (str(rid),))
                self.cx.execute("DELETE FROM relation WHERE id=?", (rid,))
            self._historiser(s, "modification", avant, self._etat(s))
            return s
        return self._transaction(faire)

    def supprimer(self, ref: str) -> str:
        """Met la fiche à la corbeille : masquée partout, mais gardée (liens et historique compris)."""
        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            avant = self._etat(o)
            self.cx.execute(f"UPDATE objet SET supprime_le={MAINTENANT} WHERE id=?", (o,))
            self._historiser(o, "suppression", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def restaurer(self, ref: str) -> str:
        """Sort la fiche de la corbeille, avec tous ses liens."""
        def faire() -> str:
            o = resoudre(self.cx, ref)
            if not self.cx.execute("SELECT supprime_le FROM objet WHERE id=?", (o,)).fetchone()[0]:
                raise ErreurEdition(f"« {nom_principal(self.cx, o)} » n'est pas dans la corbeille")
            avant = self._etat(o)
            self.cx.execute("UPDATE objet SET supprime_le=NULL WHERE id=?", (o,))
            self._historiser(o, "restauration", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def declarer_ligne(self, univers: str, parente: str | None, divergence: str | None = None,
                       a_part: bool = False) -> str:
        """Fait d'un univers une ligne temporelle : il part de ``parente`` (un autre univers) à la date
        ``divergence`` (AAAA, AAAA-MM ou AAAA-MM-JJ) et hérite de ce qu'elle contient avant. ``a_part`` : ligne
        sans parente, ni mélangée à l'univers au-dessus ni héritée. Sans parente ni ``a_part`` : l'univers
        redevient un simple univers. Renvoie l'identifiant de la fiche de l'univers."""
        def fiche_univers(libelle: str) -> str:
            r = self.cx.execute("SELECT objet_id FROM terme WHERE id=?", (_terme_univers(self.cx, libelle),)).fetchone()
            if not r or not r[0]:
                raise ErreurEdition(f"l'univers « {libelle} » n'a pas de fiche à laquelle rattacher sa ligne")
            return r[0]

        def faire() -> str:
            o = fiche_univers(univers)
            avant = self._etat(o)
            if not parente:
                if divergence:
                    raise ErreurEdition("une date de divergence demande une ligne parente")
                parente_dautres = self.cx.execute("SELECT 1 FROM ligne_temporelle WHERE parente_id=?", (o,)).fetchone()
                if a_part or parente_dautres:  # ligne racine : d'autres en partent, elle reste une ligne
                    self.cx.execute("INSERT INTO ligne_temporelle (objet_id) VALUES (?) ON CONFLICT (objet_id) DO UPDATE "
                                    "SET parente_id=NULL, divergence_giga=NULL, divergence_reste=NULL, "
                                    "divergence_precision=NULL", (o,))
                else:
                    self.cx.execute("DELETE FROM ligne_temporelle WHERE objet_id=?", (o,))
            elif a_part:
                raise ErreurEdition("une ligne à part n'a pas de ligne parente")
            else:
                p = fiche_univers(parente)
                if p == o:
                    raise ErreurEdition("un univers ne peut pas partir de lui-même")
                ancetre, vus = p, set()  # pas de boucle : la parente ne doit pas descendre de cet univers
                while ancetre and ancetre not in vus:
                    if ancetre == o:
                        raise ErreurEdition(f"« {parente} » part déjà de « {univers} » : ce serait une boucle")
                    vus.add(ancetre)
                    r = self.cx.execute("SELECT parente_id FROM ligne_temporelle WHERE objet_id=?", (ancetre,)).fetchone()
                    ancetre = r[0] if r else None
                if not self.cx.execute("SELECT 1 FROM ligne_temporelle WHERE objet_id=?", (p,)).fetchone():
                    avant_p = self._etat(p)  # la parente devient une ligne (racine) : elle aussi est historisée
                    self.cx.execute("INSERT INTO ligne_temporelle (objet_id) VALUES (?)", (p,))
                    self._historiser(p, "modification", avant_p, self._etat(p))
                giga = reste = precision = None
                if divergence:
                    try:
                        d = analyser_date(divergence)
                    except ValueError as e:
                        raise ErreurEdition(str(e)) from None
                    (giga, reste), precision = d.instant.en_paire(), d.precision.value
                self.cx.execute(
                    "INSERT INTO ligne_temporelle (objet_id, parente_id, divergence_giga, divergence_reste, "
                    "divergence_precision) VALUES (?,?,?,?,?) ON CONFLICT (objet_id) DO UPDATE SET "
                    "parente_id=excluded.parente_id, divergence_giga=excluded.divergence_giga, "
                    "divergence_reste=excluded.divergence_reste, divergence_precision=excluded.divergence_precision",
                    (o, p, giga, reste, precision))
            apres = self._etat(o)
            if apres != avant:
                self._historiser(o, "modification", avant, apres)
            return o
        return self._transaction(faire)


    def calendrier(self, nom: str, definition: dict | None = None, pour: list[str] = (),
                   par_defaut: bool = False) -> str:
        """Crée ou modifie un calendrier (sa définition, voir omnipotent/calendriers.py) et le donne aux univers
        ``pour`` (libellés de l'axe univers) ; ``par_defaut`` : il passe en premier chez eux."""
        import json as json_

        if definition is not None:
            try:
                calendriers.Calendrier.depuis_definition(nom, definition)  # vérifiée avant d'être enregistrée
            except ValueError as e:
                raise ErreurEdition(str(e)) from None
        self.cx.execute("BEGIN")
        try:
            calendriers.assurer_catalogue(self)
            self.cx.execute("COMMIT")
        except BaseException:
            self.cx.execute("ROLLBACK")
            raise
        try:
            o = calendriers.trouver(self.cx, nom)[0]
        except ValueError:
            o = ""
        texte = json_.dumps(definition, ensure_ascii=False) if definition is not None else None
        if not o:
            if definition is None:
                raise ErreurEdition(f"nouveau calendrier « {nom} » : donner sa définition (--definition)")
            o = self.creer("Calendrier", nom, champs={"definition": texte})
        elif texte is not None:
            try:
                self.modifier(o, champs={"definition": texte})
            except ErreurEdition as e:
                if "rien à modifier" not in str(e):
                    raise
        for u in pour:
            def lier_univers(u=u) -> None:
                r = self.cx.execute("SELECT objet_id FROM terme WHERE id=?", (_terme_univers(self.cx, u),)).fetchone()
                if not r or not r[0]:
                    raise ErreurEdition(f"l'univers « {u} » n'a pas de fiche à laquelle rattacher un calendrier")
                source = r[0]
                avant = self._etat(source)
                existe = self.cx.execute("SELECT r.id FROM relation r WHERE r.type_relation_id='tr:calendrier' "
                                         "AND r.source_id=? AND r.cible_id=?", (source, o)).fetchone()
                bornes = self.cx.execute("SELECT min(ordre), max(ordre) FROM relation WHERE type_relation_id="
                                         "'tr:calendrier' AND source_id=?", (source,)).fetchone()
                ordre = ((bornes[0] or 0) - 1) if par_defaut else ((bornes[1] or 0) + 1)
                if existe:
                    if not par_defaut:
                        return
                    self.cx.execute("UPDATE relation SET ordre=? WHERE id=?", (ordre, existe[0]))
                else:
                    self.cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id, ordre) "
                                    "VALUES ('tr:calendrier', ?, ?, ?)", (source, o, ordre))
                apres = self._etat(source)
                if apres != avant:
                    self._historiser(source, "modification", avant, apres)
            self._transaction(lier_univers)
        return o


def lignes_declarees(cx: sqlite3.Connection) -> list[dict]:
    """Les univers déclarés comme lignes : [{univers, parente, divergence}] (parente vide : ligne à part ou racine)."""
    return sorted(({"univers": d["libelle"], "parente": d["parente_libelle"], "divergence": d["divergence_texte"]}
                   for d in lignes_temporelles.lignes(cx).values()), key=lambda x: x["univers"])


def _nombre(texte: str) -> float | None:
    t = texte.strip().replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return float(t) if re.fullmatch(r"-?\d+(\.\d+)?", t) else None
    except ValueError:
        return None
