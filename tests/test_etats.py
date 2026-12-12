"""État de rédaction d'accord avec les marques Notion : une fiche « À revoir » est « à relire »."""

import shutil
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer

ICI = Path(__file__).parent


ID_A_REVOIR = "3a120a9fc3ca80aa8000000000000001"


@pytest.fixture
def cx(tmp_path):
    """L'échantillon, avec la catégorie « À revoir » (une page de Concepts) posée sur l'Égypte."""
    racine = tmp_path / "export"
    shutil.copytree(ICI / "echantillon", racine)
    wb = racine / "Worldbuilding"
    (wb / "Concepts 21120a9fc3ca81aa8000000000000000_all.csv").write_text("Nom,Catégories\n", encoding="utf-8")
    (wb / "Concepts").mkdir()
    (wb / "Concepts" / f"À revoir {ID_A_REVOIR}.md").write_text("# À revoir\n", encoding="utf-8")
    egypte = wb / "Factions" / "Egypte 21220a9fc3ca801d9bdbd0e57901f7b4.md"
    texte = egypte.read_text(encoding="utf-8")
    texte = texte.replace("Catégories: ", f"Catégories: À revoir (../../Concepts/%C3%80%20revoir%20{ID_A_REVOIR}.md), ", 1)
    egypte.write_text(texte, encoding="utf-8")
    c = ouvrir(":memory:")
    importer(c, Export(racine))
    return c


def _a_revoir(cx):
    return [r[0] for r in cx.execute(
        "SELECT DISTINCT c.objet_id FROM classement c JOIN terme t ON t.id = c.terme_id WHERE t.libelle = 'À revoir'")]


def test_import_fiche_a_revoir_est_a_relire(cx):
    fiches = _a_revoir(cx)
    assert fiches  # l'échantillon en a
    etats = {cx.execute("SELECT etat_redaction FROM objet WHERE id=?", (o,)).fetchone()[0] for o in fiches}
    assert etats == {"à relire"}
    autres = cx.execute("SELECT count(*) FROM objet WHERE etat_redaction = 'à relire'").fetchone()[0]
    assert autres == len(fiches)  # les autres restent « validée »


def test_base_existante_accordee_avec_historique(cx):
    from omnipotent.organisation import accorder_etats
    fiches = _a_revoir(cx)
    cx.execute("UPDATE objet SET etat_redaction = 'validée'")  # comme avant ce changement
    assert accorder_etats(cx, CONFIG["etat_selon_categorie"]) == len(fiches)
    o = fiches[0]
    assert cx.execute("SELECT etat_redaction FROM objet WHERE id=?", (o,)).fetchone()[0] == "à relire"
    h = ed.historique(cx, o, 1)[0]
    assert h["auteur"] == "import" and h["resume"] == "état : validée → à relire"
    assert accorder_etats(cx, CONFIG["etat_selon_categorie"]) == 0  # déjà fait


def test_raison_a_revoir_dans_la_fiche(cx):
    o = _a_revoir(cx)[0]
    ed.Edition(cx, "Claude").modifier(o, note="Texte.\n\n## À revoir\n\n- date de fin non lue\n\n## Ancienne note\n\nVieux.")
    f = ed.fiche(cx, o)
    assert f["a_revoir"] == "- date de fin non lue"
    assert f["note_sans_a_revoir"] == "Texte.\n\n## Ancienne note\n\nVieux."  # pas répétée dans la note
    assert ed.section_a_revoir("Sans section") == ("", "Sans section")


def test_interface_montre_la_raison():
    js = "".join(p.read_text(encoding="utf-8") for p in (ICI.parent / "omnipotent" / "statique" / "assets").glob("*.js"))
    assert "a_revoir" in js
