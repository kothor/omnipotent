"""Organisation de la base : axes de classement tirés de l'arbre des concepts, rôles temporels,
libellés et calculs des liens.

À l'import, les catégories Notion arrivent toutes sur un seul axe (« Catégories (Notion) »). Or chaque
catégorie est un concept, rangé sous un concept racine (« Univers », « Champ politique »,
« Organisation perso »…). Ici, chaque catégorie passe sur l'axe de sa racine : la racine donne l'axe,
la règle n'a rien de propre à un concept. La configuration (CONFIG de l'importeur) peut seulement
regrouper plusieurs racines sur un même axe (« Champ politique », « Champ militaire »… → « Champ »)
et nommer l'axe.

Les identifiants des termes ne changent pas : les fichiers des fiches ne bougent pas, seul le
catalogue des termes change.
"""

import json
import re
import sqlite3
import unicodedata

AXE_IMPORT = "axe:categories-notion"
AXE_UNIVERS = "univers"  # axe central de l'application : sélecteur, en-tête des fiches


def _code(texte: str) -> str:
    sans = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", sans.lower()).strip("-") or "axe"


def ranger_categories(cx: sqlite3.Connection, regroupements: dict[str, list[str]],
                      lien_parent: str | None = None) -> dict[str, int]:
    """Range chaque terme de l'axe d'import sur l'axe de son concept racine.

    La racine se trouve en remontant les liens « parent » des concepts (``lien_parent``, code du type
    de lien), ou à défaut les parents des termes. Chaque terme reçoit aussi pour parent le terme de
    son plus proche ancêtre classant (pour filtrer « Univers réels » avec ses sous-univers).
    ``regroupements`` : {"code|Libellé de l'axe": [racines…]} ; une racine absente forme son propre axe.
    Renvoie le nombre de termes rangés par axe (vide si tout était déjà rangé).
    """
    vers_axe: dict[str, tuple[str, str]] = {}
    for cle, racines in regroupements.items():
        code, libelle = cle.split("|", 1)
        for r in racines:
            vers_axe[r] = (code, libelle)
    parent_objet: dict[str, str] = {}
    if lien_parent:
        for s_, c in cx.execute("SELECT r.source_id, r.cible_id FROM relation r JOIN type_relation t "
                                "ON t.id = r.type_relation_id WHERE t.code=? ORDER BY r.id", (lien_parent,)):
            parent_objet.setdefault(s_, c)
    terme_de_objet = {r[0]: r[1] for r in cx.execute("SELECT objet_id, id FROM terme WHERE objet_id IS NOT NULL")}
    termes = cx.execute("SELECT id, libelle, parent_id, objet_id FROM terme WHERE axe_id=?", (AXE_IMPORT,)).fetchall()
    parents_terme = dict(cx.execute("SELECT id, parent_id FROM terme").fetchall())
    libelles = dict(cx.execute("SELECT id, libelle FROM terme").fetchall())
    comptes: dict[str, int] = {}
    for t, libelle, parent_t, objet in termes:
        if objet is not None and objet in parent_objet or objet in terme_de_objet and not parent_t:
            chaine, vus = [objet], {objet}
            while parent_objet.get(chaine[-1]) and parent_objet[chaine[-1]] not in vus:
                chaine.append(parent_objet[chaine[-1]])
                vus.add(chaine[-1])
            nom_racine = cx.execute("SELECT texte FROM nom WHERE objet_id=? ORDER BY sorte != 'principal' LIMIT 1",
                                    (chaine[-1],)).fetchone()
            nom_racine = nom_racine[0] if nom_racine else libelle
            ancetre = next((terme_de_objet[x] for x in chaine[1:] if x in terme_de_objet), None)
        else:
            racine, vus = t, {t}
            while parents_terme.get(racine) and parents_terme[racine] not in vus:
                racine = parents_terme[racine]
                vus.add(racine)
            nom_racine, ancetre = libelles[racine], parent_t
        code, libelle_axe = vers_axe.get(nom_racine, (_code(nom_racine), nom_racine))
        axe = f"axe:{code}"
        cx.execute("INSERT OR IGNORE INTO axe (id, code, libelle) VALUES (?,?,?)", (axe, code, libelle_axe))
        cx.execute("UPDATE terme SET axe_id=?, parent_id=? WHERE id=?", (axe, ancetre, t))
        comptes[code] = comptes.get(code, 0) + 1
    if termes and not cx.execute("SELECT 1 FROM terme WHERE axe_id=?", (AXE_IMPORT,)).fetchone():
        cx.execute("DELETE FROM axe_type WHERE axe_id=?", (AXE_IMPORT,))
        cx.execute("DELETE FROM axe WHERE id=?", (AXE_IMPORT,))
    # un parent doit être sur le même axe (sinon il ne sert pas au filtrage)
    cx.execute("UPDATE terme SET parent_id = NULL WHERE parent_id IS NOT NULL AND axe_id != "
               "(SELECT p.axe_id FROM terme p WHERE p.id = terme.parent_id)")
    return comptes


def poser_roles(cx: sqlite3.Connection, roles: dict[str, str]) -> int:
    """Rôle temporel de types de lien ({code du type de lien: debut|fin|lieu-debut|lieu-fin})."""
    n = 0
    for code, role in roles.items():
        n += cx.execute("UPDATE type_relation SET role_temps=? WHERE code=? AND role_temps IS NOT ?",
                        (role, code, role)).rowcount
    return n


