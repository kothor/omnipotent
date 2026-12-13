from pathlib import Path

from omnipotent.notion.export import Export, analyser_page

ECHANTILLON = Path(__file__).parent / "echantillon"


def test_analyse_d_une_page():
    texte = "# Guerre\n\nType: Événement prolongé\nNotes: Une guerre.\nsuite de la note\n\n## Sources\n\n- [a](b)"
    p = analyser_page("x" * 32, "Histoire", "c", texte, ["Nom", "Type", "Notes"])
    assert p.titre == "Guerre"
    assert p.proprietes == {"Type": "Événement prolongé", "Notes": "Une guerre.\nsuite de la note"}
    assert p.corps.startswith("## Sources")


def test_page_sans_propriete():
    p = analyser_page("x" * 32, "Faire", "c", "# Idée\n\nUn texte libre.", ["Nom", "Notes"])
    assert p.proprietes == {} and p.corps == "Un texte libre."


def test_echantillon_complet():
    export = Export(ECHANTILLON)
    pages = list(export.pages())
    assert len(pages) == 100
    assert {"Histoire", "Factions", "Personnages"} <= set(export.colonnes)
    guerre = next(p for p in pages if p.titre == "Guerre dozoni rosum")
    assert guerre.base == "Histoire" and guerre.proprietes["Type"] == "Événement prolongé"
