"""Import sans perte : tout ce que contient l'export Notion arrive dans la base (fiches inventées)."""

import csv
import io
import subprocess
import sys

import pytest

from omnipotent.base import ouvrir
from omnipotent.notion.export import Export, analyser_page
from omnipotent.notion.importer import importer, oid
from omnipotent.notion.sources import extraire_sources

H = {  # identifiants Notion inventés
    "pers": "a1" * 16, "naiss": "b2" * 16, "humain": "c3" * 16, "orphelin": "d4" * 16, "region": "e5" * 16,
    "parent": "f6" * 16, "ticket": "a7" * 16, "carte": "b8" * 16, "souspage": "c9" * 16, "lieu": "da" * 16,
}
COLS = {
    "Personnages": ["Nom", "Notes", "Espèce", "Naissance"],
    "Histoire": ["Nom", "Type", "Notes", "Année", "Année 1 (365)", "Année 2 (365)", "Mois 2", "Jour 2", "ID",
                 "Personnages"],
    "Biologie": ["Nom", "Notes"],
    "Géographie": ["Nom", "Type", "Élément parent"],
    "Faire": ["Nom", "Notes", "État"],
}


def lien(titre, base, ident):
    return f"{titre} (../Worldbuilding/{base}/{titre.replace(' ', '%20')}%20{ident}.md)"


def ecrire_csv(chemin, entete, lignes):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    f = io.StringIO()
    csv.writer(f, lineterminator="\n").writerows([entete] + lignes)
    chemin.write_text(f.getvalue(), encoding="utf-8")


def page(dossier, base, titre, ident, texte, racine=False):
    chemin = dossier / "Worldbuilding" / (f" {ident}.md" if racine else f"{base}/{titre} {ident}.md")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(f"# {titre}\n\n{texte}", encoding="utf-8")


@pytest.fixture
def export(tmp_path):
    d = tmp_path / "complet"
    w = d / "Worldbuilding"
    ecrire_csv(w / ("Personnages " + "1" * 32 + "_all.csv"), COLS["Personnages"], [
        ["Doma Kelu", "Premier paragraphe.\n\nSecond paragraphe.", lien("Humain", "Biologie", H["humain"]),
         lien("Naissance de Doma Kelu", "Histoire", H["naiss"])],
        ["Riso Vaneb", "", lien("Humain", "Biologie", H["humain"]), ""],  # ligne sans page .md
    ])
    ecrire_csv(w / ("Histoire " + "2" * 32 + "_all.csv"), COLS["Histoire"], [
        ["Naissance de Doma Kelu", "Événement ponctuel", "", "1901", "1901", "1902", "", "3", H["naiss"],
         lien("Doma Kelu", "Personnages", H["pers"])],
    ])
    ecrire_csv(w / ("Biologie " + "3" * 32 + "_all.csv"), COLS["Biologie"], [["Humain", ""]])
    ecrire_csv(w / ("Géographie " + "4" * 32 + "_all.csv"), COLS["Géographie"], [
        ["Plaine Zorra", "Région", ""], ["<>", "Région", lien("Plaine Zorra", "Géographie", H["lieu"])]])
    ecrire_csv(w / ("Faire " + "5" * 32 + "_all.csv"), COLS["Faire"], [["Projet Tamu", "", "À revoir"]])
    # une note sur deux paragraphes : les propriétés qui la suivent restent des propriétés
    page(d, "Personnages", "Doma Kelu", H["pers"],
         "Notes: Premier paragraphe.\n\nSecond paragraphe.\nEspèce: " + lien("Humain", "Biologie", H["humain"])
         + "\nNaissance: " + lien("Naissance de Doma Kelu", "Histoire", H["naiss"]) + "\n\nCorps de la page.\n\n"
         "## Sources\n\n1. [Wikipédia, Siège](https://fr.wikipedia.org/wiki/Si%C3%A8ge_(1945)) — « Texte cité ». "
         "Établit le siège.\n")
    page(d, "Histoire", "Naissance de Doma Kelu", H["naiss"],
         "Type: Événement ponctuel\nAnnée: 1901 → 1902\nAnnée 2 (365): 1902\nJour 2: 3\nID: " + H["naiss"]
         + "\nPersonnages: " + lien("Doma Kelu", "Personnages", H["pers"]) + "\n")
    page(d, "Biologie", "Humain", H["humain"], "")
    page(d, "Géographie", "Plaine Zorra", H["lieu"], "Type: Région\n")
    # titre fait de signes interdits : Notion range la page à la racine, sans nom
    page(d, "Géographie", "<>", H["region"], "Type: Région\nÉlément parent: "
         + lien("Plaine Zorra", "Géographie", H["lieu"]) + "\n", racine=True)
    page(d, "Faire", "Projet Tamu", H["ticket"], "État: À revoir\n")
    # second export : la base Faire seule, avec une sous-page et une base intégrée (glossaire)
    f = tmp_path / "faire"
    ecrire_csv(f / ("Faire " + "5" * 32 + "_all.csv"), COLS["Faire"], [["Projet Tamu", "", "À revoir"]])
    ecrire_csv(f / "Faire" / "Projet Tamu" / ("Glossaire " + "6" * 32 + ".csv"), ["Nom", "Types", "Synonymes"],
               [["Carte Vole", "Entité", "Volante"]])
    (f / "Faire" / "Projet Tamu").mkdir(parents=True, exist_ok=True)
    (f / "Faire" / f"Projet Tamu {H['ticket']}.md").write_text("# Projet Tamu\n\nÉtat: À revoir\n", encoding="utf-8")
    (f / "Faire" / "Projet Tamu" / f"Carte Vole {H['carte']}.md").write_text(
        "# Carte Vole\n\nTypes: Entité\nSynonymes: Volante\n\nTexte de la carte.", encoding="utf-8")
    (f / "Faire" / "Projet Tamu" / f"Brouillon {H['souspage']}.md").write_text(
        "# Brouillon\n\nIdées en vrac.", encoding="utf-8")
    return d, f


