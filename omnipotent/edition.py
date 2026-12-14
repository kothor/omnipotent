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
import unicodedata
import uuid

from omnipotent import calculs, calendriers, fichiers, formes, modeles, tableaux
from omnipotent.organisation import AXE_UNIVERS, descendants
from omnipotent.temps import Instant, formater_date
from omnipotent.titres_web import nom_illisible, titre_depuis_url

ESPACE = uuid.UUID("6f6d6e69-706f-7465-6e74-2d6e6f74696f")  # le même que l'import (sources par URL)
MAINTENANT = "strftime('%Y-%m-%dT%H:%M:%SZ','now')"



INCHANGE = object()  # ``enregistrer_modele`` : partie à laisser telle quelle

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
NATURES_CHAMP = ("texte", "nombre", "date", "booléen")
# statut canonique d'une fiche : réel (arrivé dans notre monde), canon (inventé, vrai dans son univers),
# hypothèse (canon incertain), prédiction
STATUTS = ("réel", "canon", "hypothèse", "prédiction")
ETATS = ("brouillon", "à relire", "validée")
NATURE_BOOLEEN = "booléen"  # case à cocher : valeur « oui », ou pas de valeur
# rôles temporels d'un type de lien (colonne type_relation.role_temps, voir migrations/0005_role_temps.sql)
ROLES_TEMPS = ("debut", "fin", "lieu", "lieu-debut", "lieu-fin")


def _terme_univers(cx: sqlite3.Connection, univers: str) -> str:
    terme = cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? AND t.libelle = ?",
                       (AXE_UNIVERS, univers)).fetchone()
    if not terme:
        raise ErreurEdition(f"univers inconnu : {univers}")
    return terme[0]


def condition_univers(cx: sqlite3.Connection, univers: str | None, alias: str = "o") -> tuple[str, list]:
    """Condition SQL : l'objet est classé dans cet univers ou un de ses sous-univers.

    ``univers`` : libellé d'un terme de l'axe « univers », ou « (sans univers) ». Vide : pas de filtre.
    """
    if not univers:
        return "1", []
    classe = (f"EXISTS (SELECT 1 FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
              f"WHERE c.objet_id = {alias}.id AND a.code = ?")
    if univers == SANS_UNIVERS:
        return "NOT " + classe + ")", [AXE_UNIVERS]
    terme = cx.execute("SELECT t.id FROM terme t JOIN axe a ON a.id = t.axe_id WHERE a.code = ? AND t.libelle = ?",
                       (AXE_UNIVERS, univers)).fetchone()
    if not terme:
        raise ErreurEdition(f"univers inconnu : {univers}")
    ids = descendants(cx, terme[0])
    sql = (f"EXISTS (SELECT 1 FROM classement c WHERE c.objet_id = {alias}.id AND c.terme_id IN "
           f"({','.join('?' * len(ids))}))")
    from omnipotent.divergence import heritees
    recues = heritees(cx, ids)  # ce qui existait à la divergence d'une ligne de cet univers (Thanarchy)
    if recues:
        return f"({sql} OR {alias}.id IN (SELECT value FROM json_each(?)))", [*ids, json.dumps(recues)]
    return sql, ids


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
    """Les univers en arbre (ordre d'affichage, avec leur profondeur), leur pastille, le nombre de fiches
    classées dans chacun (``fiches``) et avec ses sous-univers (``total``)."""
    from omnipotent.divergence import heritees
    pastilles = pastilles_univers(cx)
    memo: dict = {}
    termes = cx.execute("SELECT t.id, t.libelle, t.parent_id, (SELECT count(*) FROM classement c JOIN objet o "
                        "ON o.id = c.objet_id WHERE c.terme_id = t.id AND o.supprime_le IS NULL) FROM terme t "
                        "JOIN axe a ON a.id = t.axe_id WHERE a.code = ? ORDER BY t.libelle", (AXE_UNIVERS,)).fetchall()
    enfants: dict = {}
    for t in termes:
        enfants.setdefault(t[2], []).append(t)
    res: list[dict] = []

    def parcourir(parent, profondeur):
        for t in enfants.get(parent, []):
            ids = descendants(cx, t[0])
            # fiches de l'univers et de ses sous-univers, chacune une fois, plus celles qu'une de ses lignes
            # temporelles reçoit de sa parente (existantes à la divergence)
            total = cx.execute(
                f"SELECT count(*) FROM (SELECT c.objet_id FROM classement c JOIN objet o ON o.id = c.objet_id "
                f"WHERE o.supprime_le IS NULL AND c.terme_id IN ({','.join('?' * len(ids))}) "
                "UNION SELECT value FROM json_each(?))", [*ids, json.dumps(heritees(cx, ids, memo))]).fetchone()[0]
            res.append({"libelle": t[1], "profondeur": profondeur, "fiches": t[3], "total": total,
                        "pastille": pastilles.get(t[1])})
            parcourir(t[0], profondeur + 1)
    parcourir(None, 0)
    return res


def chercher(cx: sqlite3.Connection, texte: str, type_code: str | None = None, limite: int = 20,
             univers: str | None = None) -> list[dict]:
    """Recherche plein texte (noms d'abord, puis notes), accents et casse ignorés.

    Chaque mot vaut aussi pour les mots qui commencent par lui : « révolution bolch » trouve
    « Révolution bolchevique » pendant qu'on tape, sans attendre le mot entier.
    Ordre : le nom exact ; puis les fiches dont le nom contient tous les mots (d'abord celles qui ont les
    mots entiers, puis celles dont le nom commence par le texte, puis les noms les plus courts) ; puis les
    autres fiches (mots trouvés dans la note) ; les sources (pages web, plus de 20 000, qui noieraient
    sinon les fiches) en dernier.
    """
    mots = [m for m in re.split(r"\s+", texte.strip()) if m]
    if not mots:
        return []
    requete = " ".join('"' + m.replace('"', '""') + '"*' for m in mots)
    sql = ("SELECT r.objet_id, bm25(recherche, 0, 10, 1) AS score FROM recherche r "
           "JOIN objet o ON o.id = r.objet_id WHERE recherche MATCH ? AND o.supprime_le IS NULL")
    params: list = [requete]
    if type_code:  # un type, ou plusieurs séparés par des virgules (« Faction,Lieu »), sous-types compris
        codes = type_code if isinstance(type_code, (list, tuple)) else type_code.split(",")
        types = sorted({t for c in codes if c.strip() for t in _sous_types(cx, resoudre_type(cx, c))})
        sql += f" AND o.type_id IN ({','.join('?' * len(types))})"
        params += types
    cond, p = condition_univers(cx, univers)
    sql += " AND " + cond
    params += p
    sql += " ORDER BY score LIMIT ?"
    params.append(max(limite, CANDIDATS_RECHERCHE))  # assez de candidats pour remonter les bons noms
    ids_sources = set(_sous_types(cx, resoudre_type(cx, "Source"))) if _type_existe(cx, "Source") else set()
    resultats = []
    for o, _ in cx.execute(sql, params).fetchall():
        type_id = cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0]
        resultats.append({"id": o, "type": type_de(cx, o), "nom": nom_principal(cx, o),
                          "_source": type_id in ids_sources})
    exact = _sans_accents(texte.strip())
    voulus = [_sans_accents(m) for m in mots]

    def rang(r: dict) -> tuple:
        nom = _sans_accents(r["nom"])
        mots_du_nom = re.findall(r"[^\W_]+", nom)
        dans_le_nom = all(any(n.startswith(v) for n in mots_du_nom) for v in voulus)
        mots_entiers = all(v in mots_du_nom for v in voulus)
        return (nom != exact, r["_source"], not dans_le_nom, not mots_entiers, not nom.startswith(exact),
                len(nom) if dans_le_nom else 0)

    resultats.sort(key=rang)  # tri stable : à rang égal, l'ordre de pertinence de la recherche
    resultats = resultats[:limite]
    racines: dict[str, str] = {}  # « racine » : type racine (Événement pour un Événement ponctuel)
    for r in resultats:
        del r["_source"]
        if r["type"] not in racines:
            racines[r["type"]] = _code_racine(cx, r["type"])
        r["racine"] = racines[r["type"]]
    # une fiche qui est la page d'un terme de classement (le concept « Altération » du champ « Altération ») :
    # la choisir en mode Modifier classe la fiche au lieu de la lier
    if resultats:
        ids = [r["id"] for r in resultats]
        pages = {o: (f"{code}:{terme}", axe) for o, code, terme, axe in cx.execute(
            "SELECT t.objet_id, a.code, t.libelle, a.libelle FROM terme t JOIN axe a ON a.id = t.axe_id "
            f"WHERE t.objet_id IN ({','.join('?' * len(ids))})", ids)}
        for r in resultats:
            if r["id"] in pages:
                r["classement"], r["axe"] = pages[r["id"]]
    return resultats


def chercher_termes(cx: sqlite3.Connection, texte: str, axe: str | None = None, limite: int = 20) -> list[dict]:
    """Termes de classement (tous les axes, ou celui-ci) dont le nom contient le texte, accents et casse ignorés :
    le nom exact d'abord, puis ceux qui commencent par le texte, puis les autres. Sert à la zone unique « Liens
    et classements » du mode Modifier, qui propose termes et fiches dans la même recherche."""
    voulu = _sans_accents(texte.strip())
    if not voulu:
        return []
    sql = ("SELECT a.code, a.libelle, t.libelle, t.objet_id FROM terme t JOIN axe a ON a.id = t.axe_id"
           + (" WHERE a.code = ?" if axe else ""))
    trouves = []
    for code, axe_libelle, terme, objet_id in cx.execute(sql, (axe,) if axe else ()):
        nom = _sans_accents(terme)
        if voulu in nom:
            trouves.append(((nom != voulu, not nom.startswith(voulu), len(nom), nom, code),
                            {"ref": f"{code}:{terme}", "axe_code": code, "axe": axe_libelle, "terme": terme,
                             "page": objet_id}))
    return [t for _, t in sorted(trouves, key=lambda x: x[0])[:limite]]


def _code_racine(cx: sqlite3.Connection, code: str) -> str:
    r = cx.execute("SELECT objet_id FROM type WHERE code=?", (code,)).fetchone()
    if not r:
        return code
    return cx.execute("SELECT code FROM type WHERE objet_id=?", (ascendance(cx, r[0])[-1],)).fetchone()[0]


CANDIDATS_RECHERCHE = 300


