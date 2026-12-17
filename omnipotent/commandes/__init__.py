"""Commandes d'édition et de correction de la ligne de commande (``python -m omnipotent …``).

Rangées par domaine, pour que deux changements en parallèle touchent rarement le même fichier :
``lecture`` (chercher, lire…), ``fiches`` (creer, modifier…), ``liens`` (lier, delier, retyper…),
``catalogue`` (terme, type-lien, modele, calendrier…) et ``en_masse`` (corrections en masse). Chaque
domaine déclare ses commandes (``ajouter_commandes``) et les exécute (``executer``) ; les outils
partagés sont dans ``communs``. Le lanceur, la synchronisation, la présence et les copies restent dans
``omnipotent/__main__.py``.
"""

import json
from pathlib import Path

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.commandes import catalogue, en_masse, fiches, lecture, liens
from omnipotent.commandes.communs import filtre_de

DOMAINES = (lecture, fiches, liens, catalogue)
COMMANDES_EDITION = set().union(*(d.COMMANDES for d in DOMAINES))
COMMANDES_MASSE = en_masse.COMMANDES
MODIFIENT = {"creer", "modifier", "citation", "lier", "delier", "supprimer", "restaurer", "pastille", "calendrier",
             "joindre", "detacher", "type-lien", "nouveau-champ", "retyper", "terme", "ligne", "propriete"}

__all__ = ["COMMANDES_EDITION", "COMMANDES_MASSE", "MODIFIENT", "ajouter_commandes", "executer_edition",
           "executer_masse", "filtre_de"]


def ajouter_commandes(sous) -> None:
    for d in DOMAINES:
        d.ajouter_commandes(sous)
    en_masse.ajouter_commandes(sous)


def executer_edition(a) -> int:
    if not Path(a.base).exists():
        raise ed.ErreurEdition(f"pas de base {a.base} : lancer d'abord « recuperer »")
    cx = ouvrir(a.base)
    domaine = next(d for d in DOMAINES if a.commande in d.COMMANDES)
    r = domaine.executer(a, cx)
    if r is None:  # la commande a déjà affiché son résultat
        return 0
    sortie, texte = r
    print(json.dumps(sortie, ensure_ascii=False, indent=1) if a.json else texte)
    return 0


executer_masse = en_masse.executer
