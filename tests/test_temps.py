import datetime

import pytest

from omnipotent.temps import (
    SECONDES_PAR_JOUR,
    Instant,
    Precision,
    analyser_date,
    civil_depuis_jours,
    date_notion,
    formater_date,
    jours_depuis_1970,
)


def test_concorde_avec_datetime():
    for d in [datetime.date(1, 1, 1), datetime.date(1789, 7, 14), datetime.date(2015, 1, 11),
              datetime.date(2000, 2, 29), datetime.date(9999, 12, 31)]:
        attendu = (d - datetime.date(1970, 1, 1)).days
        assert jours_depuis_1970(d.year, d.month, d.day) == attendu


def test_ordre_sur_des_milliards_d_annees():
    assert Instant.gregorien(-7_180_000_000) < Instant.gregorien(-2_400_000_000) < Instant.gregorien(2015)


def test_paire_aller_retour():
    for annee in [-7_180_000_000, -1, 0, 1970, 2015, 10**12]:
        i = Instant.gregorien(annee, 3, 1)
        giga, reste = i.en_paire()
        assert reste >= 0
        assert Instant.depuis_paire(giga, reste) == i
        assert abs(giga) < 2**63 and reste < 2**63


def test_precision_selon_l_export():
    assert date_notion(1958).precision is Precision.ANNEE
    assert date_notion(1958, 7).precision is Precision.MOIS
    d = date_notion(1958, 7, 14)
    assert d.precision is Precision.JOUR
    assert d.instant.secondes % SECONDES_PAR_JOUR == 0


def test_civil_depuis_jours_inverse_jours_depuis_1970():
    for jours in list(range(-800_000, 800_000, 997)) + [0, -1, 59, 60, -719_468]:
        assert jours_depuis_1970(*civil_depuis_jours(jours)) == jours
    assert civil_depuis_jours(0) == (1970, 1, 1)


def test_analyser_et_formater_une_date():
    for saisie in ("1914", "1914-07", "1914-07-28", "-500", "-500-03-15"):
        d = analyser_date(saisie)
        assert formater_date(*d.instant.en_paire(), d.precision.value) == saisie
    with pytest.raises(ValueError):
        analyser_date("1914-13")
