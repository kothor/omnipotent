"""TNR : l'import de l'échantillon doit donner exactement l'instantané de référence.

Après un changement voulu, régénérer l'instantané avec
``MAJ_INSTANTANE=1 pytest tests/test_import.py`` et le relire dans la pull request.
"""

import json
import os
from pathlib import Path

from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
INSTANTANE = ICI / "instantanes" / "import-echantillon.json"
TABLES = ["objet", "nom", "note", "valeur", "classement", "relation", "citation", "terme", "type",
          "champ", "type_relation", "historique"]


def photographier(cx, rapport) -> dict:
    def titre(o):
        r = cx.execute("SELECT texte FROM nom WHERE objet_id=? AND sorte='principal'", (o,)).fetchone()
        return r[0] if r else o
    relations = sorted(
        f"{titre(r['source_id'])} | {r['libelle']} | {titre(r['cible_id'])}"
        for r in cx.execute("SELECT r.source_id, r.cible_id, t.libelle FROM relation r "
                            "JOIN type_relation t ON t.id = r.type_relation_id"))
    dates = sorted(
        f"{titre(r[0])} | {r[1]} | {r[2]} {r[3]} {r[4]}"
        for r in cx.execute("SELECT v.objet_id, c.code, v.date_giga, v.date_reste, v.date_precision "
                            "FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE c.nature = 'date'"))
    return {
        "rapport": rapport.resume(),
        "comptes": {t: cx.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES},
        "types": sorted(r[0] for r in cx.execute("SELECT code FROM type")),
        "types_relation": sorted(f"{r[0]} / {r[1]} / sym={r[2]}" for r in cx.execute(
            "SELECT libelle, libelle_inverse, symetrique FROM type_relation")),
        "relations": relations,
        "dates": dates,
    }


def test_import_echantillon_conforme_a_l_instantane():
    cx = ouvrir()
    photo = photographier(cx, importer(cx, Export(ICI / "echantillon")))
    if os.environ.get("MAJ_INSTANTANE"):
        INSTANTANE.write_text(json.dumps(photo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    attendu = json.loads(INSTANTANE.read_text(encoding="utf-8"))
    for cle in attendu:
        assert photo[cle] == attendu[cle], f"écart sur « {cle} »"


def test_reimport_sans_doublon():
    cx = ouvrir()
    importer(cx, Export(ICI / "echantillon"))
    avant = {t: cx.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES if t != "historique"}
    importer(cx, Export(ICI / "echantillon"))
    apres = {t: cx.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES if t != "historique"}
    assert avant == apres


def test_reimport_preserve_les_modifications_de_l_appli():
    cx = ouvrir()
    importer(cx, Export(ICI / "echantillon"))
    o = cx.execute("SELECT o.id FROM objet o JOIN nom n ON n.objet_id=o.id "
                   "WHERE n.texte='Guerre civile russe'").fetchone()[0]
    cx.execute("UPDATE nom SET texte='Guerre civile russe (modifiée)' WHERE objet_id=?", (o,))
    cx.execute("INSERT INTO historique (auteur, table_nom, ligne_id, action) VALUES ('Kothor','objet',?,"
               "'modification')", (o,))
    rapport = importer(cx, Export(ICI / "echantillon"))
    assert cx.execute("SELECT texte FROM nom WHERE objet_id=?", (o,)).fetchone()[0].endswith("(modifiée)")
    assert len(rapport.preserves) == 1


def test_resultat_independant_de_l_ordre_des_fichiers(monkeypatch):
    """L'ordre de lecture des fichiers varie selon la machine : le résultat ne doit pas en dépendre."""
    cx1 = ouvrir()
    photo1 = photographier(cx1, importer(cx1, Export(ICI / "echantillon")))
    pages = Export.pages
    monkeypatch.setattr(Export, "pages", lambda self: reversed(list(pages(self))))
    cx2 = ouvrir()
    photo2 = photographier(cx2, importer(cx2, Export(ICI / "echantillon")))
    assert photo1 == photo2