def _sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte.casefold())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _type_existe(cx: sqlite3.Connection, code: str) -> bool:
    return cx.execute("SELECT 1 FROM type WHERE code = ? COLLATE NOCASE", (code,)).fetchone() is not None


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
        # événement prolongé : ses dates sont celles de ses événements de début et de fin (pas pour une
        # faction, un personnage… : seulement les modèles qui ont un champ « début »)
        avec_dates = {t for t in types if formes.a_le_champ(cx, t, formes.DEBUT)}
        type_id = dict(cx.execute(f"SELECT id, type_id FROM objet WHERE id IN ({','.join('?' * len(objets))})",
                                  list(par_id)).fetchall())
        for code, role in formes.ROLES.items():
            for o in par_id:
                if code in par_id[o]["dates"] or type_id.get(o) not in avec_dates:
                    continue
                v = cx.execute(f"SELECT * FROM valeur WHERE id = {formes.sql_valeur_liee('?', '?')}",
                               (o, role)).fetchone()
                if v:
                    par_id[o]["dates"][code] = _valeur_affichee(v)
                    if code not in colonnes:
                        colonnes.append(code)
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
    ``compte`` : leur nombre seulement), ``axe`` (classements sur cet axe), ``champ``, ``periode``
    (dates de la fiche), ``duree`` (années entre début et fin), ``univers``, ``modele`` (le modèle de
    la fiche). Elle se règle dans l'écran des modèles (colonne « Dans l'encart »). ``max`` : nombre de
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
                    if e.get("details") is not None:  # réglé dans l'écran des modèles
                        valeurs.append(_parties(cx, autre_id, e["details"]))
                    elif sortant and role in ("debut", "fin"):
                        date = _date_effective(cx, autre_id, "début")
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
                fin_date = not f["periode"].get("en_cours")  # « en cours » n'est pas une date
                valeurs = [[{"texte": d or "?", "date": bool(d)}]
                           + ([{"texte": fin, "date": fin_date}] if fin else [])]
            total = len(valeurs)
        elif e.get("sorte") == "duree":
            bornes = duree_en_annees(f["periode"].get("debut"), f["periode"].get("fin"))
            if bornes:
                valeurs = [[{"texte": texte_duree(bornes)}]]
            total = len(valeurs)
        elif e.get("sorte") == "modele":  # le modèle de la fiche (« Guerre », « Parti politique »…)
            valeurs = [[{"texte": libelles_types(cx).get(f["type"], f["type"])}]]
            total = 1
        elif e.get("sorte") == "univers":
            valeurs = [[{"texte": u, "pastille": f.get("pastilles", {}).get(u)}] for u in f["univers"]]
            total = len(valeurs)
        if valeurs:
            reste = max(0, total - len(valeurs))
            # ce que l'encart montre en entier (même en défilant) n'est plus répété dans la page
            cache = {k: e[k] for k in ("lien", "inverse", "axe", "champ", "sorte") if k in e} if not reste else {}
            lignes.append({"libelle": e.get("libelle", ""), "valeurs": valeurs, "max": maxi,
                           "reste": reste, "cache": cache})
    return lignes


def _parties(cx: sqlite3.Connection, x: str, details: list[str]) -> list[dict]:
    """Ce qu'une ligne de l'encart montre d'une fiche liée ``x`` : son nom, ses champs (une date reste une
    date), les fiches qu'elle lie, ses classements, dans l'ordre choisi. Le premier morceau mène à la fiche ;
    sans rien à montrer, son nom."""
    parties: list[dict] = []
    for d in details:
        if d == modeles.NOM:
            parties.append({"texte": nom_principal(cx, x), "id": x})
        elif d.startswith(modeles.CHAMP):
            for v in cx.execute("SELECT v.* FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = ? "
                                "AND c.code = ? ORDER BY v.id", (x, d[len(modeles.CHAMP):])):
                parties.append({"texte": _valeur_affichee(v), "date": v["date_giga"] is not None})
        elif d.startswith(modeles.AXE):
            parties += [{"texte": r[0]} for r in cx.execute(
                "SELECT t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id JOIN axe a ON a.id = t.axe_id "
                "WHERE c.objet_id = ? AND a.code = ? ORDER BY t.libelle", (x, d[len(modeles.AXE):]))]
        else:
            sortant = not d.startswith(modeles.INVERSE)
            ici, autre = ("source_id", "cible_id") if sortant else ("cible_id", "source_id")
            parties += [{"texte": nom_principal(cx, r[0]), "id": r[0]} for r in cx.execute(
                f"SELECT r.{autre} FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                f"JOIN objet y ON y.id = r.{autre} WHERE r.{ici} = ? AND t.code = ? AND y.supprime_le IS NULL "
                "ORDER BY r.ordre, r.id LIMIT 3", (x, d.removeprefix(modeles.INVERSE)))]
    if not parties:
        return [{"texte": nom_principal(cx, x), "id": x}]
    if "id" not in parties[0]:
        parties[0]["id"] = x
    return parties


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
    periode = {"debut": _date_champ(cx, o, "début"), "fin": _date_champ(cx, o, "fin")}
    periode["propre"] = bool(periode["debut"] or periode["fin"])  # dates de l'événement lui-même
    # sinon celles de ses événements de début et de fin ; jamais en plus de ses propres dates : un événement
    # daté qui clôt une période (« Fin de période : … (1867–1917) ») ne prend pas la date de cette période
    for role in ("debut", "fin"):
        if not periode["propre"] and not periode[role]:
            evenement = next((g for g in sortantes.values() if g.get("role") == role), None)
            periode[role] = next((x["date"] for x in evenement["objets"] if x.get("date")), None) if evenement else None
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
        "periode": periode,
        "cite_par": cite_par, "cite_par_total": cite_total,
        "relations": sortantes, "relations_entrantes": entrantes,
        "note": note[0] if note else "", "note_affichee": note_affichee(cx, note[0] if note else ""),
        "citations": citations,
        "historique": historique, "modifie_le": obj["modifie_le"], "supprime_le": obj["supprime_le"],
    }
    resultat["fichiers"] = fichiers_joints(cx, o, resultat["note"])
    resultat["dates_calendriers"] = calendriers.dates_de_la_fiche(cx, o)
    resultat["encart"] = encart(cx, o, resultat) if avec_encart else []
    resultat["defauts"] = modeles.defauts_fiche(cx, o)
    resultat["obligatoires"] = modeles.obligatoires_fiche(cx, o)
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
    from omnipotent.notion.importer import CONFIG
    speciaux = {code: i for i, code in enumerate(CONFIG.get("types_speciaux", []))}
    caches = set(CONFIG.get("types_caches", []))
    # « special » : rang de l'élément spécial (modèle racine seulement ; ses sous-modèles le suivent), sinon None ;
    # « cache » : modèle qu'aucun écran ne montre
    types = [{"code": r[0], "libelle": libelles.get(r[0], r[0]), "parent": r[1], "objets": comptes.get(r[2], 0),
              "special": speciaux.get(r[0]) if r[1] is None else None, "cache": r[0] in caches}
             for r in cx.execute("SELECT t.code, p.code, t.objet_id FROM type t LEFT JOIN type p "
                                 "ON p.objet_id = t.parent_id")]
    return sorted(types, key=lambda t: t["libelle"].casefold())  # dans l'ordre des noms affichés


def lister_champs(cx: sqlite3.Connection, type_code: str) -> list[dict]:
    chaine = ascendance(cx, resoudre_type(cx, type_code))
    return [{"code": r[0], "nature": r[1], "type": r[2]} for r in cx.execute(
        f"SELECT c.code, c.nature, t.code FROM champ c JOIN type t ON t.objet_id = c.type_id "
        f"WHERE c.type_id IN ({','.join('?' * len(chaine))}) ORDER BY c.code", chaine)]


INVERSE = "~"  # devant un code de type de relation : le lien est pris dans l'autre sens (la fiche est la cible)


def lister_types_relation(cx: sqlite3.Connection, pour: str | None = None, entrants: bool = False) -> list[dict]:
    """Types de relation, avec le nombre d'usages ; ``pour`` = un objet : ceux que son type utilise déjà.

    Avec ``pour``, chaque type de relation dit aussi vers quels types de fiches il mène déjà (« cibles » :
    types racines, du plus fréquent au moins fréquent, avec leur nombre). L'interface s'en sert pour
    restreindre les fiches proposées quand on choisit un type de lien, et pour deviner le type de lien
    quand on choisit d'abord la fiche.

    ``entrants`` (avec ``pour``) : ajoute les liens que les autres fiches font d'habitude vers ce type de fiche,
    pris dans l'autre sens (code précédé de « ~ », libellé = libellé inverse ; ex. sur une faction,
    « Événements » = ~Histoire:Factions (événements)). Les ajouter depuis cette fiche crée le lien de l'autre
    fiche vers elle.
    """
    if pour:  # compter d'abord les liens des objets de ce type (index), puis nommer les types de relation
        type_id = cx.execute("SELECT type_id FROM objet WHERE id=?", (resoudre(cx, pour),)).fetchone()[0]
        types = _sous_types(cx, ascendance(cx, type_id)[-1])  # toute la famille du type (racine comprise)
        sql = ("SELECT t.code, t.libelle, t.libelle_inverse, t.symetrique, u.n, t.calcul FROM "
               "(SELECT r.type_relation_id, count(*) AS n FROM objet s JOIN relation r ON r.source_id = s.id "
               f" WHERE s.type_id IN ({','.join('?' * len(types))}) GROUP BY r.type_relation_id) u "
               "JOIN type_relation t ON t.id = u.type_relation_id ORDER BY t.code")
        params: list = types
    else:
        sql = ("SELECT t.code, t.libelle, t.libelle_inverse, t.symetrique, count(r.id), t.calcul FROM type_relation t "
               "LEFT JOIN relation r ON r.type_relation_id = t.id GROUP BY t.id ORDER BY t.code")
        params = []
    # « calcule » : lien calculé (voir omnipotent/calculs.py), qui ne se saisit pas à la main
    liste = [{"code": r[0], "libelle": r[1], "libelle_inverse": r[2], "symetrique": bool(r[3]), "usages": r[4],
              "calcule": bool(r[5])} for r in cx.execute(sql, params)]
    if pour:
        cibles = _cibles_par_type_relation(cx, types)
        for t in liste:
            t["cibles"] = cibles.get(t["code"], [])
    if pour and entrants:
        sources = _cibles_par_type_relation(cx, types, entrants=True)
        for code, libelle, libelle_inverse, symetrique, calcul in cx.execute(
                "SELECT code, libelle, libelle_inverse, symetrique, calcul FROM type_relation ORDER BY code"):
            if code not in sources or symetrique:  # un lien symétrique se saisit déjà dans le sens normal
                continue
            liste.append({"code": INVERSE + code, "libelle": libelle_inverse or f"{libelle} (inverse)",
                          "libelle_inverse": libelle, "symetrique": False,
                          "usages": sum(c["n"] for c in sources[code]), "calcule": bool(calcul),
                          "inverse": True, "cibles": sources[code]})
    return liste


def reciproques(cx: sqlite3.Connection) -> list[dict]:
    """Paires de fiches liées dans les deux sens par un lien à sens unique strict (``sans_reciproque``) :
    à corriger, la saisie refusant désormais d'en créer (voir ``Edition.lier``)."""
    return [{"lien": r[0], "libelle": r[1], "a": {"id": r[2], "nom": nom_principal(cx, r[2])},
             "b": {"id": r[3], "nom": nom_principal(cx, r[3])}} for r in cx.execute(
        "SELECT t.code, t.libelle, r.source_id, r.cible_id FROM relation r "
        "JOIN type_relation t ON t.id = r.type_relation_id AND t.sans_reciproque "
        "JOIN relation q ON q.type_relation_id = r.type_relation_id AND q.source_id = r.cible_id "
        "AND q.cible_id = r.source_id WHERE r.source_id < r.cible_id ORDER BY t.code, r.source_id, r.cible_id")]


def types_relation_proposes(cx: sqlite3.Connection, ref: str) -> list[dict]:
    """Types de lien proposés en mode Modifier pour cette fiche : ceux que son type utilise déjà (dans les deux
    sens) et ceux que son modèle autorise expressément, sauf ceux que le modèle interdit (voir
    omnipotent/modeles.py). Un type sans aucun modèle garde l'ancien comportement : liens déjà utilisés, ou tous
    s'il n'y en a aucun."""
    o = resoudre(cx, ref)
    type_id = cx.execute("SELECT type_id FROM objet WHERE id=?", (o,)).fetchone()[0]
    liste = [t for t in lister_types_relation(cx, o, entrants=True) if t["usages"]]
    if not modeles.a_des_regles(cx, type_id):
        return liste or lister_types_relation(cx)
    interdits, permis = modeles.liens_interdits(cx, type_id), modeles.liens_permis(cx, type_id)
    liste = [t for t in liste if t["code"] not in interdits]
    deja = {t["code"] for t in liste}
    for code in sorted(set(permis) - deja):  # permis par le modèle, mais encore jamais utilisé
        nu = code.removeprefix(INVERSE)
        r = cx.execute("SELECT libelle, libelle_inverse, symetrique, calcul FROM type_relation WHERE code=?",
                       (nu,)).fetchone()
        if not r:
            continue
        entrant = code.startswith(INVERSE)
        t = {"code": code, "libelle": (r[1] or f"{r[0]} (inverse)") if entrant else r[0],
             "libelle_inverse": r[0] if entrant else r[1], "symetrique": bool(r[2]), "usages": 0,
             "calcule": bool(r[3]), "cibles": []}
        if entrant:
            t["inverse"] = True
        liste.append(t)
    for t in liste:
        if permis.get(t["code"]) == "obligatoire":
            t["obligatoire"] = True
    return liste


