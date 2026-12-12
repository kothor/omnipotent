"""Importe un export Notion dans une base omnipotent et écrit le rapport d'import.

Usage : python -I outils/importer_notion.py <export.zip|dossier> <base.db> [rapport.md]
Relançable : ne crée pas de doublon et préserve ce qui a été modifié dans l'appli.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer


def main(export: str, base: str, rapport: str | None = None) -> None:
    debut = time.time()
    r = importer(ouvrir(base), Export(export))
    if rapport:
        Path(rapport).write_text(r.markdown(), encoding="utf-8")
    print(r.resume(), f"en {time.time() - debut:.0f} s")


if __name__ == "__main__":
    main(*sys.argv[1:4])
