"""Extraction des identifiants Notion contenus dans les cellules exportées.

Notion exporte un lien sous deux formes, qui portent toutes deux l'identifiant
de 32 caractères hexadécimaux de la page visée :
- ``Titre (../Worldbuilding/Base/Titre%20<id>.md)``
- ``Titre (https://app.notion.com/p/Titre-<id>?pvs=21)`` ou ``https://app.notion.com/<id>``
On ne se fie jamais au titre, seulement à l'identifiant.
"""

import re

_ID = re.compile(r"([0-9a-f]{32})(?=\.md\)|\?|\)|$|,|\s)")


def extraire_ids(cellule: str) -> list[str]:
    """Renvoie les identifiants Notion d'une cellule, dans l'ordre, sans doublon."""
    vus: list[str] = []
    for m in _ID.finditer(cellule or ""):
        if m.group(1) not in vus:
            vus.append(m.group(1))
    return vus
