"""Outils communs des commandes : création d'une commande, options des corrections en masse, filtre, note
et champs donnés en option."""

import argparse
import sys
from pathlib import Path

from omnipotent import edition as ed

RACINE = Path(__file__).resolve().parent.parent.parent
JOURNAUX = RACINE / "journaux-corrections"


def parseur(sous, nom: str, aide: str, ecriture: bool = False) -> argparse.ArgumentParser:
    """Une commande d'édition : --json, et pour celles qui écrivent --auteur, --source et --extrait."""
    c = sous.add_parser(nom, help=aide)
    c.add_argument("--json", action="store_true", help="sortie JSON")
    if ecriture:
        c.add_argument("--auteur", default="Claude")
        c.add_argument("--source", dest="sources", action="append", default=[], help="URL ou objet source (répétable)")
        c.add_argument("--extrait", help="passage cité de la source")
    return c


def options_masse(c: argparse.ArgumentParser, filtre: bool = True) -> None:
    """Options communes des corrections en masse : aperçu ou --appliquer, journal, et le filtre des fiches."""
    c.add_argument("--appliquer", action="store_true", help="écrire (sinon : aperçu, rien n'est écrit)")
    c.add_argument("--exemples", type=int, default=5, metavar="N", help="noms de fiches montrés (défaut : 5)")
    c.add_argument("--journal", default=str(JOURNAUX), metavar="DOSSIER",
                   help="dossier du journal TSV (une ligne par changement) ; « - » : pas de journal")
    if filtre:
        g = c.add_argument_group("filtre (fiches visées ; pour les liens : la fiche qui porte le lien)")
        g.add_argument("--type", dest="types", action="append", default=[], metavar="CODE",
                       help="type, sous-types compris (répétable)")
        g.add_argument("--classe", dest="classes", action="append", default=[], metavar="TAG",
                       help="a ce tag, désigné par son nom seul (« Guerre ») ; aussi par un tag qui l'entraîne ou son modèle (répétable : toutes)")
        g.add_argument("--sauf-classe", dest="sauf_classes", action="append", default=[], metavar="TAG")
        g.add_argument("--nom-contient", metavar="TEXTE",
                       help="un des noms contient ce texte (majuscules indifférentes)")
        g.add_argument("--ids", metavar="FICHIER",
                       help="identifiants, un par ligne (ou 1re colonne d'un TSV, ex. un journal)")
        g.add_argument("--vides", action="store_true", help="ni note, ni champ, ni lien")
        g.add_argument("--forme", choices=["ponctuel", "prolongé"],
                       help="ponctuel : une date seule ; prolongé : une fin, ou un événement de début ou de fin "
                            "(pour ranger un modèle mixte : --forme prolongé --nouveau-type …)")
        g.add_argument("--sous", action="append", default=[], metavar="FICHE",
                       help="rangées sous cette fiche (nom exact ou identifiant), à n'importe quel niveau, par Élément "
                            "parent ou tout lien au rôle parent (répétable : sous toutes)")
        g.add_argument("--sans-source", action="store_true",
                       help="aucune source, ni sur la fiche ni sur ses propriétés (provenance Notion non comptée)")


def filtre_de(a):
    from omnipotent import masse
    return masse.Filtre(a.types, a.classes, a.sauf_classes, a.nom_contient,
                        masse.lire_ids(a.ids) if a.ids else None, a.vides, a.forme,
                        getattr(a, "sans_source", False), getattr(a, "sous", []))


def lignes_de(fichier: str | None) -> list[str]:
    """Les lignes non vides d'un fichier (« - » : entrée standard)."""
    if not fichier:
        return []
    try:
        texte = sys.stdin.read() if fichier == "-" else Path(fichier).read_text(encoding="utf-8")
    except OSError as x:
        raise ed.ErreurEdition(f"fichier illisible : {x}") from None
    return [x.strip() for x in texte.splitlines() if x.strip()]


def note(a) -> str | None:
    if a.note_fichier:
        return Path(a.note_fichier).read_text(encoding="utf-8")
    if a.note == "-":
        return sys.stdin.read()
    return a.note


def champs(a) -> dict[str, str]:
    res = {}
    for x in a.champ:
        if "=" not in x:
            raise ed.ErreurEdition(f"--champ attend CODE=VALEUR, reçu « {x} »")
        code, valeur = x.split("=", 1)
        res[code.strip()] = valeur.strip()
    return res

