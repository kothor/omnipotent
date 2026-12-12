"""Ligne de commande d'omnipotent.

    python -m omnipotent importer <export.zip>          importe (ou réimporte) l'export Notion
    python -m omnipotent recuperer                      récupère les données et reconstruit la base
    python -m omnipotent envoyer "message"              enregistre et envoie les changements

Dossiers par défaut : données dans ../omnipotent-donnees (à côté du dossier du code),
base dans omnipotent.db (dans le dossier du code). Modifiables avec --donnees et --base.
"""

import argparse
import sys
from pathlib import Path

from omnipotent.base import ouvrir
from omnipotent.synchro import ErreurSynchro, envoyer, recuperer

RACINE = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="omnipotent")
    p.add_argument("--donnees", default=str(RACINE.parent / "omnipotent-donnees"))
    p.add_argument("--base", default=str(RACINE / "omnipotent.db"))
    sous = p.add_subparsers(dest="commande", required=True)
    imp = sous.add_parser("importer", help="importer un export Notion")
    imp.add_argument("export")
    imp.add_argument("--rapport", default="rapport-import.md")
    sous.add_parser("recuperer", help="récupérer les données et reconstruire la base")
    env = sous.add_parser("envoyer", help="enregistrer et envoyer les changements")
    env.add_argument("message")
    env.add_argument("--auteur", default="Kothor")
    a = p.parse_args(argv)
    try:
        if a.commande == "importer":
            from omnipotent.notion.export import Export
            from omnipotent.notion.importer import importer
            r = importer(ouvrir(a.base), Export(a.export))
            Path(a.rapport).write_text(r.markdown(), encoding="utf-8")
            print(r.resume(), f"— rapport : {a.rapport}")
        elif a.commande == "recuperer":
            print("Base reconstruite." if recuperer(a.donnees, a.base) else "Déjà à jour.")
        elif a.commande == "envoyer":
            print("Changements envoyés." if envoyer(a.donnees, a.base, a.message, a.auteur)
                  else "Aucun changement à envoyer.")
    except ErreurSynchro as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
