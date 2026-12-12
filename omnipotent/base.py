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
    version = cx.execute("PRAGMA user_version").fetchone()[0]
    for numero, chemin_sql in migrations():
        if numero > version:
            cx.executescript("BEGIN;" + chemin_sql.read_text(encoding="utf-8")
                             + f";PRAGMA user_version = {numero};COMMIT;")
    return cx
