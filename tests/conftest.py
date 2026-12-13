"""Découpage des tests en tranches pour la CI (Windows, le plus lent, tourne en plusieurs machines à la fois).

OMNIPOTENT_TRANCHE="k/n" : ne garde que la k-ième des n tranches. Chaque test tombe dans exactement une tranche
(selon une empreinte de son nom), donc les n tranches réunies lancent tous les tests. Sans la variable : tout.
"""

import os
import zlib


def tranche_de(nodeid: str, n: int) -> int:
    """Numéro (1 à n) de la tranche d'un test : stable d'une machine à l'autre."""
    return zlib.crc32(nodeid.encode("utf-8")) % n + 1


def lire_tranche(valeur: str | None) -> tuple[int, int] | None:
    if not valeur:
        return None
    k, n = (int(x) for x in valeur.split("/"))
    if not 1 <= k <= n:
        raise ValueError(f"tranche invalide : {valeur}")
    return k, n


def pytest_collection_modifyitems(config, items):
    tranche = lire_tranche(os.environ.get("OMNIPOTENT_TRANCHE"))
    if tranche is None:
        return
    k, n = tranche
    gardes, ecartes = [], []
    for item in items:
        (gardes if tranche_de(item.nodeid, n) == k else ecartes).append(item)
    if ecartes:
        config.hook.pytest_deselected(items=ecartes)
    items[:] = gardes
