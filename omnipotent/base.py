"""Ouverture de la base SQLite et application des migrations numérotées.

Les migrations sont les fichiers ``omnipotent/migrations/NNNN_*.sql``, appliquées dans
l'ordre au démarrage ; le numéro de la dernière appliquée est rangé dans
``PRAGMA user_version``. Une migration ne se modifie jamais une fois publiée : on en
ajoute une nouvelle.
"""

import re
import sqlite3
from pathlib import Path

DOSSIER_MIGRATIONS = Path(__file__).parent / "migrations"
_NUMERO = re.compile(r"^(\d{4})_.*\.sql$")


def migrations() -> list[tuple[int, Path]]:
    trouvees = []
    for chemin in DOSSIER_MIGRATIONS.iterdir():
        if m := _NUMERO.match(chemin.name):
            trouvees.append((int(m.group(1)), chemin))
    return sorted(trouvees)


def ouvrir(chemin: str | Path = ":memory:") -> sqlite3.Connection:
    """Ouvre (ou crée) la base et la met à jour."""
    cx = sqlite3.connect(chemin, isolation_level=None)  # transactions explicites (BEGIN / COMMIT)
    cx.row_factory = sqlite3.Row
    cx.execute("PRAGMA foreign_keys = ON")
    cx.execute("PRAGMA journal_mode = WAL" if str(chemin) != ":memory:" else "PRAGMA journal_mode = MEMORY")
    cx.execute("PRAGMA busy_timeout = 30000")  # une autre connexion écrit : attendre plutôt qu'échouer
    a_faire = [m for m in migrations() if m[0] > cx.execute("PRAGMA user_version").fetchone()[0]]
    if a_faire:
        # plusieurs requêtes arrivent en même temps sur une base pas encore migrée (première ouverture d'une
        # nouvelle version, « Essayer une PR ») : une seule migre, sous verrou ; les autres attendent, puis
        # voient la base déjà à jour. Sans ça, une migration en double laissait une transaction ouverte et la
        # base verrouillée (« database is locked »).
        cx.execute("BEGIN IMMEDIATE")
        try:
            version = cx.execute("PRAGMA user_version").fetchone()[0]
            for numero, chemin_sql in a_faire:
                if numero > version:
                    for instruction in _instructions(chemin_sql.read_text(encoding="utf-8")):
                        cx.execute(instruction)
                    cx.execute(f"PRAGMA user_version = {numero}")
            cx.execute("COMMIT")
        except BaseException:
            cx.execute("ROLLBACK")
            raise
    return cx


def _instructions(sql: str) -> list[str]:
    """Découpe un script SQL en instructions complètes (les « ; » des commentaires et des textes ne comptent pas)."""
    res, morceau = [], ""
    for ligne in sql.splitlines(keepends=True):
        morceau += ligne
        if sqlite3.complete_statement(morceau):
            if morceau.strip():
                res.append(morceau.strip())
            morceau = ""
    if morceau.strip() and not all(x.strip().startswith("--") or not x.strip() for x in morceau.splitlines()):
        res.append(morceau.strip())
    return res