def test_note_sur_plusieurs_paragraphes():
    texte = ("# Doma Kelu\n\nNotes: Un.\n\nDeux.\nEspèce: Humain (x)\n\n## Sources\n\nÉspèce: pas une propriété")
    p = analyser_page("x" * 32, "Personnages", "c", texte, COLS["Personnages"])
    assert p.proprietes == {"Notes": "Un.\n\nDeux.", "Espèce": "Humain (x)"}
    assert p.corps.startswith("## Sources")


def test_lien_de_source_avec_parentheses():
    _note, entrees = extraire_sources("## Sources\n\n1. [Siège](https://fr.wikipedia.org/wiki/Si%C3%A8ge_(1945)) "
                                      "— « Cité ».\n")
    assert entrees[0].url == "https://fr.wikipedia.org/wiki/Si%C3%A8ge_(1945)"


def test_deux_exports_et_pages_oubliees(export):
    complet, faire = export
    pages = {p.titre: p for p in Export(complet, faire).pages()}
    # sous-pages du second export, sans doublon de la page commune
    assert {"Carte Vole", "Brouillon"} <= set(pages)
    assert sum(1 for p in Export(complet, faire).pages() if p.titre == "Projet Tamu") == 1
    # colonnes d'une base intégrée : propriétés, pas texte
    assert pages["Carte Vole"].proprietes == {"Types": "Entité", "Synonymes": "Volante"}
    assert pages["Carte Vole"].corps == "Texte de la carte."
    # page au titre interdit, rangée à la racine : retrouvée dans sa base
    assert pages["<>"].base == "Géographie" and pages["<>"].notion_id == H["region"]
    # ligne de CSV sans page .md
    assert pages["Riso Vaneb"].base == "Personnages" and "Humain" in pages["Riso Vaneb"].proprietes["Espèce"]


def test_import_complet_et_comparaison(export):
    from omnipotent.notion.comparer import comparer
    complet, faire = export
    cx = ouvrir()
    importer(cx, Export(complet, faire))
    titres = {r[0] for r in cx.execute("SELECT texte FROM nom")}
    assert {"Carte Vole", "Brouillon", "<>", "Riso Vaneb"} <= titres
    doma = oid(H["pers"])
    lies = {r[0] for r in cx.execute("SELECT cible_id FROM relation WHERE source_id=?", (doma,))}
    assert oid(H["humain"]) in lies
    note = cx.execute("SELECT markdown FROM note WHERE objet_id=?", (doma,)).fetchone()[0]
    assert "Espèce" not in note and "Corps de la page." in note
    url = cx.execute("SELECT localisation FROM citation WHERE cible_id=? AND role='confirme'", (doma,)).fetchone()[0]
    assert url.endswith("_(1945)")
    jour = cx.execute("SELECT v.nombre FROM valeur v JOIN champ c ON c.id=v.champ_id WHERE v.objet_id=? "
                      "AND c.code='Jour 2'", (oid(H["naiss"]),)).fetchone()
    assert jour[0] == 3
    assert comparer(cx, Export(complet, faire)).manques() == 0


def test_comparaison_signale_ce_qui_manque(export):
    from omnipotent.notion.comparer import comparer
    complet, faire = export
    cx = ouvrir()
    importer(cx, Export(complet))  # sans le second export
    cx.execute("DELETE FROM relation WHERE source_id=? OR cible_id=?", (oid(H["pers"]), oid(H["pers"])))
    r = comparer(cx, Export(complet, faire))
    assert any("Carte Vole" in x for x in r.ecarts["Fiche absente"])
    assert any("Doma Kelu" in x and "Humain" in x for x in r.ecarts["Lien manquant"])
    assert "Carte Vole" in r.markdown()


def test_reimport_retire_les_sources_qui_ne_servent_plus(export):
    complet, _faire = export
    cx = ouvrir()
    importer(cx, Export(complet))
    cx.execute("INSERT INTO objet (id, type_id) VALUES ('source:ancienne', 'type:Page web')")
    cx.execute("INSERT INTO nom (objet_id, texte) VALUES ('source:ancienne', 'https://x.org/coupee_(1945')")
    r = importer(cx, Export(complet))
    assert not cx.execute("SELECT 1 FROM objet WHERE id='source:ancienne'").fetchone()
    assert r.sources_retirees == 1


def test_commande_comparer(export, tmp_path):
    complet, faire = export
    base = tmp_path / "b.db"
    lancer = [sys.executable, "-m", "omnipotent", "--base", str(base)]
    subprocess.run([*lancer, "importer", str(complet), str(faire), "--rapport", str(tmp_path / "r.md")], check=True)
    fini = subprocess.run([*lancer, "comparer", str(complet), str(faire), "--rapport", str(tmp_path / "c.md")],
                          capture_output=True, text=True, check=False)
    assert fini.returncode == 0, fini.stdout + fini.stderr
    assert "rien ne manque" in (tmp_path / "c.md").read_text(encoding="utf-8")