def poser_libelles(cx: sqlite3.Connection, libelles: dict[str, list]) -> int:
    """Libellés des types de lien ({code: [libellé, libellé inverse]}, None : inchangé).

    Un lien symétrique (« Parallèles ») n'a pas de libellé inverse : il se lit pareil dans les deux sens."""
    n = 0
    for code, (libelle, inverse) in libelles.items():
        if libelle is not None:
            n += cx.execute("UPDATE type_relation SET libelle=? WHERE code=? AND libelle IS NOT ?",
                            (libelle, code, libelle)).rowcount
        if inverse is not None:
            n += cx.execute("UPDATE type_relation SET libelle_inverse=? WHERE code=? AND NOT symetrique "
                            "AND libelle_inverse IS NOT ?",
                            (inverse, code, inverse)).rowcount
    return n


def poser_calculs(cx: sqlite3.Connection, calculs: dict[str, list[str]]) -> int:
    """Liens calculés ({code du lien: [codes des liens à suivre, dans l'ordre]}, voir omnipotent/calculs.py)."""
    n = 0
    for code, chemin in calculs.items():
        texte = json.dumps(chemin, ensure_ascii=False)
        n += cx.execute("UPDATE type_relation SET calcul=? WHERE code=? AND calcul IS NOT ?",
                        (texte, code, texte)).rowcount
    return n


def poser_sans_reciproque(cx: sqlite3.Connection, codes: list[str]) -> int:
    """Liens à sens unique strict (codes des types de lien) : le lien inverse entre les deux mêmes fiches est
    refusé à la saisie (voir ``Edition.lier``) et listé par ``python -m omnipotent reciproques``. Un tel lien
    n'est donc pas symétrique (à poser avant les libellés : seul un lien orienté a un libellé inverse)."""
    return sum(cx.execute("UPDATE type_relation SET sans_reciproque=1, symetrique=0 WHERE code=? "
                          "AND (NOT sans_reciproque OR symetrique)", (code,)).rowcount for code in codes)


def poser_encarts(cx: sqlite3.Connection, encarts: dict[str, list]) -> int:
    """Encart de départ de chaque type ({code du type: [entrées…]}), rangé dans le catalogue des types, posé
    seulement là où il n'y en a pas encore : ensuite, l'encart se règle dans l'écran des modèles (colonne
    « Dans l'encart ») et ce réglage n'est plus écrasé."""
    from omnipotent import modeles
    n = 0
    for code, entrees in encarts.items():
        texte = json.dumps(entrees, ensure_ascii=False)
        pose = cx.execute("UPDATE type SET encart=? WHERE code=? AND encart IS NULL", (texte, code)).rowcount
        n += pose
        calculs = cx.execute("SELECT 1 FROM sqlite_master WHERE name = 'propriete_calculee'").fetchone()
        for e in entrees if pose and calculs else []:  # une ligne calculée vient avec sa propriété calculée (PR 8)
            if e.get("sorte") in modeles.LIGNES_CALCULEES:
                cx.execute("INSERT OR IGNORE INTO propriete_calculee (type_id, calcul, libelle) SELECT objet_id, ?, ? "
                           "FROM type WHERE code = ?", (e["sorte"], e.get("libelle") or e["sorte"], code))
    return n


def poser_pastilles(cx: sqlite3.Connection, pastilles: dict[str, str]) -> int:
    """Pastille des univers ({libellé: pastille}), posée seulement là où il n'y en a pas encore."""
    return sum(cx.execute("UPDATE terme SET pastille=? WHERE libelle=? AND pastille IS NULL AND axe_id IN "
                          "(SELECT id FROM axe WHERE code=?)", (p, libelle, AXE_UNIVERS)).rowcount
               for libelle, p in pastilles.items())


def organiser(cx: sqlite3.Connection, config: dict, transaction: bool = True) -> dict:
    """Applique toute l'organisation (import, ou base existante par ``python -m omnipotent organiser``)."""
    if transaction:
        cx.execute("BEGIN")
    try:
        resultat = {"axes": ranger_categories(cx, config.get("axes_categories", {}), config.get("lien_parent_concepts")),
                    "roles": poser_roles(cx, config.get("roles_temps", {})),
                    "sans_reciproque": poser_sans_reciproque(cx, config.get("liens_sans_reciproque", [])),
                    "libelles": poser_libelles(cx, config.get("libelles_liens", {})),
                    "calculs": poser_calculs(cx, config.get("liens_calcules", {})),
                    "encarts": poser_encarts(cx, config.get("encarts", {})),
                    "pastilles": poser_pastilles(cx, config.get("pastilles_univers", {}))}
    except BaseException:
        if transaction:
            cx.execute("ROLLBACK")
        raise
    if transaction:
        cx.execute("COMMIT")
    return resultat


def descendants(cx: sqlite3.Connection, terme_id: str) -> list[str]:
    """Le terme et tous ses sous-termes (Univers réels → Thanarchy → Divergence : Thanarchy…)."""
    return [r[0] for r in cx.execute(
        "WITH RECURSIVE d(id) AS (SELECT ? UNION SELECT t.id FROM terme t JOIN d ON t.parent_id = d.id) "
        "SELECT id FROM d", (terme_id,))]
