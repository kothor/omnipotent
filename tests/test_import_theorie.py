"""Import de la base « Théorie politique » (export oublié) : modèles, brouillons, sous-pages (fiches inventées)."""

import pytest

from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer, oid
from tests.test_import_complet import ecrire_csv

T = "Théorie politique"
H = {  # identifiants Notion inventés
    "lecture": "1a" * 16, "historique": "2b" * 16, "concept": "3c" * 16, "brouillon": "4d" * 16,
    "souspage": "5e" * 16, "petite": "6f" * 16, "tableau": "7a" * 16, "ligne": "8b" * 16, "evenement": "9c" * 16,
}
COLS = ["Nom", "Concepts liés directement", "Description", "Niveau de compréhension", "Type",
        "Épisodes historiques"]


def md(chemin, titre, texte=""):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(f"# {titre}\n\n{texte}", encoding="utf-8")


def episode(ident):
    return f"Guerre de Velor (https://app.notion.com/p/Guerre-de-Velor-{ident}?pvs=21)"


@pytest.fixture
def exports(tmp_path):
    # premier export, déjà importé : une page d'Histoire
    h = tmp_path / "histoire"
    ecrire_csv(h / ("Histoire " + "2" * 32 + "_all.csv"), ["Nom", "Type", "ID"],
               [["Guerre de Velor", "Guerre", H["evenement"]]])
    md(h / "Histoire" / f"Guerre de Velor {H['evenement']}.md", "Guerre de Velor", f"Type: Guerre\nID: {H['evenement']}\n")
    # export oublié : la base Théorie politique, ses sous-pages et une base intégrée
    t = tmp_path / "theorie"
    ecrire_csv(t / (T + " " + "9" * 32 + "_all.csv"), COLS, [
        ["Lire Tamu", "", "", "", "Fiche de lecture", ""],
        ["Cycle de Velor", "", "", "Certitude", "Théorie historique", episode(H["evenement"])],
        # mention d'une page dans un texte : chemin en « .csv » dans le CSV, en « .md » dans la page
        ["Zorrisme", "", f"Voir Cycle (Th%C3%A9orie%20politique/Cycle%20de%20Velor%20{H['historique']}.csv)", "",
         "Concepts", ""],
        ["Notes en vrac", "", "", "", "Brouillons", ""],
    ])
    b = t / T
    md(b / f"Lire Tamu {H['lecture']}.md", "Lire Tamu", "Type: Fiche de lecture\n")
    md(b / f"Cycle de Velor {H['historique']}.md", "Cycle de Velor",
       f"Niveau de compréhension: Certitude\nType: Théorie historique\nÉpisodes historiques: {episode(H['evenement'])}\n")
    md(b / f"Zorrisme {H['concept']}.md", "Zorrisme",
       f"Description: Voir Cycle (Cycle%20de%20Velor%20{H['historique']}.md)\nType: Concepts\n")
    md(b / f"Notes en vrac {H['brouillon']}.md", "Notes en vrac",
       f"Type: Brouillons\n\n[Idée](Notes%20en%20vrac/Id%C3%A9e%20{H['souspage']}.md)\n")
    md(b / "Notes en vrac" / f"Idée {H['souspage']}.md", "Idée", "Une idée.")
    md(b / "Notes en vrac" / "Idée" / f"Petite idée {H['petite']}.md", "Petite idée", "Plus petite.")
    # base intégrée dans une sous-page : ses lignes sont un dossier plus bas, sans page pour ce dossier
    ecrire_csv(b / "Lire Tamu" / ("Décomptes " + "8" * 32 + "_all.csv"), ["Nom", "Type", "Pays"],
               [["Disette de Kelu", "Famine", "Velor"]])
    md(b / "Lire Tamu" / f"Décomptes {H['tableau']}.md", "Décomptes")
    md(b / "Lire Tamu" / "Décomptes" / "Décomptes" / f"Disette de Kelu {H['ligne']}.md", "Disette de Kelu",
       "Type: Famine\nPays: Velor\n")
    return h, t


def fiche(cx, cle):
    return cx.execute("SELECT t.code, coalesce(p.code, ''), o.etat_redaction FROM objet o "
                      "JOIN type t ON t.objet_id=o.type_id LEFT JOIN type p ON p.objet_id=t.parent_id "
                      "WHERE o.id=?", (oid(H[cle]),)).fetchone()


def mere(cx, cle):
    r = cx.execute("SELECT cible_id FROM relation WHERE source_id=? AND type_relation_id=?",
                   (oid(H[cle]), f"rel:{T}:Page mère")).fetchone()
    return r and r[0]


@pytest.fixture
def base(exports):
    h, t = exports
    cx = ouvrir()
    importer(cx, Export(h))
    rapport = importer(cx, Export(t), date_export="2026-12-14")  # l'export oublié seul, après coup
    return cx, rapport


def test_modeles_selon_la_colonne_type(base):
    cx, _ = base
    assert tuple(fiche(cx, "lecture")) == ("Fiche de lecture", "", "validée")  # modèle à part
    assert tuple(fiche(cx, "historique")) == ("Théorie historique", T, "validée")
    assert tuple(fiche(cx, "concept")) == ("Concept politique", T, "validée")


def test_brouillons_et_sous_pages(base):
    cx, _ = base
    assert tuple(fiche(cx, "brouillon")) == (T, "", "brouillon")
    assert tuple(fiche(cx, "souspage")) == (T, "", "brouillon")
    assert mere(cx, "souspage") == oid(H["brouillon"])
    assert mere(cx, "petite") == oid(H["souspage"])
    assert mere(cx, "brouillon") is None  # une ligne de la base n'a pas de page mère
    libelles = cx.execute("SELECT libelle, libelle_inverse FROM type_relation WHERE id=?",
                          (f"rel:{T}:Page mère",)).fetchone()
    assert tuple(libelles) == ("Page mère", "Sous-pages")


def test_ligne_de_base_integree(base):
    cx, _ = base
    # la colonne « Type » d'une base intégrée n'est pas un sous-modèle (pas de modèle « Famine »)
    assert tuple(fiche(cx, "ligne")) == (T, "", "brouillon")
    assert not cx.execute("SELECT 1 FROM type WHERE code='Famine'").fetchone()
    assert mere(cx, "ligne") == oid(H["tableau"])
    valeur = cx.execute("SELECT v.texte FROM valeur v JOIN champ c ON c.id=v.champ_id "
                        "WHERE v.objet_id=? AND c.code='Type'", (oid(H["ligne"]),)).fetchone()
    assert valeur[0] == "Famine"


def test_lien_vers_une_fiche_deja_importee(base):
    cx, rapport = base
    assert rapport.resume()["liens_non_resolus"] == 0
    cible = cx.execute("SELECT cible_id FROM relation WHERE source_id=? AND type_relation_id=?",
                       (oid(H["historique"]), f"rel:{T}:Épisodes historiques")).fetchone()
    assert cible[0] == oid(H["evenement"])


def test_source_datee_et_comparaison(base, exports):
    from omnipotent.notion.comparer import comparer
    cx, _ = base
    source = cx.execute("SELECT source_id FROM citation WHERE cible_id=? AND role='provenance'",
                        (oid(H["lecture"]),)).fetchone()[0]
    assert source == "source:export-notion-2026-12-14"
    assert comparer(cx, Export(exports[1])).manques() == 0
