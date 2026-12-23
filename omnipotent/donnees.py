"""Stockage des données en fichiers texte, pour la synchronisation PC / cloud par git.

La base SQLite n'est qu'un cache : elle se reconstruit à partir des fichiers. Disposition :

- ``objets/<2 caractères>/<id>.json`` : un fichier par objet, avec tout ce qui lui appartient
  (noms, note, valeurs, classements, relations sortantes, perceptions portées, citations…) ;
- ``catalogues/<table>.jsonl`` : types, champs, axes, termes, types de relations… une ligne par entrée ;
  et son historique (un élément par changement, sans numéro de ligne) ;
- ``historique/autres.jsonl`` : l'historique qui ne se rattache à aucun objet existant ;
- ``propositions/propositions.jsonl``.

Fins de ligne toujours « \\n », y compris sous Windows : les fichiers sont identiques sur le PC et dans le cloud.
Un fichier par objet, historique compris, limite les conflits git : seuls deux changements sur la même fiche,
aux deux endroits à la fois, se gênent. Les fichiers sont écrits de façon déterministe
(clés triées, ordre stable) pour que git ne voie que les vrais changements.
"""

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

from omnipotent.base import ouvrir

CATALOGUES = ["type", "champ", "axe", "terme", "synonyme", "axe_type", "type_relation", "type_relation_admis",
              "regle_lien", "regle_propriete", "limite_propriete", "tag_modele", "tag_regle",
              "cible_lien", "propriete_calculee", "certitude"]

# tables rattachées à un objet : (table, colonne qui désigne l'objet propriétaire)
ENFANTS = [
    ("nom", "objet_id"), ("note", "objet_id"), ("valeur", "objet_id"), ("classement", "objet_id"),
    ("piece_jointe", "objet_id"), ("ligne_temporelle", "objet_id"), ("appartenance_ligne", "objet_id"),
    ("relation", "source_id"), ("perception", "porteur_id"), ("application_article", "article_id"),
    ("verdict", "objet_id"),
]
# sous-listes d'une ligne enfant : (table enfant, table de la sous-liste, colonne de jointure)
SOUS_LISTES = [("relation", "relation_qualificatif", "relation_id"),
               ("perception", "perception_qualificatif", "perception_id")]
# propriétés qui peuvent porter des citations (en plus de la fiche entière)
TABLES_CITEES = ("relation", "valeur")
CLES_ENTIERES = {"nom", "valeur", "classement", "piece_jointe", "relation", "perception", "verdict"}


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _lignes(cx: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in cx.execute(sql, params)]


Progres = Callable[[str, int, int], None]  # (étape, fait, total) : pour afficher l'avancement


def _rien(_etape: str, _fait: int, _total: int) -> None:
    pass


def _ecrire_si_change(chemin: Path, texte: str) -> bool:
    """N'écrit que si le contenu change : sous Windows, écrire des dizaines de milliers de fichiers
    identiques coûte cher (antivirus) et ne sert à rien."""
    try:
        if chemin.read_text(encoding="utf-8") == texte:
            return False
    except (FileNotFoundError, UnicodeDecodeError):
        pass
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8", newline="\n")
    return True


def chemin_objet(dossier: Path, ident: str) -> Path:
    return dossier / "objets" / _prefixe(ident) / f"{_nom_fichier(ident)}.json"