def _cibles_par_type_relation(cx: sqlite3.Connection, types_ici: list[str],
                              entrants: bool = False) -> dict[str, list[dict]]:
    """Pour les fiches de ces types : vers quels types (racines) mène chaque type de relation, et combien.
    ``entrants`` : dans l'autre sens, de quels types viennent les liens qui arrivent sur ces fiches."""
    ici, autre = ("cible_id", "source_id") if entrants else ("source_id", "cible_id")
    lignes = cx.execute(
        f"SELECT t.code, c.type_id, count(*) FROM objet s JOIN relation r ON r.{ici} = s.id "
        f"JOIN objet c ON c.id = r.{autre} JOIN type_relation t ON t.id = r.type_relation_id "
        f"WHERE s.type_id IN ({','.join('?' * len(types_ici))}) GROUP BY t.code, c.type_id", types_ici)
    racines: dict[str, str] = {}
    comptes: dict[str, dict[str, int]] = {}
    for code, type_id, n in lignes:
        if type_id not in racines:
            racine = ascendance(cx, type_id)[-1]
            racines[type_id] = cx.execute("SELECT code FROM type WHERE objet_id=?", (racine,)).fetchone()[0]
        par_type = comptes.setdefault(code, {})
        par_type[racines[type_id]] = par_type.get(racines[type_id], 0) + n
    return {code: [{"type": t, "n": n} for t, n in sorted(v.items(), key=lambda x: (-x[1], x[0]))]
            for code, v in comptes.items()}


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


AUTEURS_MACHINE = ("import",)  # auteurs qui ne sont ni Kothor ni un fil : l'import Notion (des dizaines de milliers)


def derniers_changements(cx: sqlite3.Connection, limite: int = 30, auteur: str | None = None) -> dict:
    """Page d'accueil : les dernières fiches changées, une ligne par fiche (son dernier changement), les plus
    récentes d'abord, avec qui l'a changée (Kothor sur le PC, Claude depuis le cloud…) et ce qui a changé.

    ``auteur`` : seulement ses changements. L'import Notion n'est pas montré (il noierait tout). Renvoie aussi
    les auteurs présents dans l'historique (pour choisir) et, pour chaque fiche, combien de ses changements
    récents (parmi ceux parcourus) ont été regroupés sur sa ligne.
    """
    exclus = ",".join("?" * len(AUTEURS_MACHINE))
    sql = f"SELECT id, ligne_id FROM historique WHERE table_nom='objet' AND auteur NOT IN ({exclus})"
    params: list = list(AUTEURS_MACHINE)
    if auteur:
        sql += " AND auteur = ?"
        params.append(auteur)
    sql += " ORDER BY id DESC"
    retenus: dict[str, list[int]] = {}  # fiche -> ses lignes d'historique (la plus récente d'abord)
    for hid, o in cx.execute(sql, params):
        if o not in retenus:
            if len(retenus) == limite:
                break
            retenus[o] = []
        retenus[o].append(hid)
    changements = []
    for o, hids in retenus.items():
        r = cx.execute("SELECT le, auteur, action, avant, apres FROM historique WHERE id=?", (hids[0],)).fetchone()
        obj = cx.execute("SELECT type_id, supprime_le FROM objet WHERE id=?", (o,)).fetchone()
        changements.append({
            "id": o, "nom": _nom_ou_id(cx, o), "type": libelle_famille(cx, obj[0]) if obj else "",
            "existe": obj is not None, "supprimee": bool(obj and obj[1]),
            "le": r["le"], "auteur": r["auteur"], "action": r["action"], "nombre": len(hids),
            "resume": resumer_changement(cx, r["action"], r["avant"], r["apres"], r["auteur"], maximum=3)})
    changements.sort(key=lambda c: c["le"], reverse=True)  # arrivés du cloud plus tard mais faits avant : à leur date
    auteurs = [a for (a,) in cx.execute(
        f"SELECT DISTINCT auteur FROM historique WHERE table_nom='objet' AND auteur NOT IN ({exclus}) ORDER BY auteur",
        list(AUTEURS_MACHINE))]
    return {"changements": changements, "auteurs": auteurs, "suite": len(retenus) == limite}


