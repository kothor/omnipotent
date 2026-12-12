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


def civil_depuis_jours(jours: int) -> tuple[int, int, int]:
    """Inverse de ``jours_depuis_1970`` : (année, mois, jour). Algorithme « civil_from_days » de Hinnant."""
    z = jours + 719_468
    ere = z // 146_097
    jour_ere = z - ere * 146_097
    annee_ere = (jour_ere - jour_ere // 1460 + jour_ere // 36_524 - jour_ere // 146_096) // 365
    jour_annee = jour_ere - (365 * annee_ere + annee_ere // 4 - annee_ere // 100)
    mp = (5 * jour_annee + 2) // 153
    jour = jour_annee - (153 * mp + 2) // 5 + 1
    mois = mp + (3 if mp < 10 else -9)
    return annee_ere + ere * 400 + (1 if mois <= 2 else 0), mois, jour


def analyser_date(texte: str) -> Date:
    """Lit une date saisie : « 1914 », « 1914-07 », « 1914-07-28 », « -500 » (an 0 = 1 av. J.-C.)."""
    import re

    m = re.fullmatch(r"\s*(-?\d+)(?:-(\d{1,2})(?:-(\d{1,2}))?)?\s*", texte)
    if not m:
        raise ValueError(f"date illisible : « {texte} » (attendu AAAA, AAAA-MM ou AAAA-MM-JJ)")
    annee, mois, jour = int(m[1]), int(m[2]) if m[2] else None, int(m[3]) if m[3] else None
    if (mois and not 1 <= mois <= 12) or (jour and not 1 <= jour <= 31):
        raise ValueError(f"date impossible : « {texte} »")
    return date_notion(annee, mois, jour)


def formater_date(giga: int, reste: int, precision: str | None) -> str:
    """Affiche une date stockée, selon sa précision (calendrier grégorien)."""
    jours = Instant.depuis_paire(giga, reste).secondes // SECONDES_PAR_JOUR
    a, m, j = civil_depuis_jours(jours)
    if precision == Precision.JOUR.value or precision == Precision.SECONDE.value:
        return f"{a}-{m:02d}-{j:02d}"
    if precision == Precision.MOIS.value:
        return f"{a}-{m:02d}"
    return str(a)
