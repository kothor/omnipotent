"""Placement de la frise (interface/src/frise.js) : la lignée, les noms des événements, les lignes par modèle et les
noms des périodes. Les calculs sont lancés avec node, sur des fiches inventées ; 10 pixels par an à partir de 1900,
6 pixels par lettre."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

FRISE_JS = Path(__file__).parent.parent / "interface" / "src" / "frise.js"
CADRE = "{ x: (a) => (a - 1900) * 10, largeur: 1000, mesurer: (nom) => nom.length * 6 }"

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node absent")


def _js(expression, **donnees):
    script = (f"import({json.dumps(FRISE_JS.as_uri())}).then((F) => {{ const D = {json.dumps(donnees)}, C = {CADRE};"
              f" console.log(JSON.stringify({expression})); }})")
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                                     encoding="utf-8", check=True).stdout)


def _bloc(id, a0, a1, ouverte=False):
    return {"id": id, "nom": f"Parti {id}", "a0": a0, "a1": a1, "ouverte": ouverte, "poids": 0}


def _lien(de, vers, interlude=False):
    return {"de": de, "vers": vers, "interlude": interlude}


FUSION = {"blocs": [_bloc("A", 1910, 1940), _bloc("B", 1915, 1940), _bloc("C", 1940, 1980, True), _bloc("D", 1960, 1990)],
          "liens": [_lien("A", "C"), _lien("B", "C"), _lien("C", "D")]}


def test_fusion_et_scission_en_barres_qui_se_rejoignent():
    r = _js("F.placerLignee(D.blocs, D.liens, C)", **FUSION)
    y = {b["b"]["id"]: b["y"] for b in r["barres"]}
    assert y["D"] != y["C"]
    assert min(y["A"], y["B"]) < y["C"] < max(y["A"], y["B"])      # la fiche née de la fusion est au milieu
    assert abs(y["A"] - y["B"]) == 25                              # les deux branches se touchent : pas de vide
    assert {(v["de"], v["vers"]) for v in r["virages"]} == {("A", "C"), ("B", "C"), ("C", "D")}
    fin = {b["b"]["id"]: b["x1"] for b in r["barres"]}
    for v in r["virages"]:
        assert "NaN" not in v["chemin"]
        if v["vers"] == "C":  # la barre s'arrête où son virage commence : un seul ruban continu
            assert fin[v["de"]] == v["x0"] and v["x1"] == 400
    assert fin["C"] == 800  # une scission n'interrompt pas la fiche


def test_succession_simple_sur_la_meme_ligne():
    r = _js("F.placerLignee(D.blocs, D.liens, C)", liens=[_lien("A", "B")],
            blocs=[_bloc("A", 1910, 1940), _bloc("B", 1940, 1980, True)])
    assert len({b["y"] for b in r["barres"]}) == 1 and r["virages"] == []
    assert {b["b"]["id"]: b["jointure"] for b in r["barres"]} == {"A": "droite", "B": None}


def test_les_barres_de_la_lignee_ne_se_recouvrent_pas():
    blocs = [_bloc("O", 1930, 1960, True)] + [_bloc(f"p{i}", 1905 + 2 * i, 1930) for i in range(5)] \
        + [_bloc(f"s{i}", 1960, 1970 + i) for i in range(4)]
    liens = [_lien(f"p{i}", "O") for i in range(5)] + [_lien("O", f"s{i}") for i in range(4)]
    r = _js("F.placerLignee(D.blocs, D.liens, C)", blocs=blocs, liens=liens)
    b = r["barres"]
    assert len(b) == 10
    for i, p in enumerate(b):
        for q in b[:i]:
            assert p["x1"] <= q["x0"] or q["x1"] <= p["x0"] or abs(p["y"] - q["y"]) >= 19


def test_en_zoomant_les_branches_gardent_leur_place():
    r = _js("(() => { const a = F.placerLignee(D.blocs, D.liens, C);"
            " const b = F.placerLignee(D.blocs, D.liens, { ...C, x: (v) => (v - 1905) * 11, rangs: a.rangs });"
            " return [a, b].map((r) => r.barres.filter((e) => e.b.id !== 'D').sort((p, q) => p.y - q.y).map((e) => e.b.id)); })()",
            **FUSION)
    assert r[0] == r[1]


def test_les_autres_origines_d_une_suite_sont_repliees_et_comptees():
    blocs = [*FUSION["blocs"], _bloc("Z", 1930, 1960)]
    liens = [*FUSION["liens"], _lien("Z", "D")]  # Z : une autre origine de D, pas de la lignée directe de C
    r = _js("[false, true].map((deplie) => F.placerLignee(D.blocs, D.liens, { ...C, deplie }))", blocs=blocs, liens=liens)
    assert "Z" not in {b["b"]["id"] for b in r[0]["barres"]} and (r[0]["caches"], r[0]["total"]) == (1, 5)
    assert "Z" in {b["b"]["id"] for b in r[1]["barres"]} and r[1]["caches"] == 0


def test_lignee_en_boucle_ou_sans_rien_de_visible():
    boucle = [_lien("A", "B"), _lien("B", "A")]
    r = _js("F.placerLignee(D.blocs, D.liens, C)", blocs=[_bloc("A", 1910, 1940, True), _bloc("B", 1920, 1950)], liens=boucle)
    assert len(r["barres"]) == 2
    vide = _js("F.placerLignee(D.blocs, D.liens, C)", blocs=[_bloc("A", 1500, 1600, True)], liens=[])
    assert vide["barres"] == [] and vide["hauteur"] == 0


def test_evenements_nommes_par_ordre_d_importance_et_les_autres_comptes():
    evs = [{"id": str(i), "nom": "Événement d'essai", "a": 1950, "poids": i} for i in range(6)]
    evs.append({"id": "p", "nom": "Changement de régime", "a": 1950, "poids": 0, "passage": True})
    evs.append({"id": "bord", "nom": "Tout au bout", "a": 1999, "poids": 0})
    r = _js("(() => { const p = F.placerEvenements(D.evs, C); return { p, c: F.compter(p.restes, [1900, 1950, 2000]) }; })()", evs=evs)
    poses = {p["e"]["id"]: p for p in r["p"]["poses"]}
    assert set(poses) == {"p", "5", "4", "bord"}  # le changement de régime d'abord, puis les plus lourds : 3 lignes
    assert poses["bord"]["texte"] < poses["bord"]["x"]  # pas la place à droite : le nom passe à gauche
    assert r["c"] == [{"de": 1950, "a": 2000, "n": 4}]


def test_une_ligne_par_modele_le_reste_en_traits_fins():
    barres = [{"id": "longue", "nom": "Toute la vue", "a0": 1800, "a1": 2100, "poids": 99},
              {"id": "lourde", "nom": "Guerre d'essai", "a0": 1950, "a1": 1952, "poids": 9},
              {"id": "légère", "nom": "Autre guerre", "a0": 1951, "a1": 1953, "poids": 1}]
    replie, deplie = _js("[false, true].map((deplie) => F.placerBarres(D.barres, { ...C, deplie }))", barres=barres)
    assert [p["b"]["id"] for p in replie["poses"]] == ["lourde"] and replie["total"] == 3
    assert [p["b"]["id"] for p in replie["restes"]] == ["légère"]  # celle qui couvre toute la vue : seulement comptée
    assert replie["poses"][0]["texte"]["x"] > replie["poses"][0]["x1"]  # barre trop courte : nom à côté
    assert len(deplie["poses"]) == 3 and deplie["restes"] == [] and deplie["lignes"] == 3


def test_noms_courts_des_periodes():
    noms = ["Pays — Première période (1800–1848)", "Pays — Seconde (1848-1900)", "Ailleurs — Autre", "Élections (essai)"]
    r = _js("[...F.nomsCourts(D.p).values()]", p=[{"id": str(i), "nom": n} for i, n in enumerate(noms)])
    assert r == ["Première période", "Seconde", "Ailleurs — Autre", "Élections (essai)"]


def test_la_place_de_la_lignee_est_reservee_pour_toutes_les_vues():
    """La place réservée à l'ouverture suffit partout, à un bout de nom près (une vue qui en demande plus agrandit la
    ligne une fois pour toutes, dans une frise de même taille)."""
    r = _js("(() => { const cadre = (v) => ({ ...C, x: (a) => (a - v.de) / (v.a - v.de) * 1000 });"
            " const depart = { de: 1935, a: 1985 }, etendue = { de: 1900, a: 2000 };"
            " const vues = F.vuesTypes(depart, etendue); let rangs = null;"
            " const mesure = (v) => { const p = F.placerLignee(D.blocs, D.liens, { ...cadre(v), rangs });"
            "   rangs ??= p.rangs; return [p.racine, p.hauteur - p.racine]; };"
            " const reserve = vues.map(mesure), autres = [];"
            " for (let l = 20; l <= 100; l += 8) for (let de = 1900; de + l <= 2000; de += 5) autres.push(mesure({ de, a: de + l }));"
            " return { vues, reserve, autres }; })()", **FUSION)
    assert r["vues"][0] == {"de": 1935, "a": 1985} and {"de": 1900, "a": 2000} in r["vues"]
    assert all(1900 <= v["de"] < v["a"] <= 2000.001 for v in r["vues"])
    for cote in (0, 1):
        assert max(m[cote] for m in r["autres"]) <= max(m[cote] for m in r["reserve"]) + 12


def test_l_evenement_ou_l_on_est_a_toujours_son_nom():
    evs = [{"id": str(i), "nom": "Événement d'essai", "a": 1950, "poids": 10 - i, "passage": True} for i in range(6)]
    r = _js("F.placerEvenements(D.evs, { ...C, lignes: 1, ici: '5' })", evs=evs)
    assert [p["e"]["id"] for p in r["poses"]] == ["5"]
