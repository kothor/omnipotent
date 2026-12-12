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
import shutil
import sqlite3
from pathlib import Path

from omnipotent.base import ouvrir

CATALOGUES = ["type", "champ", "axe", "terme", "synonyme", "axe_type", "type_relation", "type_relation_admis"]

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
CLES_ENTIERES = {"nom", "valeur", "classement", "piece_jointe", "relation", "perception", "verdict"}


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _lignes(cx: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in cx.execute(sql, params)]


def ecrire(cx: sqlite3.Connection, dossier: str | Path) -> int:
    """Écrit toute la base en fichiers texte dans ``dossier`` (remplace ce qui y est)."""
    dossier = Path(dossier)
    for sous in ("objets", "catalogues", "historique", "propositions"):
        if (dossier / sous).exists():
            shutil.rmtree(dossier / sous)
        (dossier / sous).mkdir(parents=True)

    for table in CATALOGUES:
        cols = [r[1] for r in cx.execute(f"PRAGMA table_info({table})")]
        lignes = _lignes(cx, f"SELECT * FROM {table} ORDER BY {', '.join(cols)}")
        (dossier / "catalogues" / f"{table}.jsonl").write_text(
            "".join(_json(ligne) + "\n" for ligne in lignes), encoding="utf-8", newline="\n")

    # préchargement des enfants, groupés par propriétaire
    enfants: dict[str, dict[str, list]] = {}
    for table, cle in ENFANTS:
        cols = [r[1] for r in cx.execute(f"PRAGMA table_info({table})")]
        ordre = ", ".join(c for c in cols if c != "id") or cle
        for ligne in _lignes(cx, f"SELECT * FROM {table} ORDER BY {cle}, {ordre}"):
            proprietaire = ligne.pop(cle)
            ident = ligne.pop("id", None) if table in CLES_ENTIERES else None
            for parent, sous_table, jointure in SOUS_LISTES:
                if parent == table:
                    ligne[sous_table] = sorted(r[0] for r in cx.execute(
                        f"SELECT terme_id FROM {sous_table} WHERE {jointure}=?", (ident,)))
            if table == "relation":
                ligne["citations"] = _citations(cx, "relation", ident)
            enfants.setdefault(proprietaire, {}).setdefault(table, []).append(ligne)
    citations: dict[str, list] = {}
    for ligne in _lignes(cx, "SELECT * FROM citation WHERE cible_table='objet' "
                             "ORDER BY cible_id, rang IS NULL, rang, source_id, localisation, extrait"):
        ligne.pop("id")
        ligne.pop("cible_table")
        citations.setdefault(ligne.pop("cible_id"), []).append(ligne)

    # historique : rangé avec son objet, sans le numéro de ligne (propre à chaque base), pour que deux
    # postes qui changent des fiches différentes ne touchent pas le même fichier
    historiques: dict[str, list] = {}
    for ligne in _lignes(cx, "SELECT * FROM historique ORDER BY id"):
        ligne.pop("id")
        historiques.setdefault(ligne["ligne_id"], []).append(ligne)
    n = 0
    for objet in _lignes(cx, "SELECT * FROM objet ORDER BY id"):
        contenu = {"objet": objet, **enfants.get(objet["id"], {})}
        if objet["id"] in citations:
            contenu["citation"] = citations[objet["id"]]
        if objet["id"] in historiques:
            contenu["historique"] = historiques.pop(objet["id"])
        chemin = dossier / "objets" / _prefixe(objet["id"]) / f"{_nom_fichier(objet['id'])}.json"
        chemin.parent.mkdir(exist_ok=True)
        chemin.write_text(json.dumps(contenu, ensure_ascii=False, sort_keys=True, indent=1) + "\n",
                          encoding="utf-8", newline="\n")
        n += 1

    autres = [ligne for lignes in historiques.values() for ligne in lignes]
    (dossier / "historique" / "autres.jsonl").write_text(
        "".join(_json(x) + "\n" for x in autres), encoding="utf-8", newline="\n")
    lignes = _lignes(cx, "SELECT * FROM proposition ORDER BY id")
    (dossier / "propositions" / "propositions.jsonl").write_text(
        "".join(_json(x) + "\n" for x in lignes), encoding="utf-8", newline="\n")
    changements = _lignes(cx, "SELECT * FROM proposition_changement ORDER BY id")
    (dossier / "propositions" / "changements.jsonl").write_text(
        "".join(_json(x) + "\n" for x in changements), encoding="utf-8", newline="\n")
    return n


def _citations(cx, table: str, ident) -> list:
    lignes = _lignes(cx, "SELECT * FROM citation WHERE cible_table=? AND cible_id=? "
                         "ORDER BY rang IS NULL, rang, source_id, localisation, extrait", (table, str(ident)))
    for ligne in lignes:
        for cle in ("id", "cible_table", "cible_id"):
            ligne.pop(cle)
    return lignes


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


def lire(dossier: str | Path, base: str | Path = ":memory:") -> sqlite3.Connection:
    """Reconstruit une base SQLite à partir des fichiers texte."""
    dossier = Path(dossier)
    if str(base) != ":memory:" and Path(base).exists():
        Path(base).unlink()
    cx = ouvrir(base)
    cx.execute("BEGIN")
    cx.execute("PRAGMA defer_foreign_keys = ON")
    for table in CATALOGUES:
        chemin = dossier / "catalogues" / f"{table}.jsonl"
        for ligne in chemin.read_text(encoding="utf-8").splitlines() if chemin.exists() else []:
            _inserer(cx, table, json.loads(ligne))
    cles = dict(ENFANTS)
    contenus = [json.loads(c.read_text(encoding="utf-8")) for c in sorted((dossier / "objets").rglob("*.json"))]
    # 1er passage : tous les objets, pour qu'aucun lien ne pointe vers un objet pas encore créé
    # (sinon SQLite revérifie les clés étrangères en attente à chaque insertion : très lent)
    for contenu in contenus:
        _inserer(cx, "objet", contenu["objet"])
    # 2e passage : tout ce qui appartient à chaque objet
    entrees = []  # historique, inséré à la fin dans l'ordre chronologique
    for contenu in contenus:
        objet = contenu.pop("objet")
        for rang, ligne in enumerate(contenu.pop("historique", [])):
            entrees.append((ligne["le"], 0, ligne["ligne_id"], rang, ligne))
        for ligne in contenu.pop("citation", []):
            _inserer(cx, "citation", {**ligne, "cible_table": "objet", "cible_id": objet["id"]})
        for table, lignes in contenu.items():
            for ligne in lignes:
                ligne = dict(ligne)
                sous = {s: ligne.pop(s, []) for p, s, _ in SOUS_LISTES if p == table}
                cites = ligne.pop("citations", []) if table == "relation" else []
                ident = _inserer(cx, table, {**ligne, cles[table]: objet["id"]})
                for p, s, jointure in SOUS_LISTES:
                    if p == table:
                        for terme in sous[s]:
                            _inserer(cx, s, {jointure: ident, "terme_id": terme})
                for c in cites:
                    _inserer(cx, "citation", {**c, "cible_table": "relation", "cible_id": str(ident)})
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
    cx.execute("INSERT INTO recherche (objet_id, noms, note) "
               "SELECT o.id, (SELECT group_concat(texte, ' ') FROM nom WHERE objet_id=o.id), "
               "coalesce((SELECT markdown FROM note WHERE objet_id=o.id), '') FROM objet o")
    cx.execute("COMMIT")
    return cx