def apercus(cx: sqlite3.Connection, ids: list[str]) -> list[dict]:
    """Nom et modèle de fiches, dans l'ordre donné (« Fiches ouvertes récemment » de la page d'accueil) : une fiche
    qui n'existe plus est omise, une fiche à la corbeille est marquée."""
    res = []
    for o in ids:
        r = cx.execute("SELECT type_id, supprime_le FROM objet WHERE id=?", (o,)).fetchone()
        if r:
            res.append({"id": o, "nom": nom_principal(cx, o), "type": libelle_famille(cx, r[0]),
                        "supprimee": bool(r[1])})
    return res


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
    fic_a = {c[0]: c[1] for c in a.get("fichiers", [])}
    fic_b = {c[0]: c[1] for c in b.get("fichiers", [])}
    res += [f"fichier joint : {fic_b[c] or c}" for c in fic_b if c not in fic_a]
    res += [f"fichier retiré : {fic_a[c] or c}" for c in fic_a if c not in fic_b]
    res += [f"légende : {fic_b[c] or '(aucune)'}" for c in fic_b if c in fic_a and fic_a[c] != fic_b[c]]
    reg_a, reg_b = a.get("regles_liens", {}), b.get("regles_liens", {})
    for lien in sorted(set(reg_a) | set(reg_b)):
        if reg_a.get(lien) != reg_b.get(lien):
            res.append(f"règle « {modeles.libelle_lien(cx, lien)} » : "
                       f"{reg_b.get(lien) or 'héritée'}" + (f" (avant : {reg_a[lien]})" if lien in reg_a else ""))
    lim_a, lim_b = a.get("limites", {}), b.get("limites", {})
    for cle in sorted(set(lim_a) | set(lim_b)):
        if lim_a.get(cle) != lim_b.get(cle):
            res.append(f"« {modeles.libelle_lien(cx, cle)} » : "
                       + (f"au plus {lim_b[cle]}" if cle in lim_b else "plus de limite propre")
                       + (f" (avant : au plus {lim_a[cle]})" if cle in lim_a else ""))
    min_a, min_b = a.get("minimums", {}), b.get("minimums", {})
    for cle in sorted(set(min_a) | set(min_b)):
        if min_a.get(cle) != min_b.get(cle):
            res.append(f"« {modeles.libelle_lien(cx, cle)} » : "
                       + (f"au moins {min_b[cle]}" if cle in min_b else "plus de minimum propre")
                       + (f" (avant : au moins {min_a[cle]})" if cle in min_a else ""))
    if a.get("encart") != b.get("encart"):
        res.append("encart : " + (", ".join(lib or cle for cle, lib in b["encart"]) or "vide")
                   if "encart" in b else "encart : celui du modèle parent")
    if a.get("modele_parent") != b.get("modele_parent"):
        res.append(f"sous-modèle de : {b.get('modele_parent') or '(aucun : modèle racine)'}")
    if a.get("provenance") != b.get("provenance") and b.get("provenance"):
        res.append(f"provenance : {b['provenance']}")
    if a.get("citation") != b.get("citation") and b.get("citation"):
        res.append(f"citation n° {b['citation'].get('rang')} modifiée")
    src_a = {tuple(c) for c in a.get("citations", [])}
    src_b = {tuple(c) for c in b.get("citations", [])}
    res += [f"source ajoutée : {c[1] or _nom_ou_id(cx, c[0])}" for c in sorted(src_b - src_a, key=str)]
    res += [f"source retirée : {c[1] or _nom_ou_id(cx, c[0])}" for c in sorted(src_a - src_b, key=str)]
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
        self._regroupees: dict[str, int] | None = None  # pendant ``enregistrer`` : {fiche: ligne d'historique}

    # outils internes ----------------------------------------------------------------------------
    def _transaction(self, fonction, *args, **kw):
        if self.cx.in_transaction:  # opération faite dans ``enregistrer`` : sa transaction englobe tout
            return fonction(*args, **kw)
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
        etat = {"type": f["type"], "noms": f["noms"], "etat_redaction": f["etat_redaction"],
                "supprimee": bool(f["supprime_le"]),
                "champs": f["champs"], "classements": f["classements"], "note": f["note"],
                "relations": self._liens_sortants(o),
                "citations": [[c["source_id"], c["localisation"]] for c in f["citations"]]}
        if f["statut_canonique"] != "réel":  # seulement s'il change : les photos des fiches réelles restent
            etat["statut"] = f["statut_canonique"]
        if f["fichiers"]:  # seulement s'il y en a : les photos des autres fiches ne changent pas
            etat["fichiers"] = [[x["chemin"], x["legende"]] for x in f["fichiers"]]
        encart_ = modeles.encart_propre(self.cx, o)  # fiche d'un type : l'encart de son modèle, s'il en a un
        if encart_ is not None:
            etat["encart"] = [[modeles.cle_entree(e), e.get("libelle", "")] for e in encart_]
        regles = modeles.regles_propres(self.cx, o)  # fiche d'un type : les règles de son modèle
        if regles:
            etat["regles_liens"] = regles
        limites = modeles.limites_propres(self.cx, o)  # fiche d'un type : les limites « au plus N » de son modèle
        if limites:
            etat["limites"] = limites
        minimums = modeles.limites_propres(self.cx, o, "minimum")  # et ses « au moins N » (2 ou plus)
        if minimums:
            etat["minimums"] = minimums
        parent = self.cx.execute("SELECT p.code FROM type t JOIN type p ON p.objet_id = t.parent_id "
                                 "WHERE t.objet_id = ?", (o,)).fetchone()
        if parent:  # fiche d'un sous-modèle : le modèle dont il hérite
            etat["modele_parent"] = parent[0]
        ligne = self.cx.execute("SELECT parente_id, divergence_giga, divergence_reste, divergence_precision "
                                "FROM ligne_temporelle WHERE objet_id = ?", (o,)).fetchone()
        if ligne and ligne[0]:  # fiche d'une ligne temporelle qui part d'une autre (Thanarchy)
            etat["ligne"] = {"parente": ligne[0], "divergence": formater_date(*ligne[1:]) if ligne[1] is not None
                             else None}
        return etat

    def _liens_sortants(self, o: str) -> dict[str, list[str]]:
        """Tous les liens sortants par libellé, même ceux que la fiche range ailleurs (le lieu de mort est
        affiché avec la mort) : un changement de lieu calculé se voit ainsi dans l'historique."""
        res: dict[str, list[str]] = {}
        for libelle, cible in self.cx.execute(
                "SELECT t.libelle, r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                "JOIN objet x ON x.id = r.cible_id WHERE r.source_id=? AND x.supprime_le IS NULL "
                "ORDER BY t.libelle, r.ordre, r.id", (o,)):
            res.setdefault(libelle, []).append(cible)
        return res

    def _historiser(self, o: str, action: str, avant: dict | None, apres: dict | None) -> None:
        dump = lambda x: None if x is None else json.dumps(x, ensure_ascii=False, sort_keys=True)
        groupe = self._regroupees
        if groupe is not None and o in groupe and action == "modification":
            # même « Enregistrer » : une seule ligne d'historique par fiche (avant de tout, après tout)
            self.cx.execute("UPDATE historique SET apres=? WHERE id=?", (dump(apres), groupe[o]))
        else:
            rid = self.cx.execute("INSERT INTO historique (auteur, table_nom, ligne_id, action, avant, apres) "
                                  "VALUES (?, 'objet', ?, ?, ?, ?)",
                                  (self.auteur, o, action, dump(avant), dump(apres))).lastrowid
            if groupe is not None and action == "modification":
                groupe[o] = rid
        self.cx.execute(f"UPDATE objet SET modifie_le={MAINTENANT} WHERE id=?", (o,))

    def _rafraichir_recherche(self, o: str) -> None:
        self.cx.execute("DELETE FROM recherche WHERE objet_id=?", (o,))
        self.cx.execute(
            "INSERT INTO recherche (objet_id, noms, note) SELECT ?, "
            "(SELECT group_concat(texte, ' ') FROM nom WHERE objet_id=?), "
            "coalesce((SELECT markdown FROM note WHERE objet_id=?), '')", (o, o, o))

    def _pas_reciproque(self, tr: str, s: str, c: str) -> None:
        """Lien à sens unique strict (``type_relation.sans_reciproque``) : refuse B → A quand A → B existe."""
        libelle, inverse, strict = self.cx.execute(
            "SELECT libelle, libelle_inverse, sans_reciproque FROM type_relation WHERE id=?", (tr,)).fetchone()
        if not strict:
            return
        if s == c:
            raise ErreurEdition(f"une fiche ne peut pas se lier à elle-même par « {libelle} »")
        if self.cx.execute("SELECT 1 FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                           (tr, c, s)).fetchone():
            ns, nc = nom_principal(self.cx, s), nom_principal(self.cx, c)
            raise ErreurEdition(
                f"lien dans l'autre sens déjà présent : « {nc} » a « {ns} » dans « {libelle} »"
                + (f" (« {ns} » : {inverse} « {nc} »)" if inverse else "")
                + f". « {libelle} » ne va que dans un sens : retirer d'abord l'autre lien.")

    def _pas_calcule(self, tr: str) -> None:
        r = self.cx.execute("SELECT libelle, calcul FROM type_relation WHERE id=?", (tr,)).fetchone()
        if r and r[1]:
            chemin = " puis ".join(f"« {x} »" for x in json.loads(r[1]))
            raise ErreurEdition(f"« {r[0]} » se calcule tout seul (en suivant {chemin}) : "
                                "modifier plutôt ces liens-là")

    def _recalculer(self, a_refaire: dict[str, set[str]], deja_historisee: str | None = None) -> int:
        """Remet d'accord les liens calculés des fiches ``a_refaire`` ({lien calculé: fiches}).

        Chaque fiche changée reçoit une entrée d'historique (sauf ``deja_historisee``, dont l'opération en
        cours écrit l'historique). Renvoie le nombre de fiches changées."""
        chemins = calculs.chemins(self.cx)
        par_fiche: dict[str, list[str]] = {}
        for calcule, fiches in a_refaire.items():
            for o in fiches:
                par_fiche.setdefault(o, []).append(calcule)
        changees = 0
        for o in sorted(par_fiche):
            ecarts = [(c, *calculs.ecart(self.cx, o, c, chemins[c])) for c in par_fiche[o]]
            ecarts = [e for e in ecarts if e[1] or e[2]]
            if not ecarts:
                continue
            avant = self._etat(o) if o != deja_historisee else None
            for calcule, ajouts, retraits in ecarts:
                calculs.appliquer(self.cx, o, calcule, ajouts, retraits)
            if avant is not None:
                self._historiser(o, "modification", avant, self._etat(o))
            changees += 1
        return changees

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

    def _verifier_classement(self, o: str, terme: str) -> None:
        """Refuse un classement dans un axe que le modèle du type de la fiche interdit, ou qui dépasserait sa
        limite « au plus N » (nombre de termes de l'axe)."""
        axe = self.cx.execute("SELECT a.code FROM terme t JOIN axe a ON a.id = t.axe_id WHERE t.id=?",
                              (terme,)).fetchone()[0]
        modeles.verifier_propriete(self.cx, o, modeles.AXE + axe)
        deja = self.cx.execute("SELECT 1 FROM classement WHERE objet_id=? AND terme_id=?", (o, terme)).fetchone()
        modeles.verifier_nombre(self.cx, o, ("#axe", axe), 0 if deja else 1)

    def _poser_valeur(self, o: str, code: str, valeur: str, creer: bool) -> None:
        champ = self._champ(o, code, creer, valeur)
        modeles.verifier_propriete(self.cx, o, modeles.CHAMP + champ["code"])
        self.cx.execute("DELETE FROM valeur WHERE objet_id=? AND champ_id=? AND debut_giga IS NULL "
                        "AND fin_giga IS NULL AND selon_id IS NULL", (o, champ["id"]))
        modeles.verifier_nombre(self.cx, o, ("#champ", champ["code"]))  # limite « au plus N » (valeurs datées…)
        if champ["nature"] == NATURE_BOOLEEN:  # case à cocher : « oui » ou rien
            try:
                coche = formes.lire_booleen(valeur)
            except ValueError as e:
                raise ErreurEdition(f"champ « {champ['code']} » : {e}") from None
            if coche:
                self.cx.execute("INSERT INTO valeur (objet_id, champ_id, texte) VALUES (?,?,?)",
                                (o, champ["id"], formes.OUI))
        elif champ["nature"] == "date":  # « 1917-11-07 », ou dans un calendrier : « Julien:1917-10-25 »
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
                self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (sid, titre_depuis_url(ref)))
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
        """(identifiant, inversé ?) d'après le code, le libellé ou le libellé inverse ; « ~code » = ce type pris
        dans l'autre sens (voir ``lister_types_relation(entrants=True)``)."""
        if ref.startswith(INVERSE):
            r = self.cx.execute("SELECT id FROM type_relation WHERE code = ? COLLATE NOCASE",
                                (ref[len(INVERSE):],)).fetchone()
            if r:
                return r[0], True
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
                terme = self._terme(ref)
                self._verifier_classement(o, terme)
                self.cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, terme))
            self._citer("objet", o, list(sources), extrait)
            self._rafraichir_recherche(o)
            self._historiser(o, "création", None, self._etat(o))
            return o
        return self._transaction(faire)

    def modifier(self, ref: str, nom: str | None = None, alias: list[str] = (), retirer_alias: list[str] = (),
                 note: str | None = None, ajout_note: str | None = None, champs: dict[str, str] | None = None,
                 retirer_champs: list[str] = (), classer: list[str] = (), declasser: list[str] = (),
                 etat: str | None = None, type_code: str | None = None, sources: list[str] = (),
                 extrait: str | None = None, creer_champ: bool = False, statut: str | None = None) -> str:
        if statut is not None and statut not in STATUTS:
            raise ErreurEdition(f"statut inconnu : « {statut} » (au choix : {', '.join(STATUTS)})")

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
                    self._verifier_classement(o, terme)
                    cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?,?)", (o, terme))
            for t in declasser:
                if not cx.execute("DELETE FROM classement WHERE objet_id=? AND terme_id=?",
                                  (o, self._terme(t))).rowcount:
                    raise ErreurEdition(f"la fiche n'est pas classée « {t} »")
            if etat:
                cx.execute("UPDATE objet SET etat_redaction=? WHERE id=?", (etat, o))
            if statut:
                cx.execute("UPDATE objet SET statut_canonique=? WHERE id=?", (statut, o))
            self._citer("objet", o, list(sources), extrait)
            apres = self._etat(o)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._rafraichir_recherche(o)
            self._historiser(o, "modification", avant, apres)
            return o
        return self._transaction(faire)

    def enregistrer(self, ref: str, modification: dict | None = None, lier: list[dict] = (),
                    delier: list[dict] = (), joindre: list[dict] = (), detacher: list[str] = ()) -> str:
        """Tout ce qu'un « Enregistrer » de l'interface envoie, appliqué d'un bloc : les changements de la
        fiche (arguments de ``modifier``), puis les liens retirés, puis les liens ajoutés ({relation, cible,
        sources, extrait}). Si une partie échoue, rien n'est gardé. Une seule ligne d'historique par fiche."""
        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._regroupees = {}
            try:
                if modification:
                    try:
                        self.modifier(o, **modification)
                    except ErreurEdition as e:  # seulement des liens à changer : pas une erreur
                        if str(e) != "rien à modifier" or not (lier or delier or joindre or detacher):
                            raise
                for d in delier:
                    self.delier(o, d["relation"], d["cible"])
                for d in lier:
                    self.lier(o, d["relation"], d["cible"], d.get("sources") or [], d.get("extrait"))
                for chemin in detacher:
                    self.detacher(o, chemin)
                for d in joindre:  # {chemin, nom, legende} : fichiers déjà rangés (``fichiers.ranger``)
                    self.joindre(o, d["chemin"], d.get("nom") or "", d.get("legende"))
                if not (modification or lier or delier or joindre or detacher):
                    raise ErreurEdition("rien à modifier")
            finally:
                self._regroupees = None
            return o
        return self._transaction(faire)

    def lier(self, source_ref: str, type_ref: str, cible_ref: str, sources: list[str] = (),
             extrait: str | None = None) -> str:
        def faire() -> str:
            s, c = resoudre(self.cx, source_ref), resoudre(self.cx, cible_ref)
            self._pas_supprime(s)
            self._pas_supprime(c)
            tr, inverse = self._type_relation(type_ref, s)
            self._pas_calcule(tr)
            if inverse:
                s, c = c, s
            sym = self.cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (tr,)).fetchone()[0]
            if sym:
                s, c = min(s, c), max(s, c)
            if self.cx.execute("SELECT 1 FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                               (tr, s, c)).fetchone():
                raise ErreurEdition("ce lien existe déjà")
            self._pas_reciproque(tr, s, c)
            try:
                modeles.verifier_lien(self.cx, tr, s, c)
                modeles.verifier_nombre(self.cx, s, (tr, "sortant"))  # limite « au plus N » des deux côtés
                modeles.verifier_nombre(self.cx, c, (tr, "sortant" if sym else "entrant"))
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            avant = self._etat(s)
            ordre = self.cx.execute("SELECT coalesce(max(ordre), -1) + 1 FROM relation WHERE source_id=? "
                                    "AND type_relation_id=?", (s, tr)).fetchone()[0]
            rid = self.cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id, ordre) "
                                  "VALUES (?,?,?,?)", (tr, s, c, ordre)).lastrowid
            self._citer("relation", str(rid), list(sources), extrait)
            self._recalculer(calculs.concernes(self.cx, s, tr), deja_historisee=s)
            self._historiser(s, "modification", avant, self._etat(s))
            return s
        return self._transaction(faire)

    CHAMPS_CITATION = ("localisation", "extrait", "traduction", "commentaire")

    def modifier_citation(self, ref: str, rang: int, ajout_commentaire: str | None = None, **champs) -> str:
        """Change une citation d'une fiche (celle qui porte le numéro ``rang`` dans ``lire``) :
        localisation, extrait, traduction, commentaire (``None`` : inchangé, ``""`` : vidé) ; ``ajout_commentaire``
        complète le commentaire. La source citée ne change pas. Historique : la citation avant et après."""
        inconnus = set(champs) - set(self.CHAMPS_CITATION)
        if inconnus:
            raise ErreurEdition(f"champ de citation inconnu : {', '.join(sorted(inconnus))}")

        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            lignes = self.cx.execute("SELECT * FROM citation WHERE cible_table='objet' AND cible_id=? AND rang=?",
                                     (o, rang)).fetchall()
            if len(lignes) != 1:
                raise ErreurEdition(f"pas de citation n° {rang} sur cette fiche" if not lignes
                                    else f"plusieurs citations portent le n° {rang} sur cette fiche")
            ligne = dict(zip([c[0] for c in self.cx.execute("SELECT * FROM citation LIMIT 0").description], lignes[0]))
            nouveau = {k: (v.strip() or None) for k, v in champs.items() if v is not None}
            if ajout_commentaire and ajout_commentaire.strip():
                base = nouveau.get("commentaire", ligne["commentaire"]) or ""
                nouveau["commentaire"] = (base.rstrip() + " " + ajout_commentaire.strip()).strip()
            nouveau = {k: v for k, v in nouveau.items() if v != ligne[k]}
            if not nouveau:
                raise ErreurEdition("rien à modifier")
            avant = self._etat(o)
            avant["citation"] = {k: ligne[k] for k in ("rang", *self.CHAMPS_CITATION)}
            self.cx.execute(f"UPDATE citation SET {', '.join(k + '=?' for k in nouveau)} WHERE id=?",
                            (*nouveau.values(), ligne["id"]))
            apres = self._etat(o)
            apres["citation"] = {**avant["citation"], **nouveau}
            self._historiser(o, "modification", avant, apres)
            return o
        return self._transaction(faire)

    def delier(self, source_ref: str, type_ref: str, cible_ref: str) -> str:
        def faire() -> str:
            s, c = resoudre(self.cx, source_ref), resoudre(self.cx, cible_ref)
            tr, inverse = self._type_relation(type_ref, s)
            self._pas_calcule(tr)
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
            self._recalculer(calculs.concernes(self.cx, s, tr), deja_historisee=s)
            self._historiser(s, "modification", avant, self._etat(s))
            return s
        return self._transaction(faire)

    def retyper(self, source_ref: str, ancien_ref: str, cible_ref: str, nouveau_ref: str) -> list[str]:
        """Change le type d'un lien existant, en gardant ses dates et ses sources. ``nouveau_ref`` précédé de
        « ~ » (ou donné par son libellé inverse) : le lien est aussi retourné (la cible devient la source).
        Ex. ``retyper("France (3e)", "Membre de", "Empire colonial français", "Empire colonial")``.
        Renvoie les fiches changées (celles qui portaient ou portent désormais le lien)."""
        def faire() -> list[str]:
            s, c = resoudre(self.cx, source_ref), resoudre(self.cx, cible_ref)
            ancien, inv_a = self._type_relation(ancien_ref, s)
            nouveau, inv_n = self._type_relation(nouveau_ref, s)
            for tr in (ancien, nouveau):
                self._pas_calcule(tr)
            vs, vc = (c, s) if inv_a else (s, c)
            r = self.cx.execute("SELECT id FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                                (ancien, vs, vc)).fetchone()
            if not r:
                raise ErreurEdition("ce lien n'existe pas")
            ns, nc = (c, s) if inv_n else (s, c)
            if self.cx.execute("SELECT symetrique FROM type_relation WHERE id=?", (nouveau,)).fetchone()[0]:
                ns, nc = min(ns, nc), max(ns, nc)
            if (ns, nc, nouveau) == (vs, vc, ancien):
                raise ErreurEdition("rien à changer")
            if self.cx.execute("SELECT 1 FROM relation WHERE type_relation_id=? AND source_id=? AND cible_id=?",
                               (nouveau, ns, nc)).fetchone():
                raise ErreurEdition("ce lien existe déjà avec le nouveau type : retirer plutôt l'ancien (delier)")
            touchees = list(dict.fromkeys([vs, ns]))
            avant = {o: self._etat(o) for o in touchees}
            ordre = self.cx.execute("SELECT coalesce(max(ordre), -1) + 1 FROM relation WHERE source_id=? "
                                    "AND type_relation_id=?", (ns, nouveau)).fetchone()[0]
            self.cx.execute("UPDATE relation SET type_relation_id=?, source_id=?, cible_id=?, ordre=? WHERE id=?",
                            (nouveau, ns, nc, ordre, r[0]))
            self._pas_reciproque(nouveau, ns, nc)
            for o in touchees:
                self._recalculer(calculs.concernes(self.cx, o, ancien), deja_historisee=o)
                self._recalculer(calculs.concernes(self.cx, o, nouveau), deja_historisee=o)
                self._historiser(o, "modification", avant[o], self._etat(o))
            return touchees
        return self._transaction(faire)

    def supprimer_type_relation(self, code: str) -> dict:
        """Retire du catalogue un type de lien qui ne sert à aucun lien (même sur une fiche à la corbeille), ni
        dans l'encart d'un modèle. Ses règles de modèles (obligatoire, interdit, « au plus N ») partent avec lui.
        Renvoie {"id", "regles"} (nombre de règles retirées)."""
        def faire() -> dict:
            r = self.cx.execute("SELECT id, code FROM type_relation WHERE code = ? COLLATE NOCASE",
                                (code.strip().removeprefix(INVERSE),)).fetchone()
            if not r:
                raise ErreurEdition(f"type de lien inconnu : « {code} » (liste : « types-relation »)")
            tid, code_ = r
            n = self.cx.execute("SELECT count(*) FROM relation WHERE type_relation_id=?", (tid,)).fetchone()[0]
            if n:
                raise ErreurEdition(f"« {code_} » sert encore à {n} lien(s) : les retirer ou les retyper d'abord "
                                    f"(« delier {code_} » + filtre, « retyper {code_} AUTRE »)")
            encarts = [x[0] for x in self.cx.execute(
                "SELECT t.code FROM type t WHERE t.encart IS NOT NULL AND (instr(t.encart, ?) OR instr(t.encart, ?))",
                (f'"{code_}"', f'"{INVERSE}{code_}"'))]
            if encarts:
                raise ErreurEdition(f"« {code_} » est dans l'encart de : {', '.join(encarts)} (l'en retirer d'abord)")
            regles = self.cx.execute("DELETE FROM regle_lien WHERE type_relation_id=?", (tid,)).rowcount
            regles += self.cx.execute("DELETE FROM limite_propriete WHERE nature='lien' AND code IN (?, ?)",
                                      (tid, code_)).rowcount
            self.cx.execute("DELETE FROM type_relation_admis WHERE type_relation_id=?", (tid,))
            self.cx.execute("DELETE FROM type_relation WHERE id=?", (tid,))
            return {"id": tid, "regles": regles}
        return self._transaction(faire)

    def creer_type_relation(self, code: str, libelle: str, inverse: str | None = None, symetrique: bool = False,
                            sans_reciproque: bool = False, role: str | None = None) -> str:
        """Nouveau type de lien, rangé dans le catalogue (catalogues/type_relation.jsonl). ``inverse`` : son nom
        vu depuis la cible (« Membre de » pour « Membres ») ; un lien symétrique n'en a pas. ``role`` : rôle
        temporel (``ROLES_TEMPS``) : « debut » pour un lien vers l'événement qui commence la fiche (naissance,
        apparition, début d'un événement prolongé), qui la date ; « fin » pour celui qui la termine…"""
        def faire() -> str:
            if role is not None and role not in ROLES_TEMPS:
                raise ErreurEdition(f"rôle inconnu : « {role} » (au choix : {', '.join(ROLES_TEMPS)})")
            if role and symetrique:
                raise ErreurEdition("un lien symétrique n'a pas de rôle temporel (il n'a pas de sens)")
            code_, libelle_ = code.strip(), libelle.strip()
            inverse_ = (inverse or "").strip() or None
            if not code_ or not libelle_:
                raise ErreurEdition("le code et le libellé sont obligatoires")
            if code_.startswith(INVERSE):
                raise ErreurEdition(f"un code ne commence pas par « {INVERSE} »")
            if symetrique and (inverse_ or sans_reciproque):
                raise ErreurEdition("un lien symétrique n'a ni libellé inverse ni sens unique")
            if self.cx.execute("SELECT 1 FROM type_relation WHERE code = ? COLLATE NOCASE", (code_,)).fetchone():
                raise ErreurEdition(f"le type de lien « {code_} » existe déjà")
            for nom in filter(None, (libelle_, inverse_)):
                if self.cx.execute("SELECT 1 FROM type_relation WHERE code = ?1 COLLATE NOCASE OR libelle = ?1 "
                                   "COLLATE NOCASE OR libelle_inverse = ?1 COLLATE NOCASE", (nom,)).fetchone():
                    raise ErreurEdition(f"« {nom} » nomme déjà un autre type de lien : choisir un autre nom")
            tid = "rel:" + code_
            self.cx.execute("INSERT INTO type_relation (id, code, libelle, libelle_inverse, symetrique, "
                            "sans_reciproque, role_temps) VALUES (?,?,?,?,?,?,?)",
                            (tid, code_, libelle_, inverse_, int(symetrique), int(sans_reciproque), role or None))
            return tid
        return self._transaction(faire)

    def creer_champ(self, type_code: str, code: str, nature: str = "texte", libelle: str | None = None) -> str:
        """Nouveau champ d'un modèle (et de ses sous-modèles), rangé dans le catalogue (catalogues/champ.jsonl).
        ``nature`` : texte, nombre, date ou booléen (case à cocher : « en cours »…)."""
        def faire() -> str:
            if nature not in NATURES_CHAMP:
                raise ErreurEdition(f"nature inconnue : « {nature} » (au choix : {', '.join(NATURES_CHAMP)})")
            tid = resoudre_type(self.cx, type_code)
            code_ = code.strip()
            if not code_:
                raise ErreurEdition("le code du champ est obligatoire")
            famille = set(ascendance(self.cx, tid)) | set(_sous_types(self.cx, tid))
            if self.cx.execute(f"SELECT 1 FROM champ WHERE code = ? COLLATE NOCASE AND type_id IN "
                               f"({','.join('?' * len(famille))})", (code_, *famille)).fetchone():
                raise ErreurEdition(f"le champ « {code_} » existe déjà pour ce modèle (ou un modèle parent ou enfant)")
            type_code_ = self.cx.execute("SELECT code FROM type WHERE objet_id=?", (tid,)).fetchone()[0]
            cid = f"champ:{type_code_}:{code_}"
            self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature) VALUES (?,?,?,?,?)",
                            (cid, tid, code_, (libelle or code_).strip(), nature))
            return cid
        return self._transaction(faire)

    def creer_terme(self, axe: str, libelle: str, parent: str | None = None, definition: str | None = None,
                    nouvel_axe: str | None = None) -> str:
        """Nouveau terme de classement, rangé dans le catalogue (catalogues/terme.jsonl). ``axe`` : code de l'axe ;
        s'il n'existe pas, ``nouvel_axe`` (son libellé) le crée. ``parent`` : terme du même axe qui le regroupe."""
        def faire() -> str:
            code, libelle_ = axe.strip(), libelle.strip()
            if not code or not libelle_:
                raise ErreurEdition("l'axe et le terme sont obligatoires")
            r = self.cx.execute("SELECT id FROM axe WHERE code = ? COLLATE NOCASE", (code,)).fetchone()
            if r:
                if nouvel_axe:
                    raise ErreurEdition(f"l'axe « {code} » existe déjà : retirer --nouvel-axe")
                axe_id = r[0]
            elif nouvel_axe and nouvel_axe.strip():
                if self.cx.execute("SELECT 1 FROM axe WHERE libelle = ? COLLATE NOCASE",
                                   (nouvel_axe.strip(),)).fetchone():
                    raise ErreurEdition(f"« {nouvel_axe.strip()} » nomme déjà un autre axe")
                axe_id = f"axe:{code}"
                self.cx.execute("INSERT INTO axe (id, code, libelle) VALUES (?,?,?)", (axe_id, code, nouvel_axe.strip()))
            else:
                raise ErreurEdition(f"axe inconnu : « {code} » (pour le créer : --nouvel-axe \"Libellé\")")
            if any(r[0].casefold() == libelle_.casefold() for r in self.cx.execute(
                    "SELECT libelle FROM terme WHERE axe_id = ?", (axe_id,))):  # NOCASE ignore les accents : « É »
                raise ErreurEdition(f"le terme « {libelle_} » existe déjà dans l'axe « {code} »")
            parent_id = None
            if parent:
                p = self.cx.execute("SELECT id FROM terme WHERE axe_id = ? AND libelle = ? COLLATE NOCASE",
                                    (axe_id, parent.strip())).fetchone()
                if not p:
                    raise ErreurEdition(f"terme parent inconnu dans l'axe « {code} » : « {parent.strip()} »")
                parent_id = p[0]
            tid = f"terme:{code}:{libelle_}"
            self.cx.execute("INSERT INTO terme (id, axe_id, parent_id, libelle, definition) VALUES (?,?,?,?,?)",
                            (tid, axe_id, parent_id, libelle_, (definition or "").strip() or None))
            return tid
        return self._transaction(faire)

    def _terme_de_l_axe(self, axe: str, libelle: str) -> tuple[str, str]:
        """(id du terme, id de l'axe) ; ErreurEdition si l'axe ou le terme n'existe pas."""
        r = self.cx.execute("SELECT id FROM axe WHERE code = ? COLLATE NOCASE", (axe.strip(),)).fetchone()
        if not r:
            raise ErreurEdition(f"axe inconnu : « {axe.strip()} »")
        t = next((x[0] for x in self.cx.execute("SELECT id, libelle FROM terme WHERE axe_id = ?", (r[0],))
                  if x[1].casefold() == libelle.strip().casefold()), None)
        if not t:
            raise ErreurEdition(f"terme inconnu dans l'axe « {axe.strip()} » : « {libelle.strip()} »")
        return t, r[0]

    def modifier_terme(self, axe: str, libelle: str, nouveau_libelle: str | None = None,
                       parent: str | None = None, definition: str | None = None) -> str:
        """Renomme un terme de classement, le range sous un autre terme du même axe (``parent`` ; « racine » :
        à la racine) ou change sa définition. Les fiches classées le gardent : son identifiant ne change pas
        (« Univers réels » devient « Ligne principale » sans toucher aux 34 000 fiches)."""
        def faire() -> str:
            tid, axe_id = self._terme_de_l_axe(axe, libelle)
            if nouveau_libelle is not None:
                nouveau = nouveau_libelle.strip()
                if not nouveau:
                    raise ErreurEdition("le nouveau nom du terme est vide")
                if any(r[0] != tid and r[1].casefold() == nouveau.casefold() for r in self.cx.execute(
                        "SELECT id, libelle FROM terme WHERE axe_id = ?", (axe_id,))):
                    raise ErreurEdition(f"le terme « {nouveau} » existe déjà dans l'axe « {axe.strip()} »")
                self.cx.execute("UPDATE terme SET libelle = ? WHERE id = ?", (nouveau, tid))
            if parent is not None:
                if parent.strip().casefold() == "racine":
                    parent_id = None
                else:
                    parent_id, _ = self._terme_de_l_axe(axe, parent)
                    if parent_id in descendants(self.cx, tid):
                        raise ErreurEdition(f"« {parent.strip()} » est « {libelle.strip()} » ou un de ses "
                                            "sous-termes : un terme ne peut pas se ranger sous lui-même")
                self.cx.execute("UPDATE terme SET parent_id = ? WHERE id = ?", (parent_id, tid))
            if definition is not None:
                self.cx.execute("UPDATE terme SET definition = ? WHERE id = ?", (definition.strip() or None, tid))
            return tid
        return self._transaction(faire)

    def regler_ligne(self, univers: str, parente: str | None = None, divergence: str | None = None,
                     aucune: bool = False) -> str:
        """Fait d'un univers (terme de l'axe « univers » qui a sa fiche) une ligne temporelle : ``parente``, la
        ligne dont elle part, et ``divergence``, la date où elle s'en sépare (« 2015-01-11 », « 1750 »). Elle
        reçoit alors tout ce que sa parente avait à cette date (omnipotent/divergence.py). ``aucune`` : ce
        n'est plus une ligne qui part d'une autre. Rend l'identifiant de la fiche de la ligne."""
        def faire() -> str:
            tid, _ = self._terme_de_l_axe(AXE_UNIVERS, univers)
            o = self.cx.execute("SELECT objet_id FROM terme WHERE id = ?", (tid,)).fetchone()[0]
            if not o:
                raise ErreurEdition(f"« {univers.strip()} » n'a pas de fiche : impossible d'en faire une ligne")
            avant = self._etat(o)
            existe = self.cx.execute("SELECT parente_id, divergence_giga, divergence_reste, divergence_precision "
                                     "FROM ligne_temporelle WHERE objet_id = ?", (o,)).fetchone()
            parente_id, giga, reste, precision = existe or (None, None, None, None)
            if aucune:
                parente_id = giga = reste = precision = None
            if parente is not None:
                pid, _ = self._terme_de_l_axe(AXE_UNIVERS, parente)
                parente_id = self.cx.execute("SELECT objet_id FROM terme WHERE id = ?", (pid,)).fetchone()[0]
                if not parente_id:
                    raise ErreurEdition(f"« {parente.strip()} » n'a pas de fiche : ce ne peut pas être une parente")
                if parente_id == o:
                    raise ErreurEdition("une ligne ne peut pas partir d'elle-même")
                anc = parente_id
                while anc:  # pas de boucle : la parente ne doit pas descendre de cette ligne
                    anc = (self.cx.execute("SELECT parente_id FROM ligne_temporelle WHERE objet_id = ?",
                                           (anc,)).fetchone() or (None,))[0]
                    if anc == o:
                        raise ErreurEdition(f"« {parente.strip()} » part déjà de « {univers.strip()} » : boucle")
                if not self.cx.execute("SELECT 1 FROM ligne_temporelle WHERE objet_id = ?", (parente_id,)).fetchone():
                    self.cx.execute("INSERT INTO ligne_temporelle (objet_id) VALUES (?)", (parente_id,))
            if divergence is not None:
                from omnipotent.temps import analyser_date
                try:
                    d = analyser_date(divergence)
                except ValueError as e:
                    raise ErreurEdition(str(e)) from None
                giga, reste = d.instant.en_paire()
                precision = d.precision.value
            if parente_id is None and giga is not None:
                raise ErreurEdition("une date de divergence demande une ligne parente (--parente)")
            if existe:
                self.cx.execute("UPDATE ligne_temporelle SET parente_id=?, divergence_giga=?, divergence_reste=?, "
                                "divergence_precision=? WHERE objet_id=?", (parente_id, giga, reste, precision, o))
            else:
                self.cx.execute("INSERT INTO ligne_temporelle (objet_id, parente_id, divergence_giga, "
                                "divergence_reste, divergence_precision) VALUES (?,?,?,?,?)",
                                (o, parente_id, giga, reste, precision))
            self._historiser(o, "modification", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def supprimer(self, ref: str) -> str:
        """Met la fiche à la corbeille : masquée partout, mais gardée (liens et historique compris)."""
        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            avant = self._etat(o)
            self.cx.execute(f"UPDATE objet SET supprime_le={MAINTENANT} WHERE id=?", (o,))
            self._recalculer(calculs.concernes(self.cx, o), deja_historisee=o)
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
            self._recalculer(calculs.concernes(self.cx, o), deja_historisee=o)
            self._historiser(o, "restauration", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def joindre(self, ref: str, chemin: str, nom: str = "", legende: str | None = None,
                type_mime: str | None = None) -> str:
        """Joint à la fiche un fichier déjà rangé dans le dossier des fichiers (``fichiers.ranger``).
        ``nom`` : son nom d'origine, qui donne le type (image…) et la légende par défaut."""
        if not fichiers.CHEMIN.match(chemin or ""):
            raise ErreurEdition(f"chemin de fichier invalide : {chemin}")

        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            if self.cx.execute("SELECT 1 FROM piece_jointe WHERE objet_id=? AND chemin=?", (o, chemin)).fetchone():
                raise ErreurEdition(f"ce fichier est déjà joint à « {nom_principal(self.cx, o)} »")
            avant = self._etat(o)
            self.cx.execute("INSERT INTO piece_jointe (objet_id, chemin, type_mime, legende) VALUES (?,?,?,?)",
                            (o, chemin, type_mime or fichiers.type_mime(nom or chemin),
                             (legende if legende is not None else nom).strip() or None))
            self._historiser(o, "modification", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def detacher(self, ref: str, chemin: str) -> str:
        """Retire un fichier joint de la fiche (le fichier reste dans les données : l'historique y renvoie)."""
        def faire() -> str:
            o = resoudre(self.cx, ref)
            self._pas_supprime(o)
            avant = self._etat(o)
            if not self.cx.execute("DELETE FROM piece_jointe WHERE objet_id=? AND chemin=?", (o, chemin)).rowcount:
                raise ErreurEdition(f"aucun fichier « {chemin} » joint à « {nom_principal(self.cx, o)} »")
            self._historiser(o, "modification", avant, self._etat(o))
            return o
        return self._transaction(faire)

    def titrer_sources(self, appliquer: bool = False) -> list[dict]:
        """Sources web dont le nom n'est que l'adresse (ou le nom du site) : titre lisible déduit de l'adresse.
        Sans `appliquer`, ne change rien et renvoie seulement la liste {id, avant, apres}."""
        def faire() -> list[dict]:
            res = []
            for o, nom, url in self.cx.execute(
                    "SELECT o.id, n.texte, v.texte FROM objet o "
                    "JOIN nom n ON n.objet_id=o.id AND n.sorte='principal' "
                    "JOIN valeur v ON v.objet_id=o.id AND v.champ_id='champ:Source:url' "
                    "WHERE o.supprime_le IS NULL ORDER BY o.id").fetchall():
                if not url or not nom_illisible(nom, url):
                    continue
                titre = titre_depuis_url(url)
                if titre != nom and titre != url:
                    res.append({"id": o, "avant": nom, "apres": titre})
            if appliquer:
                for r in res:
                    avant = self._etat(r["id"])
                    self.cx.execute("UPDATE nom SET texte=? WHERE objet_id=? AND sorte='principal' AND texte=?",
                                    (r["apres"], r["id"], r["avant"]))
                    self._rafraichir_recherche(r["id"])
                    self._historiser(r["id"], "modification", avant, self._etat(r["id"]))
            return res
        return self._transaction(faire)

    def regler_lien(self, type_code: str, lien: str, regle: str | None) -> str:
        """Pose la règle d'un lien dans le modèle d'un type : « obligatoire », « facultatif », « interdit », ou
        None pour revenir à la règle héritée du type parent. ``lien`` : code du type de relation, précédé de
        « ~ » si les fiches du type en sont la cible. Inscrit dans l'historique de la fiche du type."""
        return self.regler_liens(type_code, {lien: regle})

    def regler_liens(self, type_code: str, regles: dict[str, str | None]) -> str:
        """Plusieurs règles d'un même type à la fois (une seule ligne d'historique). Clés : codes de lien, ou
        « axe:code » (classement), « champ:code » (champ)."""
        def faire() -> str:
            try:
                tid = modeles._type_id(self.cx, type_code)
                a_poser = {}
                for lien, regle in regles.items():
                    if regle is not None and regle not in modeles.REGLES:
                        raise ErreurEdition(f"règle inconnue : « {regle} » (au choix : {', '.join(modeles.REGLES)})")
                    a_poser[modeles.lire_cle(self.cx, lien)] = regle
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            types, propres = modeles._types(self.cx), modeles._regles_propres(self.cx)
            for lien, regle in regles.items():
                imp = modeles.imposee(types, propres, tid, modeles.lire_cle(self.cx, lien))
                if regle is not None and imp and regle != imp[0]:
                    raise ErreurEdition(
                        f"« {modeles.libelle_lien(self.cx, lien)} » est {imp[0]} pour « {types[imp[1]]['code']} » : "
                        f"un sous-modèle ne peut pas l'assouplir (à changer sur « {types[imp[1]]['code']} »)")
            avant = self._etat(tid)
            for k, regle in a_poser.items():
                self._ecrire_regle(tid, k, regle)
            apres = self._etat(tid)
            if apres != avant:
                self._historiser(tid, "modification", avant, apres)
            self._retirer_conflits(tid)
            return tid
        return self._transaction(faire)

    def limiter(self, type_code: str, limites: dict[str, int | None] | None = None,
                minimums: dict[str, int | None] | None = None) -> str:
        """Bornes du modèle d'un type, par propriété (clés comme pour les règles : « code », « ~code »,
        « axe:code », « champ:code ») :

        - ``limites`` : « au plus N » ({propriété: N, ou None : pas de limite propre, donc infinie ou celle du
          parent}). Un sous-modèle peut seulement la baisser ; elle ne peut pas être sous le minimum.
        - ``minimums`` : « au moins N ». 0 rend la propriété facultative, 1 obligatoire ; 2 ou plus la rend
          obligatoire et garde le nombre. None : plus de minimum propre. Un sous-modèle peut seulement le monter.

        Les bornes des sous-modèles devenues inutiles sont retirées. Une ligne d'historique sur la fiche du modèle."""
        def faire() -> str:
            libelle = lambda cle: modeles.libelle_lien(self.cx, cle)
            entier = lambda cle, n, plus_petit: (
                isinstance(n, int) and not isinstance(n, bool) and n >= plus_petit) or self._refuser(
                f"« {libelle(cle)} » : un nombre entier, {plus_petit} ou plus (reçu « {n} »)")
            try:
                tid = modeles._type_id(self.cx, type_code)
                types, propres = modeles._types(self.cx), modeles._regles_propres(self.cx)
                maxis, minis = modeles._limites_propres(self.cx), modeles._limites_propres(self.cx, "minimum")
                regles, mins, maxs = {}, {}, {}
                for cle, n in (minimums or {}).items():
                    k = modeles.lire_cle(self.cx, cle)
                    if n is None:
                        mins[k] = None
                        continue
                    entier(cle, n, 0)
                    voulue = "obligatoire" if n >= 1 else "facultatif"
                    actuelle = modeles._effective(types, propres, tid, k)[0]
                    imp = modeles.imposee(types, propres, tid, k)
                    if n == 0 and actuelle == "interdit":
                        voulue = "interdit"  # au moins 0 : rien ne change pour une propriété interdite
                    if imp and imp[0] != voulue:
                        raise ErreurEdition(f"« {libelle(cle)} » est {imp[0]} pour « {types[imp[1]]['code']} » : "
                                            "un sous-modèle peut seulement durcir (à changer sur ce modèle-là)")
                    if voulue != actuelle:
                        regles[k] = voulue
                    plancher, ou = modeles._minimum(types, propres, minis, types[tid]["parent"], k)
                    if n < plancher:
                        raise ErreurEdition(f"« {libelle(cle)} » : au moins {plancher} pour « {types[ou]['code']} » : "
                                            "un sous-modèle peut seulement monter ce minimum")
                    mins[k] = n if n >= 2 and n > plancher else None
                for cle, n in (limites or {}).items():
                    k = modeles.lire_cle(self.cx, cle)
                    if n is not None:
                        entier(cle, n, 1)
                        cap, ou = modeles.limite_imposee(types, maxis, tid, k)
                        if cap is not None and n > cap:
                            raise ErreurEdition(
                                f"« {libelle(cle)} » : au plus {cap} pour « {types[ou]['code']} » : un sous-modèle "
                                f"peut seulement baisser cette limite (à changer sur « {types[ou]['code']} »)")
                    maxs[k] = n
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            avant = self._etat(tid)
            for k, regle in regles.items():
                self._ecrire_regle(tid, k, regle)
            for k, n in mins.items():
                self._ecrire_limite(tid, k, "minimum", n)
            for k, n in maxs.items():
                self._ecrire_limite(tid, k, "maximum", n)
            types, propres = modeles._types(self.cx), modeles._regles_propres(self.cx)
            maxis, minis = modeles._limites_propres(self.cx), modeles._limites_propres(self.cx, "minimum")
            for k in set(mins) | set(maxs):  # au plus ≥ au moins, une fois tout posé (sinon tout est annulé)
                mini = modeles._minimum(types, propres, minis, tid, k)[0]
                maxi = modeles._limite(types, maxis, tid, k)[0]
                if maxi is not None and maxi < mini:
                    cle = modeles.texte_cle(modeles._types_relation(self.cx), k)
                    raise ErreurEdition(f"« {libelle(cle)} » : au plus {maxi} mais au moins {mini} : impossible")
            apres = self._etat(tid)
            if apres != avant:
                self._historiser(tid, "modification", avant, apres)
            self._retirer_conflits(tid)
            return tid
        return self._transaction(faire)

    @staticmethod
    def _refuser(message: str):
        raise ErreurEdition(message)

    def _ecrire_limite(self, tid: str, k: tuple, borne: str, n: int | None) -> None:
        """Pose (ou retire, ``n`` None) une borne, « maximum » ou « minimum », sans toucher à l'autre."""
        assert borne in ("maximum", "minimum")
        nature, code, sens = modeles._ligne_limite(k)
        cle = (tid, nature, code, sens)
        self.cx.execute("INSERT OR IGNORE INTO limite_propriete (type_id, nature, code, sens) VALUES (?,?,?,?)", cle)
        self.cx.execute(f"UPDATE limite_propriete SET {borne}=? WHERE type_id=? AND nature=? AND code=? AND sens=?",
                        (n, *cle))
        self.cx.execute("DELETE FROM limite_propriete WHERE type_id=? AND nature=? AND code=? AND sens=? "
                        "AND maximum IS NULL AND minimum IS NULL", cle)

    def regler_encart(self, type_code: str, lignes: list | None) -> str:
        """L'encart d'un modèle : les propriétés qui vont dans l'encart de ses fiches, dans l'ordre (clés comme
        pour les règles, ou {cle, libelle}). None : le modèle reprend l'encart de son parent. Une ligne
        d'historique sur la fiche du modèle."""
        def faire() -> str:
            try:
                tid = modeles._type_id(self.cx, type_code)
                if lignes is None:
                    if not modeles._types(self.cx)[tid]["parent"]:
                        raise ErreurEdition("un modèle racine n'a pas de parent dont reprendre l'encart")
                    texte = None
                else:
                    texte = json.dumps(modeles.nouvel_encart(self.cx, tid, lignes), ensure_ascii=False)
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            avant = self._etat(tid)
            self.cx.execute("UPDATE type SET encart=? WHERE objet_id=?", (texte, tid))
            apres = self._etat(tid)
            if apres != avant:
                self._historiser(tid, "modification", avant, apres)
            return tid
        return self._transaction(faire)

    def enregistrer_modele(self, type_code: str, regles: dict[str, str | None] | None = None,
                           encart: list | None | object = INCHANGE, limites: dict[str, int | None] | None = None,
                           minimums: dict[str, int | None] | None = None) -> str:
        """Tout ce qu'un « Enregistrer » de l'écran des modèles envoie, appliqué d'un bloc : les règles d'abord
        (une propriété qu'on autorise peut alors entrer dans l'encart), puis les bornes « au plus » / « au moins »
        (voir ``limiter``), puis l'encart (None : reprendre celui du
        parent ; ``INCHANGE`` : ne pas y toucher). Si une partie échoue, rien n'est gardé. Une seule ligne
        d'historique sur la fiche du modèle."""
        def faire() -> str:
            if not regles and not limites and not minimums and encart is INCHANGE:
                raise ErreurEdition("rien à enregistrer")
            self._regroupees = {}
            try:
                tid = None
                if regles:
                    tid = self.regler_liens(type_code, regles)
                if limites or minimums:
                    tid = self.limiter(type_code, limites or {}, minimums or {})
                if encart is not INCHANGE:
                    tid = self.regler_encart(type_code, encart)
            finally:
                self._regroupees = None
            return tid
        return self._transaction(faire)

    def _ecrire_regle(self, tid: str, k: tuple, regle: str | None) -> None:
        tr, sens = k
        if tr.startswith("#"):  # classement (« #axe », code) ou champ (« #champ », code)
            self.cx.execute("DELETE FROM regle_propriete WHERE type_id=? AND nature=? AND code=?", (tid, tr[1:], sens))
            if regle is not None:
                self.cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES (?,?,?,?)",
                                (tid, tr[1:], sens, regle))
            return
        self.cx.execute("DELETE FROM regle_lien WHERE type_id=? AND type_relation_id=? AND sens=?", (tid, tr, sens))
        if regle is not None:
            self.cx.execute("INSERT INTO regle_lien (type_id, type_relation_id, sens, regle) VALUES (?,?,?,?)",
                            (tid, tr, sens, regle))

    def _retirer_conflits(self, tid: str) -> None:
        """Retire, sur ``tid`` et ses sous-modèles, les règles qu'un parent rend impossibles (il a durci la
        règle, ou le modèle a été rangé ailleurs) : le sous-modèle reprend la règle imposée."""
        par_modele: dict[str, list[tuple]] = {}
        for t, k in modeles.regles_en_conflit(self.cx, tid):
            par_modele.setdefault(t, []).append(("regle", k))
        for t, k, borne in modeles.limites_en_conflit(self.cx, tid):  # borne devenue inutile
            par_modele.setdefault(t, []).append((borne, k))
        for t, cles in par_modele.items():
            avant = self._etat(t)
            for quoi, k in cles:
                if quoi == "regle":
                    self._ecrire_regle(t, k, None)
                else:
                    self._ecrire_limite(t, k, quoi, None)
            self._historiser(t, "modification", avant, self._etat(t))

    def creer_modele(self, nom: str, parent: str | None = None, note: str | None = None) -> str:
        """Nouveau modèle (un type de fiche), sous ``parent`` s'il est donné : il en hérite toutes les règles.
        Son code est son nom. Renvoie l'identifiant de sa fiche."""
        def faire() -> str:
            code = " ".join(nom.split())
            if not code:
                raise ErreurEdition("le nom du modèle est obligatoire")
            if self.cx.execute("SELECT 1 FROM type WHERE code = ? COLLATE NOCASE", (code,)).fetchone():
                raise ErreurEdition(f"le modèle « {code} » existe déjà")
            parent_id = modeles._type_id(self.cx, parent) if parent else None
            o = f"type:{code}"
            if self.cx.execute("SELECT 1 FROM objet WHERE id=?", (o,)).fetchone():
                o = f"type:{uuid.uuid4()}"
            self.cx.execute("INSERT INTO objet (id, type_id) VALUES (?, 'type:Type')", (o,))
            self.cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", (o, code))
            if note:
                self.cx.execute("INSERT INTO note (objet_id, markdown) VALUES (?,?)", (o, note))
            self.cx.execute("INSERT INTO type (objet_id, code, parent_id) VALUES (?,?,?)", (o, code, parent_id))
            self._rafraichir_recherche(o)
            self._historiser(o, "création", None, self._etat(o))
            return o
        return self._transaction(faire)

    def deplacer_modele(self, code: str, parent: str | None) -> str:
        """Range un modèle sous un autre (``parent``), ou à la racine (None). Refuse de le ranger sous lui-même
        ou sous un de ses sous-modèles."""
        def faire() -> str:
            tid = modeles._type_id(self.cx, code)
            parent_id = modeles._type_id(self.cx, parent) if parent else None
            if parent_id and parent_id in modeles._descendance(modeles._types(self.cx), tid):
                raise ErreurEdition(f"« {parent} » est « {code} » ou un de ses sous-modèles")
            avant = self._etat(tid)
            self.cx.execute("UPDATE type SET parent_id=? WHERE objet_id=?", (parent_id, tid))
            apres = self._etat(tid)
            if apres == avant:
                raise ErreurEdition("rien à modifier")
            self._historiser(tid, "modification", avant, apres)
            self._retirer_conflits(tid)  # rangé sous un modèle plus strict : il en prend les règles imposées
            return tid
        return self._transaction(faire)

    def reprendre_axe(self, axe: str, sous: str, remplace: list[str] = (), sauf: list[str] = (),
                      appliquer: bool = False) -> dict:
        """Les termes d'un axe qui disent ce qu'est une fiche (sortes d'événement, formes de faction…) deviennent
        des sous-modèles de ``sous`` (rangés comme les termes : un terme enfant sous son parent), et les fiches
        classées ainsi passent dans ce sous-modèle (leur classement dans l'axe est retiré : le modèle le dit).

        Une fiche ne change que si son modèle est ``sous`` ou un de ``remplace`` (« Événement ponctuel » : la
        forme de la date se lit dans ses dates) et qu'elle n'a qu'un terme de l'axe ; sinon elle garde son
        modèle et son classement (comptée dans le bilan), de même qu'une fiche qui dure sans date de fin (un
        événement prolongé encore en cours) quand le sous-modèle serait ponctuel. Les termes de ``sauf`` (« Autre ») ne deviennent pas
        des modèles et restent des classements. Le suffixe « (faction) » d'un terme est retiré du nom du modèle
        quand le modèle parent s'appelle ainsi. Sans ``appliquer`` : seulement le bilan, rien n'est écrit."""
        def faire() -> dict:
            r = self.cx.execute("SELECT id, code FROM axe WHERE code = ? COLLATE NOCASE", (axe,)).fetchone()
            if not r:
                raise ErreurEdition(f"axe inconnu : « {axe} »")
            axe_id = r[0]
            try:
                sous_id = modeles._type_id(self.cx, sous)
                accepte = {sous_id} | {modeles._type_id(self.cx, x) for x in remplace}
            except modeles.ErreurModele as e:
                raise ErreurEdition(str(e)) from None
            types = modeles._types(self.cx)
            famille = set(modeles._descendance(types, sous_id))
            par_code = {d["code"].casefold(): t for t, d in types.items()}
            exclus = {x.casefold() for x in sauf}
            suffixe = f" ({types[sous_id]['code'].casefold()})"
            termes = {t: (lib, parent, definition) for t, lib, parent, definition in self.cx.execute(
                "SELECT id, libelle, parent_id, definition FROM terme WHERE axe_id=?", (axe_id,))
                if lib.casefold() not in exclus}

            def code_de(t: str) -> str:
                lib = termes[t][0]
                return lib[:-len(suffixe)] if lib.casefold().endswith(suffixe) else lib

            # modèles : un par terme, sous le modèle du terme parent (s'il est repris), sinon sous ``sous``
            a_creer, conflits = [], []
            for t in sorted(termes, key=lambda x: termes[x][0].casefold()):
                code = code_de(t)
                existant = par_code.get(code.casefold())
                if existant and existant not in famille:
                    conflits.append(code)
                elif not existant:
                    a_creer.append(t)
            if conflits:
                raise ErreurEdition("ces noms sont déjà des modèles hors de « " + types[sous_id]["code"] + " » : "
                                    + ", ".join(conflits))

            def parent_de(t: str) -> str:
                p = termes[t][1]
                return code_de(p) if p in termes else types[sous_id]["code"]

            fiches: dict[str, dict] = {}
            for o, terme, type_id in self.cx.execute(
                    "SELECT c.objet_id, c.terme_id, o.type_id FROM classement c JOIN terme t ON t.id = c.terme_id "
                    "JOIN objet o ON o.id = c.objet_id WHERE t.axe_id = ?", (axe_id,)):
                f = fiches.setdefault(o, {"type": type_id, "termes": set()})
                f["termes"].add(terme)
            # une fiche qui dure sans date de fin (événement prolongé encore en cours) ne passe pas dans un
            # sous-modèle ponctuel : sa durée changerait (voir omnipotent/divergence.py)
            from omnipotent import divergence
            ponctuels = divergence._types_ponctuels(self.cx)
            vers_ponctuel = sous_id in ponctuels
            bornes = divergence.bornes(self.cx) if vers_ponctuel else {}
            deplacees: dict[str, list[str]] = {}
            multiples, hors, gardees, sans_fin = [], {}, {}, []
            for o, f in fiches.items():
                repris = f["termes"] & termes.keys()
                if not repris:
                    for t in f["termes"]:
                        lib = self.cx.execute("SELECT libelle FROM terme WHERE id=?", (t,)).fetchone()[0]
                        gardees[lib] = gardees.get(lib, 0) + 1
                elif len(repris) > 1:
                    multiples.append(o)
                elif f["type"] not in accepte:
                    code = types[f["type"]]["code"]
                    hors[code] = hors.get(code, 0) + 1
                elif vers_ponctuel and f["type"] not in ponctuels and bornes.get(o, (None, None))[1] is None:
                    sans_fin.append(o)
                else:
                    deplacees.setdefault(next(iter(repris)), []).append(o)
            bilan = {
                "axe": r[1], "sous": types[sous_id]["code"],
                "modeles_crees": [{"modele": code_de(t), "parent": parent_de(t)} for t in a_creer],
                "fiches_deplacees": {code_de(t): len(v) for t, v in sorted(deplacees.items(),
                                                                         key=lambda x: -len(x[1]))},
                "total_deplacees": sum(len(v) for v in deplacees.values()),
                "plusieurs_termes": [nom_principal(self.cx, o) for o in multiples[:50]],
                "total_plusieurs_termes": len(multiples),
                "autres_modeles": dict(sorted(hors.items(), key=lambda x: -x[1])),
                "durables_sans_fin": [nom_principal(self.cx, o) for o in sans_fin[:50]],
                "total_durables_sans_fin": len(sans_fin),
                "termes_gardes": gardees,
            }
            if not appliquer:
                return bilan
            restant = list(a_creer)
            while restant:  # les parents d'abord
                prets = [t for t in restant if termes[t][1] not in restant]
                if not prets:
                    raise ErreurEdition("les termes de l'axe forment une boucle")
                for t in prets:
                    lib, _, definition = termes[t]
                    note = f"Repris du classement « {lib} » ({r[1]})." + (f"\n\n{definition}" if definition else "")
                    self.creer_modele(code_de(t), parent_de(t), note)
                    restant.remove(t)
            types = modeles._types(self.cx)
            par_code = {d["code"].casefold(): t for t, d in types.items()}
            for t, objets in deplacees.items():
                cible = par_code[code_de(t).casefold()]
                for o in objets:
                    avant = self._etat(o)
                    self.cx.execute("UPDATE objet SET type_id=? WHERE id=?", (cible, o))
                    self.cx.execute("DELETE FROM classement WHERE objet_id=? AND terme_id=?", (o, t))
                    self._historiser(o, "modification", avant, self._etat(o))
            return bilan
        return self._transaction(faire)

    def symetriser(self, code: str, appliquer: bool = False) -> dict:
        """Rend symétrique un type de lien rangé à sens unique alors qu'il vaut dans les deux sens
        (« Parallèles » : Paris ↔ Paris (26)) : le catalogue le déclare symétrique (plus de libellé inverse), et
        chaque paire de fiches n'a plus qu'un lien, rangé comme ``lier`` range un lien symétrique (du plus petit
        identifiant au plus grand). Les citations des liens en double passent sur le lien gardé ; une règle de
        modèle posée sur le sens entrant devient celle du lien (s'il n'y en a pas déjà une). Chaque fiche changée
        reçoit une ligne d'historique. Sans ``appliquer`` : seulement compter, rien n'est écrit."""
        def faire() -> dict:
            r = self.cx.execute("SELECT id, symetrique FROM type_relation WHERE code = ? COLLATE NOCASE",
                                (code,)).fetchone()
            if not r:
                raise ErreurEdition(f"type de lien inconnu : « {code} »")
            tr = r[0]
            garde: dict[tuple[str, str], int] = {}
            doublons, retournes = [], []
            for rid, src, cib in self.cx.execute(
                    "SELECT id, source_id, cible_id FROM relation WHERE type_relation_id=? "
                    "ORDER BY source_id > cible_id, id", (tr,)).fetchall():  # les liens déjà bien rangés d'abord
                cle = (min(src, cib), max(src, cib))
                if cle in garde:
                    doublons.append((rid, src, garde[cle]))
                else:
                    garde[cle] = rid
                    if src > cib:
                        retournes.append((rid, src, cib))
            fiches = {x[1] for x in doublons} | {x[1] for x in retournes} | {x[2] for x in retournes}
            types_regles = [x[0] for x in self.cx.execute(
                "SELECT DISTINCT type_id FROM regle_lien WHERE type_relation_id=? AND sens='entrant'", (tr,))]
            bilan = {"lien": code, "deja_symetrique": bool(r[1]), "doublons_retires": len(doublons),
                     "liens_retournes": len(retournes), "fiches": len(fiches), "modeles": len(types_regles)}
            if not appliquer:
                return bilan
            avant = {o: self._etat(o) for o in fiches | set(types_regles)}
            for rid, _, gardee in doublons:
                self.cx.execute("UPDATE citation SET cible_id=? WHERE cible_table='relation' AND cible_id=?",
                                (str(gardee), str(rid)))
                self.cx.execute("DELETE FROM relation WHERE id=?", (rid,))
            for rid, src, cib in retournes:
                self.cx.execute("UPDATE relation SET source_id=?, cible_id=? WHERE id=?", (cib, src, rid))
            self.cx.execute("UPDATE type_relation SET symetrique=1, libelle_inverse=NULL, sans_reciproque=0 "
                            "WHERE id=?", (tr,))
            for t in types_regles:  # un lien symétrique n'a qu'une règle, celle du sens « sortant »
                self.cx.execute("UPDATE OR IGNORE regle_lien SET sens='sortant' WHERE type_id=? AND "
                                "type_relation_id=? AND sens='entrant'", (t, tr))
                self.cx.execute("DELETE FROM regle_lien WHERE type_id=? AND type_relation_id=? AND sens='entrant'",
                                (t, tr))
            for t in [x[0] for x in self.cx.execute(  # de même pour les limites « au plus N »
                    "SELECT type_id FROM limite_propriete WHERE nature='lien' AND code=? AND sens='entrant'", (tr,))]:
                self.cx.execute("UPDATE OR IGNORE limite_propriete SET sens='sortant' WHERE type_id=? AND "
                                "nature='lien' AND code=? AND sens='entrant'", (t, tr))
                self.cx.execute("DELETE FROM limite_propriete WHERE type_id=? AND nature='lien' AND code=? "
                                "AND sens='entrant'", (t, tr))
            for o, etat in avant.items():
                apres = self._etat(o)
                if apres != etat:
                    self._historiser(o, "modification", etat, apres)
            return bilan
        return self._transaction(faire)

    def deduire_regles(self, appliquer: bool = False) -> dict[str, dict[str, str]]:
        """Règles de départ déduites des fiches (voir ``modeles.deduire``), posées si ``appliquer``."""
        proposees = modeles.deduire(self.cx)
        if appliquer:
            for type_code, regles in proposees.items():
                self.regler_liens(type_code, regles)
        return proposees

    def recalculer(self) -> int:
        """Recalcule tous les liens calculés de la base (après avoir déclaré un nouveau calcul, par exemple).
        Renvoie le nombre de fiches changées."""
        def faire() -> int:
            a_refaire: dict[str, set[str]] = {}
            for calcule, chemin in calculs.chemins(self.cx).items():
                a_refaire[calcule] = {r[0] for r in self.cx.execute(
                    "SELECT source_id FROM relation WHERE type_relation_id IN (?,?)", (chemin[0], calcule))}
            return self._recalculer(a_refaire)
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



def _nombre(texte: str) -> float | None:
    t = texte.strip().replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return float(t) if re.fullmatch(r"-?\d+(\.\d+)?", t) else None
    except ValueError:
        return None
