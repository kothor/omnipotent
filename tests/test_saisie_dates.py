"""Saisie d'une date sur une fiche (Kothor, 17/12) : on tape seulement les chiffres, les tirets se placent selon le
calendrier choisi ; un champ vide montre le format ; sous le champ, la date en clair ou ce qui ne va pas."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "interface" / "src"
JULIEN = {"origine": "1970-01-14", "premiere_annee": 1970,
          "annee": {"jours": 365, "bissextile": [[4, 1]], "mois_bissextile": 2},
          "mois": [["janvier", 31], ["février", 28], ["mars", 31], ["avril", 30], ["mai", 31], ["juin", 30],
                   ["juillet", 31], ["août", 31], ["septembre", 30], ["octobre", 31], ["novembre", 30],
                   ["décembre", 31]]}
ANNEES = {"origine": "-2400000000-01-01", "premiere_annee": 0, "libelle_annee": "An"}


def _js(corps: str):
    if not shutil.which("node"):
        pytest.skip("node absent")
    script = (f"const c = await import({json.dumps((SRC / 'calendriers.js').as_uri())});"
              f"const G = c.GREGORIEN, J = c.creerCalendrier('Julien', {json.dumps(JULIEN)}),"
              f" A = c.creerCalendrier('Impérial', {json.dumps(ANNEES)});"
              f"console.log(JSON.stringify({corps}));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(sortie.stdout)


def test_les_tirets_se_placent_seuls():
    saisies = ["1803", "18030", "180305", "18030518", "180305189", "476-9", "476-09-04", "-30001231", "1803/05"]
    assert _js(f"{json.dumps(saisies)}.map((t) => c.formaterSaisie(t, G))") == [
        "1803", "1803-0", "1803-05", "1803-05-18", "1803-05-18", "476-9", "476-09-04", "-3000-12-31", "1803-05"]


def test_un_calendrier_sans_mois_ne_prend_que_l_annee():
    assert _js("[c.formaterSaisie('-24-05', A), c.modeleSaisie(A), c.modeleSaisie(G)]") == ["-2405", "Année", "AAAA-MM-JJ"]


def test_la_date_en_clair_ou_l_erreur():
    assert _js("['1803-05-18', '1803', '1803-02-30', '1804-02-29', '1803-13', ''].map((t) => c.lireDateSaisie(t, G))") == [
        {"texte": "18 mai 1803"}, {"texte": "année 1803"}, {"erreur": "février 1803 n'a que 28 jours"},
        {"texte": "29 février 1804"}, {"erreur": "il n'y a que 12 mois"}, None]
    assert _js("[c.lireDateSaisie('1803-05-06', J), c.lireDateSaisie('5-1', A)]") == [
        {"texte": "6 mai 1803 julien = 18 mai 1803 grégorien"}, {"erreur": "format attendu : Année"}]


def test_l_equivalent_suit_le_calendrier_actif():
    # Kothor, 17/12 : écrit en grégorien avec l'appli en julien → l'équivalent julien ; même calendrier → rien
    assert _js("[c.lireDateSaisie('1803-12-03', G, J), c.lireDateSaisie('1803-12-03', J, J),"
               " c.lireDateSaisie('1803-12-03', G, G), c.lireDateSaisie('1803-12-03', G, A)]") == [
        {"texte": "3 décembre 1803 grégorien = 21 novembre 1803 julien"}, {"texte": "3 décembre 1803"},
        {"texte": "3 décembre 1803"}, {"texte": "3 décembre 1803"}]


def test_la_fiche_s_en_sert():
    page = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert page.count("saisirDate(e, calendrierNomme(") == 2  # propriétés du modèle et nouvelles de la fiche
    assert page.count("placeholder={modeleSaisie(") == 2
    assert page.count("{@render aideDate(") == 3  # + la date d'une propriété « fiches ou date » (Kothor, 18/12)
    assert "lireDateSaisie(valeur, cal, calendrierNomme(calendrierActif()))" in page
