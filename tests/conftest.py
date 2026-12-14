"""Découpage des tests en tranches pour la CI (Windows, le plus lent, tourne en plusieurs machines à la fois).

OMNIPOTENT_TRANCHE="k/n" : ne garde que la k-ième des n tranches. Les tests, rangés par nom (même ordre sur
chaque machine), sont distribués à tour de rôle comme des cartes : les tranches ont le même nombre de tests (à un
près), et les tests d'un même fichier, souvent aussi lents les uns que les autres, sont partagés entre toutes.
Chaque test tombe dans exactement une tranche, donc les n tranches réunies lancent tous les tests. Sans la
variable : tout.
"""

import os


def repartir(nodeids: list[str], n: int) -> dict[str, int]:
    """Numéro (1 à n) de la tranche de chaque test : distribué à tour de rôle dans l'ordre des noms."""
    return {nom: i % n + 1 for i, nom in enumerate(sorted(set(nodeids)))}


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
    numeros = repartir([item.nodeid for item in items], n)
    gardes, ecartes = [], []
    for item in items:
        (gardes if numeros[item.nodeid] == k else ecartes).append(item)
    if ecartes:
        config.hook.pytest_deselected(items=ecartes)
    items[:] = gardes
