"""Calculs définis à la main, PR 2 (Kothor, 21/12, fil « Définir ses propres calculs ») : « Compter », « Le plus
ancien », « Le plus récent » lisent les fiches d'une ou plusieurs propriétés (une fiche lue deux fois compte une fois),
et peuvent n'en garder que celles qui ont l'un des tags choisis (les tags servent seulement à identifier des fiches)."""

import subprocess
import sys

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from tests.test_recettes_calculs import _preparer


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


EVENEMENTS = "~Histoire:Factions (événements)"


def _faction(cx):
    """La faction de l'échantillon qui a le plus d'événements, et ses événements."""
    o = cx.execute("SELECT r.cible_id FROM relation r JOIN type_relation tr ON tr.id = r.type_relation_id "
                   "WHERE tr.code = ? GROUP BY r.cible_id ORDER BY count(*) DESC LIMIT 1",
                   (EVENEMENTS[1:],)).fetchone()[0]
    evts = [r[0] for r in cx.execute("SELECT r.source_id FROM relation r JOIN type_relation tr ON "
                                     "tr.id = r.type_relation_id WHERE tr.code = ? AND r.cible_id = ?",
                                     (EVENEMENTS[1:], o))]
    return o, evts


def _valeurs(cx, o, code):
    from omnipotent import proprietes_calculees
    from omnipotent.edition import recettes
    tid = cx.execute("SELECT type_id FROM objet WHERE id = ?", (o,)).fetchone()[0]
    return recettes.calculer(cx, o, proprietes_calculees.definition(cx, tid, code), {})


def test_compter_les_fiches_d_une_propriete(cx):
    o, evts = _faction(cx)
    assert len(evts) >= 2
    code = ed.Edition(cx, "Claude").creer_calcul("Faction", "Nombre d'événements", "compter", ["Événements"])
    assert _valeurs(cx, o, code) == [[{"texte": str(len(evts))}]]
    ligne = next(x for x in modeles.modele(cx, "Faction")["liens"] if x["libelle"] == "Nombre d'événements")
    assert ligne["recette"] == "compter" and ligne["calcul"] == "nombre de Événements"


def test_compter_plusieurs_proprietes_sans_double(cx):
    o, evts = _faction(cx)
    e = ed.Edition(cx, "Claude")
    # deux fois la même propriété : chaque fiche ne compte qu'une fois
    code = e.creer_calcul("Faction", "Événements comptés", "compter", ["Événements", "Événements"])
    assert _valeurs(cx, o, code) == [[{"texte": str(len(evts))}]]
    code = e.creer_calcul("Faction", "Liés", "compter", ["Événements", "Périodes"])
    periodes = cx.execute("SELECT count(DISTINCT r.source_id) FROM relation r JOIN type_relation tr ON "
                          "tr.id = r.type_relation_id WHERE tr.code = 'Histoire:Factions (périodes)' AND r.cible_id = ? "
                          "AND r.source_id NOT IN (SELECT r2.source_id FROM relation r2 JOIN type_relation t2 ON "
                          "t2.id = r2.type_relation_id WHERE t2.code = ? AND r2.cible_id = ?)",
                          (o, EVENEMENTS[1:], o)).fetchone()[0]
    assert _valeurs(cx, o, code) == [[{"texte": str(len(evts) + periodes)}]]


def test_seulement_les_fiches_d_un_tag(cx):
    o, evts = _faction(cx)
    e = ed.Edition(cx, "Claude")
    e.creer_tag("Essai de calcul")
    e.modifier(evts[0], classer=["Essai de calcul"])
    code = e.creer_calcul("Faction", "Essais", "compter", ["Événements"], seulement_tags=["Essai de calcul"])
    assert _valeurs(cx, o, code) == [[{"texte": "1"}]]
    ligne = next(x for x in modeles.modele(cx, "Faction")["liens"] if x["libelle"] == "Essais")
    assert "« Essai de calcul »" in ligne["calcul"]
    # le tag sert à un calcul : il ne peut pas partir du catalogue
    e.modifier(evts[0], declasser=["Essai de calcul"])
    axe = cx.execute("SELECT a.code FROM terme t JOIN axe a ON a.id = t.axe_id WHERE t.libelle = 'Essai de calcul'"
                     ).fetchone()[0]
    with pytest.raises(ed.ErreurEdition, match="Essais"):
        e.supprimer_terme(axe, "Essai de calcul")


