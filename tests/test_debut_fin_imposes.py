"""Début et fin de vie d'une Entité (Kothor, 20/12, PR 6b) : chaque modèle de la famille a sa propriété de début et
de fin (Naissance et Mort sur Personnage…), imposée par la famille : 🔒, au plus 1, jamais retirée, un événement ou
une date ; la racine (Entité) montre les deux spéciales en rouge."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    e = ed.Edition(c, "Claude")
    e.creer_tags_de_modeles()
    e.creer_modele("Entité", famille="entite")
    e.regler_regroupe("Entité", True)
    for m in ("Faction", "Lieu", "Personnage"):
        e.deplacer_modele(m, "Entité")
    e.convertir_liens(appliquer=True)
    return c


def _ligne(cx, modele, cle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle)


def test_la_racine_montre_les_speciales_imposees(cx):
    lignes = {x["lien"]: x for x in modeles.modele(cx, "Entité")["liens"] if x["nature"] == "speciale"}
    assert sorted(lignes) == ["speciale:debut", "speciale:fin"]
    assert lignes["speciale:debut"]["verrouillee"] == "Entité" and lignes["speciale:debut"]["valeur"] == "fiches ou date"


def test_chaque_modele_garde_son_nom_au_plus_un_avec_une_date(cx):
    x = _ligne(cx, "Personnage", "Personnages:Naissance")
    assert (x["libelle"], x["speciale_imposee"], x["maximum"]) == ("Naissance", "Entité", 1)
    assert x["ou_valeur"] == "date"
    assert _ligne(cx, "Personnage", "Personnages:Mort")["speciale_imposee"] == "Entité"
    # un événement (famille Événement) n'est pas concerné
    assert not any(y.get("speciale_imposee") for y in modeles.modele(cx, "Événement")["liens"])


def test_jamais_retiree_ni_plus_d_une(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="impose"):
        e.regler_liens("Personnage", {"Personnages:Naissance": None})
    with pytest.raises(ed.ErreurEdition, match="au plus 1"):
        e.limiter("Personnage", {"Personnages:Naissance": None})
    with pytest.raises(ed.ErreurEdition, match="au plus 1"):
        e.regler_liens("Personnage", {"Personnages:Naissance": "interdit"})
    e.regler_liens("Personnage", {"Personnages:Naissance": "obligatoire"})  # la rendre obligatoire : permis
    assert _ligne(cx, "Personnage", "Personnages:Naissance")["regle"] == "obligatoire"


def test_ecran():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    js = (SRC / "modeles.js").read_text(encoding="utf-8")
    assert "p.verrouillee || p.speciale_imposee" in page  # 🔒, pas de ×
    assert 'p.nature === "speciale"' in js and "imposée par la famille ${p.speciale_imposee}" in js


def test_tous_les_modeles_d_entite_heritent_debut_et_fin(cx):
    """« Espèce hérite d'Entité » (Kothor, 20/12) : chaque branche a son début et sa fin, même sans fiche qui s'en
    serve (Lieu : « Début » et « Fin », à renommer)."""
    for m in ("Faction", "Lieu", "Personnage"):
        roles = {x["speciale"]["code"] for x in modeles.modele(cx, m)["liens"] if x.get("speciale_imposee")}
        assert roles == {"debut", "fin"}, m
    lieu = {x["speciale"]["code"]: x for x in modeles.modele(cx, "Lieu")["liens"] if x.get("speciale_imposee")}
    assert lieu["debut"]["libelle"] == "Début" and lieu["debut"]["ou_valeur"] == "date"
    assert ed.Edition(cx, "Claude").convertir_liens()["completees"] == []  # relancer ne refait rien
