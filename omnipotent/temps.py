"""Représentation du temps.

Un instant est un nombre entier de secondes depuis une origine (le 1er janvier de
l'an 1970 du calendrier grégorien proleptique, comme Unix). Python gère des entiers
sans limite ; pour SQLite, l'instant est découpé en deux entiers : des « giga-années »
(10^9 années grégoriennes moyennes) et les secondes restantes.

Chaque date porte sa précision. Les calendriers ne servent qu'à saisir et afficher :
le grégorien est le premier, d'autres viendront sans changer ce stockage.
"""

from dataclasses import dataclass
from enum import Enum

SECONDES_PAR_JOUR = 86_400
SECONDES_PAR_GIGA_ANNEE = 31_556_952 * 10**9  # 365,2425 jours × 86 400 s × 10^9


class Precision(str, Enum):
    SECONDE = "seconde"
    JOUR = "jour"
    MOIS = "mois"
    ANNEE = "année"
    SIECLE = "siècle"
    MILLENAIRE = "millénaire"
    MILLION_ANNEES = "million d'années"
    MILLIARD_ANNEES = "milliard d'années"


def jours_depuis_1970(annee: int, mois: int, jour: int) -> int:
    """Nombre de jours entre le 1/1/1970 et une date du grégorien proleptique.

    Valable pour toute année entière, négative comprise (numérotation astronomique :
    l'an 0 existe). Algorithme « days_from_civil » de Howard Hinnant.
    """
    a = annee - (1 if mois <= 2 else 0)
    ere = a // 400
    annee_ere = a - ere * 400
    m = mois + (-3 if mois > 2 else 9)
    jour_annee = (153 * m + 2) // 5 + jour - 1
    jour_ere = annee_ere * 365 + annee_ere // 4 - annee_ere // 100 + jour_annee
    return ere * 146_097 + jour_ere - 719_468


@dataclass(frozen=True, order=True)
class Instant:
    secondes: int

    @classmethod
    def gregorien(cls, annee: int, mois: int = 1, jour: int = 1) -> "Instant":
        return cls(jours_depuis_1970(annee, mois, jour) * SECONDES_PAR_JOUR)

    def en_paire(self) -> tuple[int, int]:
        """(giga-années, secondes restantes), la seconde valeur toujours positive."""
        return divmod(self.secondes, SECONDES_PAR_GIGA_ANNEE)

    @classmethod
    def depuis_paire(cls, giga: int, reste: int) -> "Instant":
        return cls(giga * SECONDES_PAR_GIGA_ANNEE + reste)


@dataclass(frozen=True)
class Date:
    instant: Instant
    precision: Precision
    horloge: str = "réelle"  # identifiant de l'horloge (ligne temporelle ou univers)


def date_notion(annee: int, mois: int | None = None, jour: int | None = None) -> Date:
    """Date telle que l'export Notion la donne (année, puis mois et jour facultatifs)."""
    if mois and jour:
        return Date(Instant.gregorien(annee, mois, jour), Precision.JOUR)
    if mois:
        return Date(Instant.gregorien(annee, mois, 1), Precision.MOIS)
    return Date(Instant.gregorien(annee), Precision.ANNEE)