def test_le_plus_ancien_et_le_plus_recent(cx):
    from omnipotent.edition.lecture import _date_effective
    o, evts = _faction(cx)
    e = ed.Edition(cx, "Claude")
    datees = sorted((_date_effective(cx, x), x) for x in evts if _date_effective(cx, x))
    assert len({d for d, _ in datees}) >= 2
    ancien = e.creer_calcul("Faction", "Premier événement", "le plus ancien", ["Événements"])
    recent = e.creer_calcul("Faction", "Dernier événement", "plus-recent", ["Événements"])
    [[date, nom]] = _valeurs(cx, o, ancien)
    assert date["date"] and date["texte"] == datees[0][0] and nom["id"] in {x for d, x in datees if d == datees[0][0]}
    [[date, _nom]] = _valeurs(cx, o, recent)
    assert date["texte"] == datees[-1][0]


def test_dates_de_precision_differente():
    from omnipotent.edition.recettes import _cle_date
    # avant : « 1871 » contre « 1871-05-10 » plantait (None comparé à un nombre)
    assert max(["1871", "1871-05-10", "1870-12"], key=_cle_date) == "1871-05-10"
    assert min(["1871", "1871-05-10", "1870-12"], key=_cle_date) == "1870-12"


def test_refus(cx):
    e = ed.Edition(cx, "Claude")
    with pytest.raises(ed.ErreurEdition, match="au moins une entrée"):
        e.creer_calcul("Faction", "Rien", "compter", [])
    with pytest.raises(ed.ErreurEdition, match="pas des fiches"):
        e.creer_calcul("Faction", "Débuts", "compter", ["Début"])
    with pytest.raises(ed.ErreurEdition, match="ne lit pas des fiches"):
        e.creer_calcul("Personnage", "Âge", "ecart", ["Naissance", "Mort"], seulement_tags=["Guerre"])
    with pytest.raises(ed.ErreurEdition, match="tag inconnu"):
        e.creer_calcul("Faction", "X", "compter", ["Événements"], seulement_tags=["N'existe pas du tout"])


def test_remonter_garde_la_recette(cx):
    # avant : la propriété calculée remontée sur le parent perdait sa recette et ses tags
    for m in ("Faction", "Lieu", "Personnage"):
        cx.execute("INSERT INTO propriete_calculee (type_id, calcul, libelle, recette, entrees, tags) VALUES "
                   "(?, 'essai', 'Essai', 'compter', '[[\"x\"]]', '[\"t\"]')", (f"type:{m}",))
    bilan = ed.Edition(cx, "Claude").remonter_proprietes("Entité", appliquer=True)
    assert "Essai" in bilan["calculs"]
    assert [tuple(r) for r in cx.execute("SELECT type_id, recette, entrees, tags FROM propriete_calculee WHERE calcul = 'essai'"
                      ).fetchall()] == [("type:Entité", "compter", '[["x"]]', '["t"]')]


def test_commande(tmp_path):
    base = tmp_path / "b.db"
    c = _preparer(ouvrir(str(base)))
    c.commit()
    c.close()
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees", str(tmp_path / "d"),
                        "modele", "Faction", "--calcul", "Nombre de guerres=compter", "--entree", "Événements",
                        "--seulement-tag", "Faction"], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    c = ouvrir(str(base))
    assert tuple(c.execute("SELECT recette, tags FROM propriete_calculee WHERE libelle = 'Nombre de guerres'").fetchone()) \
        == ("compter", '["terme:modele:Faction"]')