def ecrire(cx: sqlite3.Connection, dossier: str | Path, seulement: set[str] | None = None,
           progres: Progres = _rien) -> int:
    """Écrit la base en fichiers texte dans ``dossier``. Renvoie le nombre de fichiers d'objets réécrits.

    Sans ``seulement`` : toute la base (les fichiers d'objets disparus sont effacés). Avec ``seulement`` :
    uniquement ces objets (et leur fichier est effacé s'ils n'existent plus) ; les catalogues, l'historique
    sans objet et les propositions, petits, sont toujours réécrits."""
    dossier = Path(dossier)
    for sous in ("objets", "catalogues", "historique", "propositions"):
        (dossier / sous).mkdir(parents=True, exist_ok=True)

    for table in CATALOGUES:
        cols = [r[1] for r in cx.execute(f"PRAGMA table_info({table})")]
        if not cols:  # table pas encore créée (base d'une version plus ancienne) : rien à écrire
            continue
        lignes = _lignes(cx, f"SELECT * FROM {table} ORDER BY {', '.join(cols)}")
        _ecrire_si_change(dossier / "catalogues" / f"{table}.jsonl", "".join(_json(x) + "\n" for x in lignes))

    if seulement is None:
        filtre = ""
    else:
        _temporaire(cx, "_a_ecrire", seulement)
        filtre = " IN (SELECT id FROM _a_ecrire)"

    def ou(colonne: str, et: str = "") -> str:
        conditions = [c for c in (f"{colonne}{filtre}" if filtre else "", et) if c]
        return (" WHERE " + " AND ".join(conditions)) if conditions else ""

    # préchargement des enfants, groupés par propriétaire
    enfants: dict[str, dict[str, list]] = {}
    for table, cle in ENFANTS:
        cols = [r[1] for r in cx.execute(f"PRAGMA table_info({table})")]
        ordre = ", ".join(c for c in cols if c != "id") or cle
        for ligne in _lignes(cx, f"SELECT * FROM {table}{ou(cle)} ORDER BY {cle}, {ordre}"):
            proprietaire = ligne.pop(cle)
            ident = ligne.pop("id", None) if table in CLES_ENTIERES else None
            for parent, sous_table, jointure in SOUS_LISTES:
                if parent == table:
                    ligne[sous_table] = sorted(r[0] for r in cx.execute(
                        f"SELECT terme_id FROM {sous_table} WHERE {jointure}=?", (ident,)))
            if table in TABLES_CITEES:  # citations d'une propriété (lien, valeur) : rangées avec elle
                cites = _citations(cx, table, ident)
                if cites or table == "relation":  # une valeur sans citation : fichier inchangé
                    ligne["citations"] = cites
            enfants.setdefault(proprietaire, {}).setdefault(table, []).append(ligne)
    citations: dict[str, list] = {}
    condition = ou("cible_id", "cible_table='objet'")
    for ligne in _lignes(cx, f"SELECT * FROM citation{condition} "
                             "ORDER BY cible_id, rang IS NULL, rang, source_id, localisation, extrait"):
        ligne.pop("id")
        ligne.pop("cible_table")
        _sans_colonnes_vides(ligne)
        citations.setdefault(ligne.pop("cible_id"), []).append(ligne)

    # historique : rangé avec son objet, sans le numéro de ligne (propre à chaque base), pour que deux
    # postes qui changent des fiches différentes ne touchent pas le même fichier
    historiques: dict[str, list] = {}
    for ligne in _lignes(cx, f"SELECT * FROM historique{ou('ligne_id')} ORDER BY id"):
        ligne.pop("id")
        historiques.setdefault(ligne["ligne_id"], []).append(ligne)
    objets = _lignes(cx, f"SELECT * FROM objet{ou('id')} ORDER BY id")
    ecrits, presents = 0, set()
    for i, objet in enumerate(objets):
        contenu = {"objet": objet, **enfants.get(objet["id"], {})}
        if objet["id"] in citations:
            contenu["citation"] = citations[objet["id"]]
        if objet["id"] in historiques:
            contenu["historique"] = historiques[objet["id"]]
        chemin = chemin_objet(dossier, objet["id"])
        presents.add(chemin)
        ecrits += _ecrire_si_change(chemin, json.dumps(contenu, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
        if i % 2000 == 0:
            progres("Écriture des fiches", i, len(objets))
    progres("Écriture des fiches", len(objets), len(objets))
    if seulement is None:
        (dossier / "historique" / "historique.jsonl").unlink(missing_ok=True)  # ancien format, converti
        for chemin in (dossier / "objets").rglob("*.json"):
            if chemin not in presents:
                chemin.unlink()
    else:
        for ident in seulement:
            chemin = chemin_objet(dossier, ident)
            if chemin not in presents and chemin.exists():
                chemin.unlink()

    autres = _lignes(cx, "SELECT * FROM historique WHERE ligne_id NOT IN (SELECT id FROM objet) ORDER BY id")
    for ligne in autres:
        ligne.pop("id")
    _ecrire_si_change(dossier / "historique" / "autres.jsonl", "".join(_json(x) + "\n" for x in autres))
    lignes = _lignes(cx, "SELECT * FROM proposition ORDER BY id")
    _ecrire_si_change(dossier / "propositions" / "propositions.jsonl", "".join(_json(x) + "\n" for x in lignes))
    changements = _lignes(cx, "SELECT * FROM proposition_changement ORDER BY id")
    _ecrire_si_change(dossier / "propositions" / "changements.jsonl",
                      "".join(_json(x) + "\n" for x in changements))
    return ecrits


def _citations(cx, table: str, ident) -> list:
    lignes = _lignes(cx, "SELECT * FROM citation WHERE cible_table=? AND cible_id=? "
                         "ORDER BY rang IS NULL, rang, source_id, localisation, extrait", (table, str(ident)))
    for ligne in lignes:
        for cle in ("id", "cible_table", "cible_id"):
            ligne.pop(cle)
        _sans_colonnes_vides(ligne)
    return lignes


# colonnes de citation ajoutées après coup : écrites seulement si remplies (les fichiers des autres fiches ne
# changent pas)
COLONNES_TARDIVES = ("valeur",)


def _sans_colonnes_vides(ligne: dict) -> None:
    for cle in COLONNES_TARDIVES:
        if ligne.get(cle) is None:
            ligne.pop(cle, None)


def _nom_fichier(ident: str) -> str:
    return ident.replace(":", "_").replace("/", "_")


def _prefixe(ident: str) -> str:
    base = ident.split(":", 1)[-1]
    return (base[:2] or "__").replace("/", "_")


def _inserer(cx, table: str, ligne: dict):
    cols = list(ligne)
    cur = cx.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     [ligne[c] for c in cols])
    return cur.lastrowid


def _inserer_enfants(cx, contenu: dict) -> list:
    """Insère tout ce qui appartient à un objet (déjà créé). Renvoie ses entrées d'historique, à insérer
    ensuite dans l'ordre chronologique : (date, ancien numéro, objet, rang, ligne)."""
    cles = dict(ENFANTS)
    contenu = dict(contenu)
    objet = contenu.pop("objet")
    entrees = [(ligne["le"], 0, ligne["ligne_id"], rang, ligne)
               for rang, ligne in enumerate(contenu.pop("historique", []))]
    for ligne in contenu.pop("citation", []):
        _inserer(cx, "citation", {**ligne, "cible_table": "objet", "cible_id": objet["id"]})
    for table, lignes in contenu.items():
        for ligne in lignes:
            ligne = dict(ligne)
            sous = {s: ligne.pop(s, []) for p, s, _ in SOUS_LISTES if p == table}
            cites = ligne.pop("citations", []) if table in TABLES_CITEES else []
            ident = _inserer(cx, table, {**ligne, cles[table]: objet["id"]})
            for p, s, jointure in SOUS_LISTES:
                if p == table:
                    for terme in sous[s]:
                        _inserer(cx, s, {jointure: ident, "terme_id": terme})
            for c in cites:
                _inserer(cx, "citation", {**c, "cible_table": table, "cible_id": str(ident)})
    return entrees


def _indexer(cx, ids: list[str] | None = None) -> None:
    """(Ré)indexe la recherche plein texte, pour tous les objets ou ceux-ci."""
    sql = ("INSERT INTO recherche (objet_id, noms, note) "
           "SELECT o.id, (SELECT group_concat(texte, ' ') FROM nom WHERE objet_id=o.id), "
           "coalesce((SELECT markdown FROM note WHERE objet_id=o.id), '') FROM objet o")
    if ids is None:
        cx.execute(sql)
        return
    _temporaire(cx, "_a_indexer", ids)
    _retirer_de_l_index(cx, "_a_indexer")
    cx.execute(sql + " WHERE o.id IN (SELECT id FROM _a_indexer)")


def _temporaire(cx, nom: str, ids) -> None:
    cx.execute(f"CREATE TEMP TABLE IF NOT EXISTS {nom} (id TEXT PRIMARY KEY)")
    cx.execute(f"DELETE FROM {nom}")
    cx.executemany(f"INSERT OR IGNORE INTO {nom} VALUES (?)", [(i,) for i in ids])


def _retirer_de_l_index(cx, table: str) -> None:
    # objet_id n'est pas indexé dans la table de recherche : un seul parcours, puis suppression par rowid
    rowids = [r[0] for r in cx.execute(f"SELECT rowid FROM recherche WHERE objet_id IN (SELECT id FROM {table})")]
    cx.executemany("DELETE FROM recherche WHERE rowid=?", [(r,) for r in rowids])


def lire(dossier: str | Path, base: str | Path = ":memory:", progres: Progres = _rien) -> sqlite3.Connection:
    """Reconstruit toute une base SQLite à partir des fichiers texte.

    Une base existante n'est jamais effacée : la nouvelle est construite à côté, puis recopiée dedans
    (copie page à page de SQLite). Sous Windows, effacer le fichier est impossible tant que l'interface
    le garde ouvert ; et ainsi, ce qui l'a ouvert voit tout de suite la base reconstruite.
    """
    if str(base) != ":memory:" and Path(base).exists():
        base = Path(base)
        temporaire = base.with_name(base.name + ".reconstruction")
        for f in (temporaire, temporaire.with_name(temporaire.name + "-journal")):
            f.unlink(missing_ok=True)
        nouvelle = lire(dossier, temporaire, progres)
        progres("Remplacement de la base", 0, 1)
        cible = sqlite3.connect(base, timeout=60)
        try:
            nouvelle.backup(cible)
        finally:
            cible.close()
            nouvelle.close()
        temporaire.unlink(missing_ok=True)
        return ouvrir(base)
    dossier = Path(dossier)
    cx = ouvrir(base)
    cx.execute("BEGIN")
    cx.execute("PRAGMA defer_foreign_keys = ON")
    for table in CATALOGUES:
        chemin = dossier / "catalogues" / f"{table}.jsonl"
        for ligne in chemin.read_text(encoding="utf-8").splitlines() if chemin.exists() else []:
            _inserer(cx, table, json.loads(ligne))
    fichiers = sorted((dossier / "objets").rglob("*.json"))
    contenus = []
    for i, c in enumerate(fichiers):
        contenus.append(json.loads(c.read_text(encoding="utf-8")))
        if i % 2000 == 0:
            progres("Lecture des fiches", i, len(fichiers))
    # 1er passage : tous les objets, pour qu'aucun lien ne pointe vers un objet pas encore créé
    # (sinon SQLite revérifie les clés étrangères en attente à chaque insertion : très lent)
    for contenu in contenus:
        _inserer(cx, "objet", contenu["objet"])
    # 2e passage : tout ce qui appartient à chaque objet
    entrees = []  # historique, inséré à la fin dans l'ordre chronologique
    for i, contenu in enumerate(contenus):
        entrees += _inserer_enfants(cx, contenu)
        if i % 2000 == 0:
            progres("Construction de la base", i, len(contenus))
    progres("Construction de la base", len(contenus), len(contenus))
    chemin = dossier / "propositions" / "propositions.jsonl"
    for ligne in chemin.read_text(encoding="utf-8").splitlines() if chemin.exists() else []:
        _inserer(cx, "proposition", json.loads(ligne))
    # ordre stable : date, puis ancien numéro (ancien fichier unique historique.jsonl, encore lu), objet, rang
    for fichier in ("autres.jsonl", "historique.jsonl"):
        chemin = dossier / "historique" / fichier
        for rang, texte in enumerate(chemin.read_text(encoding="utf-8").splitlines() if chemin.exists() else []):
            ligne = json.loads(texte)
            ancien_id = ligne.pop("id", None)
            entrees.append((ligne["le"], ancien_id or 0, ligne["ligne_id"], rang, ligne))
    for *_, ligne in sorted(entrees, key=lambda e: e[:4]):
        _inserer(cx, "historique", ligne)
    chemin = dossier / "propositions" / "changements.jsonl"
    for ligne in chemin.read_text(encoding="utf-8").splitlines() if chemin.exists() else []:
        _inserer(cx, "proposition_changement", json.loads(ligne))
    progres("Index de recherche", 0, 1)
    _indexer(cx)
    cx.execute("COMMIT")
    return cx


def _vider_objets(cx, table: str) -> None:
    """Retire tout ce qui appartient aux objets listés dans la table temporaire ``table`` (pas les objets
    eux-mêmes : les liens des autres objets vers eux restent)."""
    cx.execute("DELETE FROM citation WHERE cible_table='relation' AND cible_id IN "
               f"(SELECT CAST(id AS TEXT) FROM relation WHERE source_id IN (SELECT id FROM {table}))")
    cx.execute("DELETE FROM citation WHERE cible_table='valeur' AND cible_id IN "
               f"(SELECT CAST(id AS TEXT) FROM valeur WHERE objet_id IN (SELECT id FROM {table}))")
    cx.execute(f"DELETE FROM citation WHERE cible_table='objet' AND cible_id IN (SELECT id FROM {table})")
    cx.execute(f"DELETE FROM historique WHERE ligne_id IN (SELECT id FROM {table})")
    for enfant, cle in ENFANTS:
        cx.execute(f"DELETE FROM {enfant} WHERE {cle} IN (SELECT id FROM {table})")


def _mettre_a_jour_catalogue(cx: sqlite3.Connection, dossier: Path, table: str) -> None:
    """Remet une table de catalogue d'accord avec son fichier : lignes changées, ajoutées, retirées."""
    chemin = dossier / "catalogues" / f"{table}.jsonl"
    lignes = [json.loads(x) for x in chemin.read_text(encoding="utf-8").splitlines()] if chemin.exists() else []
    cles = [r[1] for r in sorted(cx.execute(f"PRAGMA table_info({table})"), key=lambda r: r[5]) if r[5]]
    if not cles:  # pas de clé : on remplace tout (petite table)
        cx.execute(f"DELETE FROM {table}")
        for ligne in lignes:
            _inserer(cx, table, ligne)
        return
    gardees = set()
    for ligne in lignes:
        cle = tuple(ligne[c] for c in cles)
        gardees.add(cle)
        ou = " AND ".join(f"{c}=?" for c in cles)
        if cx.execute(f"SELECT 1 FROM {table} WHERE {ou}", cle).fetchone():
            cols = [c for c in ligne if c not in cles]
            if cols:
                cx.execute(f"UPDATE {table} SET {', '.join(f'{c}=?' for c in cols)} WHERE {ou}",
                           [ligne[c] for c in cols] + list(cle))
        else:
            _inserer(cx, table, ligne)
    for cle in [tuple(r) for r in cx.execute(f"SELECT {', '.join(cles)} FROM {table}")]:
        if cle not in gardees:
            cx.execute(f"DELETE FROM {table} WHERE {' AND '.join(f'{c}=?' for c in cles)}", cle)


def mettre_a_jour(cx: sqlite3.Connection, dossier: str | Path, modifies: list[str], supprimes: list[str],
                  progres: Progres = _rien, catalogues: list[str] = ()) -> None:
    """Met à jour la base à partir de quelques fichiers d'objets seulement (chemins relatifs au dossier,
    tels que git les donne) : ceux qui ont été ajoutés ou modifiés, et ceux qui ont été effacés.

    Bien plus rapide que de tout relire quand peu de fiches ont changé. ``catalogues`` : tables de
    catalogue dont le fichier a changé (types, champs, axes, termes…), remises d'accord ligne à ligne.
    Tout se fait dans une seule transaction : en cas d'incohérence, rien n'est changé et l'erreur
    remonte (il faut alors tout relire)."""
    dossier = Path(dossier)
    total = len(modifies) + len(supprimes)
    cx.execute("BEGIN")
    try:
        if catalogues:
            cx.execute("PRAGMA defer_foreign_keys = ON")  # vérifiées à la fin, quand tout est d'accord
            progres("Mise à jour des catalogues", 0, len(catalogues))
            for table in [t for t in CATALOGUES if t in catalogues]:  # ordre des dépendances
                _mettre_a_jour_catalogue(cx, dossier, table)
        contenus = [json.loads((dossier / m).read_text(encoding="utf-8")) for m in modifies]
        for contenu in contenus:  # d'abord les objets, nouveaux ou non, pour que les liens trouvent leur cible
            objet = contenu["objet"]
            if cx.execute("SELECT 1 FROM objet WHERE id=?", (objet["id"],)).fetchone():
                cols = [c for c in objet if c != "id"]
                cx.execute(f"UPDATE objet SET {', '.join(f'{c}=?' for c in cols)} WHERE id=?",
                           [objet[c] for c in cols] + [objet["id"]])
            else:
                _inserer(cx, "objet", objet)
        _temporaire(cx, "_a_vider", [c["objet"]["id"] for c in contenus])
        _vider_objets(cx, "_a_vider")
        entrees = []
        for i, contenu in enumerate(contenus):
            entrees += _inserer_enfants(cx, contenu)
            if i % 200 == 0:
                progres("Mise à jour des fiches", i, total)
        for *_, ligne in sorted(entrees, key=lambda e: e[:4]):
            _inserer(cx, "historique", ligne)
        if supprimes:
            noms = {Path(s).stem for s in supprimes}
            _temporaire(cx, "_a_vider", [r[0] for r in cx.execute("SELECT id FROM objet")
                                         if _nom_fichier(r[0]) in noms])
            _vider_objets(cx, "_a_vider")
            _retirer_de_l_index(cx, "_a_vider")
            cx.execute("DELETE FROM objet WHERE id IN (SELECT id FROM _a_vider)")
        _indexer(cx, [c["objet"]["id"] for c in contenus])
        progres("Mise à jour des fiches", total, total)
        cx.execute("COMMIT")
    except BaseException:
        cx.execute("ROLLBACK")
        raise
