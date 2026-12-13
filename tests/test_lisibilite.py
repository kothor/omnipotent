"""Fiches plus lisibles : identifiants Notion des notes changés en liens, libellés de liens en français."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser

ICI = Path(__file__).parent


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _notion(cx, nom):
    o = ed.resoudre(cx, nom)
    return o, cx.execute("SELECT notion_id FROM objet WHERE id=?", (o,)).fetchone()[0]


def test_identifiant_nu_devient_lien_au_nom_de_la_fiche(cx):
    o, n = _notion(cx, "Talike Panipo")
    note = f"Segments : S1 `{n}`, S2 {n} ; voir aussi ({n})."
    affichee = ed.note_affichee(cx, note)
    lien = f"[Talike Panipo](#/objet/{o})"
    assert affichee == f"Segments : S1 {lien}, S2 {lien} ; voir aussi ({lien})."
    assert n not in affichee


def test_nom_deja_ecrit_devient_le_lien(cx):
    o, n = _notion(cx, "Talike Panipo")
    lien = f"[Talike Panipo](#/objet/{o})"
    assert ed.note_affichee(cx, f"Voir Talike Panipo ({n}).") == f"Voir {lien}."
    assert ed.note_affichee(cx, f"« Talike Panipo » `{n}`, puis") == f"« {lien} », puis"
    assert ed.note_affichee(cx, f"sa fiche (Talike Panipo, {n}) existe") == f"sa fiche ({lien}) existe"


def test_identifiant_dans_un_lien_ou_inconnu(cx):
    _, n = _notion(cx, "Talike Panipo")
    dans_un_lien = f"[Panipo](https://app.notion.com/p/Talike-Panipo-{n}?pvs=21) et [x](Dossier/Page%20{n}.md)"
    assert ed.note_affichee(cx, dans_un_lien) == dans_un_lien  # déjà des liens : l'interface s'en charge
    inconnu = "0" * 32
    affichee = ed.note_affichee(cx, f"Ancienne fiche `{inconnu}`.")
    assert "fiche introuvable" in affichee and f'title="identifiant Notion {inconnu}' in affichee


def test_note_affichee_dans_la_fiche_sans_changer_la_note(cx):
    o, n = _notion(cx, "Talike Panipo")
    ed.Edition(cx, "Claude").modifier(o, note=f"Lui-même : {n}")
    f = ed.fiche(cx, o)
    assert f["note"] == f"Lui-même : {n}"  # la note enregistrée ne change pas
    assert f["note_affichee"] == f"Lui-même : [Talike Panipo](#/objet/{o})"


def test_libelles_de_liens_en_francais(cx):
    organiser(cx, CONFIG)
    libelles = {r[0]: (r[1], r[2]) for r in cx.execute("SELECT code, libelle, libelle_inverse FROM type_relation")}
    assert all("Related" not in (lib or "") for lib, _ in libelles.values())
    assert libelles["Histoire:Personnages"] == ("Personnages", "Événements")
    assert libelles["Factions:élément parent"][0] == "Élément parent"
    f = ed.fiche(cx, ed.resoudre(cx, "Territoire rosum perafuca"))
    assert "Événements" in f["relations_entrantes"]
    assert not [k for k in f["relations_entrantes"] if "(depuis" in k]
    assert organiser(cx, CONFIG)["libelles"] == 0  # déjà fait : rien ne change


def test_lien_symetrique_sans_libelle_inverse(cx):
    organiser(cx, CONFIG)
    for code, inverse in cx.execute("SELECT code, libelle_inverse FROM type_relation WHERE symetrique"):
        assert inverse is None, code


def test_interface_note_sous_le_titre():
    """L'interface livrée affiche la note juste sous le titre, avec la suite d'une longue note repliée."""
    js = "".join(p.read_text(encoding="utf-8") for p in (ICI.parent / "omnipotent" / "statique" / "assets").glob("*.js"))
    assert "note_affichee" in js and "Suite de la note" in js
