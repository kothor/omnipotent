"""« creer --fichier » et « modifier --fichier » (Kothor, 22/12) : tout un lot de fiches décrit dans un fichier, avec
leurs liens et leurs citations ; la phrase exacte est retrouvée dans le texte de la source. Et l'index de recherche
ne se parcourt plus en entier à chaque écriture d'une fiche qu'on vient de créer."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
URL = "https://exemple.org/greve"
TEXTE = """La grève d'essai est un arrêt de travail.[12] Elle commence le 3 mai 1901, quand J. Martin quitte l’usine.
Les ouvrières obtiennent la journée de dix heures. La grève s'arrête le 9 juin 1901.

Suites
Une enquête a lieu en 1901."""


@pytest.fixture
def dossier(tmp_path):
    cx = ouvrir(tmp_path / "t.db")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "import")
    e.creer("Lieu", "Ville d'essai")
    e.creer("Événement", "Ancienne grève", note="Une phrase déjà là. Une autre phrase.", champs={"début": "1890"})
    cx.close()
    (tmp_path / "greve.txt").write_text(TEXTE, encoding="utf-8")
    return tmp_path


def _cli(dossier, *args, ok=True):
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(dossier / "t.db"),
                        "--donnees", str(dossier / "sans-donnees"), *args],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert (r.returncode == 0) == ok, r.stderr + r.stdout
    return r.stdout + r.stderr


def _lot(dossier, *fiches, **plus):
    lot = {"sources": {"g": {"adresse": URL, "texte": "greve.txt", "localisation": "version 7"}},
           "commun": {"etat": "à relire"}, "fiches": list(fiches), **plus}
    (dossier / "lot.json").write_text(json.dumps(lot, ensure_ascii=False), encoding="utf-8")
    return str(dossier / "lot.json")


def _fiche(dossier, nom):
    cx = ouvrir(dossier / "t.db")
    try:
        return ed.fiche(cx, ed.resoudre(cx, nom))
    finally:
        cx.close()


def _nombre(dossier, table="objet"):
    cx = ouvrir(dossier / "t.db")
    try:
        return cx.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    finally:
        cx.close()


GREVE = {"type": "Événement", "nom": "Grève d'essai", "alias": ["Grande grève d'essai"],
         "note": "Les ouvrières obtiennent les dix heures.{{g: journée de dix heures => ten-hour day}} "
                 "Une enquête suit.{{g: une enquête a lieu}}",
         "proprietes": {"début": "1901-05-03 {{g: quand J. Martin quitte l'usine}}", "Géographie": "Ville d'essai"}}


def test_apercu_puis_creation_avec_liens_et_citations(dossier):
    lot, avant = _lot(dossier, GREVE), (_nombre(dossier), _nombre(dossier, "historique"))
    sortie = _cli(dossier, "creer", "--fichier", lot, "--journal", "-")
    assert "aperçu" in sortie and "1 créée(s), 0 modifiée(s) ; 1 lien(s), 3 citation(s)" in sortie
    assert (_nombre(dossier), _nombre(dossier, "historique")) == avant  # rien n'est écrit
    sortie = _cli(dossier, "creer", "--fichier", lot, "--appliquer", "--journal", "-")
    assert "fait" in sortie and "envoyer" in sortie
    f = _fiche(dossier, "Grande grève d'essai")
    assert f["note"] == "Les ouvrières obtiennent les dix heures.[^1] Une enquête suit.[^2]"
    assert f["etat_redaction"] == "à relire"
    c = f["citations"][0]
    assert (c["extrait"], c["traduction"], c["localisation"]) == (
        "Les ouvrières obtiennent la journée de dix heures.", "ten-hour day", "version 7")
    cx = ouvrir(dossier / "t.db")
    sur = ed.fiche(cx, f["id"])["citations_proprietes"]
    assert [x["extrait"] for x in sur] == ["Elle commence le 3 mai 1901, quand J. Martin quitte l’usine."]
    # une seule ligne d'historique, la création, avec la fiche complète
    h = cx.execute("SELECT action, apres FROM historique WHERE ligne_id = ?", (f["id"],)).fetchall()
    assert [x[0] for x in h] == ["création"] and "Grande grève" in h[0][1] and "[^2]" in h[0][1]
    # et la fiche se trouve par sa note, une seule fois dans l'index
    assert cx.execute("SELECT count(*) FROM recherche WHERE objet_id = ?", (f["id"],)).fetchone()[0] == 1
    assert f["id"] in [x["id"] for x in ed.chercher(cx, "enquete dix heures")]
    cx.close()


def test_les_fiches_du_lot_se_lient_entre_elles(dossier):
    lot = _lot(dossier,
               {**GREVE, "nom": "Première", "alias": [],
                "proprietes": {"début": "1901", "~Histoire:élément parent": [
                    {"type": "Événement", "nom": "Décrite sur place", "proprietes": {"début": "1902"}}, "Dernière"]}},
               {"type": "Événement", "nom": "Dernière", "proprietes": {"début": "1903"}})
    assert "3 créée(s)" in _cli(dossier, "creer", "--fichier", lot, "--appliquer", "--journal", "-")
    cx = ouvrir(dossier / "t.db")
    premiere = ed.resoudre(cx, "Première")
    assert {ed.nom_principal(cx, r[0]) for r in cx.execute("SELECT source_id FROM relation WHERE cible_id = ?",
                                                          (premiere,))} == {"Décrite sur place", "Dernière"}
    cx.close()


def test_toutes_les_erreurs_d_un_coup_et_rien_d_ecrit(dossier):
    lot = _lot(dossier, GREVE,
               {"type": "Événement", "nom": "B", "note": "x{{g: absent du texte}}"},
               {"type": "Événement", "nom": "C", "note": "x{{g: la grève}} y{{g: jamais dit}}",
                "proprietes": {"début": "pas une date"}},
               {"type": "Événement", "nom": "D", "proprietes": {"Géographie": "Nulle part"}},
               {"type": "Inconnu", "nom": "E"},
               {"type": "Événement", "nom": "ancienne greve"},
               {"type": "Événement", "nom": "F", "notte": "x"}, "pas une fiche")
    avant = _nombre(dossier)
    sortie = _cli(dossier, "creer", "--fichier", lot, "--appliquer", "--journal", "-", ok=False)
    assert "7 erreur(s), rien n'est écrit" in sortie
    for attendu in ("introuvable dans le texte", "dans 2 phrases du texte",
                    "en donner plus", "| La grève s'arrête le 9 juin 1901.", "jamais dit", "pas une date", "Nulle part", "type inconnu",
                    "existe déjà", "clé inconnue notte", "fiche n° 8"):
        assert attendu in sortie, attendu
    assert _nombre(dossier) == avant


def test_modifier_des_fiches_existantes(dossier):
    cx = ouvrir(dossier / "t.db")
    e = ed.Edition(cx, "import")
    o = ed.resoudre(cx, "Ancienne grève")
    e.citer(o, ["https://exemple.org/autre"], passage="Une phrase déjà là.")
    cx.close()
    lot = _lot(dossier, {"fiche": "Ancienne grève", "passages": ["Une phrase déjà là.{{g: journée de dix heures}}"],
                         "ajout_note": "Ajout.{{g: une enquête}}", "proprietes": {"début": "1890 {{g: 3 mai 1901}}"},
                         "etat": "à relire"})
    assert "0 créée(s), 1 modifiée(s) ; 0 lien(s), 3 citation(s)" in _cli(
        dossier, "modifier", "--fichier", lot, "--appliquer", "--journal", "-")
    f = _fiche(dossier, o)
    assert f["note"] == "Une phrase déjà là.[^1][^3] Une autre phrase.\n\nAjout.[^2]"
    assert f["etat_redaction"] == "à relire" and len(f["citations_proprietes"]) == 1
    cx = ouvrir(dossier / "t.db")
    assert cx.execute("SELECT count(*) FROM historique WHERE ligne_id = ? AND auteur = 'Claude'", (o,)).fetchone()[0] == 1
    cx.close()


def test_homonymes_departages_ou_signales(dossier):
    cx = ouvrir(dossier / "t.db")
    e = ed.Edition(cx, "import")
    ville = ed.resoudre(cx, "Ville d'essai")
    e.creer("Page web", "Ville d'essai")
    cx.close()
    lot = _lot(dossier, {**GREVE, "proprietes": {"Géographie": "Ville d'essai", "début": "1901"}})
    _cli(dossier, "creer", "--fichier", lot, "--appliquer", "--journal", "-")  # une source n'est jamais visée par erreur
    cx = ouvrir(dossier / "t.db")
    assert cx.execute("SELECT 1 FROM relation WHERE source_id = ? AND cible_id = ?",
                      (ed.resoudre(cx, "Grève d'essai"), ville)).fetchone()
    ed.Edition(cx, "import").creer("Lieu", "Ville d'essai")
    cx.close()
    lot = _lot(dossier, {"type": "Événement", "nom": "Autre", "proprietes": {"Géographie": "Ville d'essai"}})
    assert "désigne plusieurs fiches" in _cli(dossier, "creer", "--fichier", lot, "--journal", "-", ok=False)


def test_source_sans_texte_signalee_et_proprietes_des_sources(dossier):
    cx = ouvrir(dossier / "t.db")
    champ = cx.execute("SELECT libelle FROM champ WHERE type_id = 'type:Source' AND nature = 'texte' "
                       "AND code != 'url'").fetchone()
    cx.close()
    commun = {"sources": {"proprietes": {champ[0]: "valeur d'essai"}}} if champ else {}
    lot = _lot(dossier, {"type": "Événement", "nom": "G", "note": "x{{h: tel quel}}", "proprietes": {"début": "1901"}},
               sources={"h": "https://exemple.org/h"}, commun=commun)
    assert "1 extrait(s) non vérifié(s)" in _cli(dossier, "creer", "--fichier", lot, "--appliquer", "--journal", "-")
    assert _fiche(dossier, "G")["citations"][0]["extrait"] == "tel quel"


def test_fichier_se_donne_seul(dossier):
    lot = _lot(dossier, GREVE)
    assert "se donne seul" in _cli(dossier, "modifier", "--fichier", lot, "--etat", "validée", ok=False)
    assert "donner le type et le nom" in _cli(dossier, "creer", ok=False)


def test_extrait_phrase_entiere():
    from omnipotent.extraits import AUTOUR, ErreurExtrait, Texte
    t = Texte(TEXTE)
    assert t.extrait("est un arrêt") == "La grève d'essai est un arrêt de travail."
    assert t.extrait("dix heures. la grève s’arrête").endswith("La grève s'arrête le 9 juin 1901.")
    assert t.extrait("obtiennent … dix heures") == "obtiennent la journée de dix heures"
    with pytest.raises(ErreurExtrait, match="aucun passage"):
        t.extrait("dix heures … obtiennent")
    with pytest.raises(ErreurExtrait):
        t.extrait("jamais écrit")
    # le même passage écrit deux fois : ces mots seuls, sans erreur
    assert Texte("La loi de 1898 passe. Texte de la loi de 1898 sur le site.").extrait("la loi … 1898") == "La loi de 1898"
    assert Texte("The act (Pub. L. 88-352) is a law. It passed.").extrait("88") == "The act (Pub. L. 88-352) is a law."
    long = Texte("Début " + "mot " * 400 + "ICI " + "suite " * 400 + "fin.").extrait("ICI")
    assert long.startswith("…") and long.endswith("…") and " ICI " in long and len(long) <= 2 * AUTOUR + 10


def test_index_de_recherche_sans_parcours_pour_une_fiche_creee(dossier):
    cx = ouvrir(dossier / "t.db")
    e, vues = ed.Edition(cx, "Claude"), []
    cx.set_trace_callback(vues.append)
    o = e.creer("Événement", "Neuve", note="Une phrase.", champs={"début": "1901"})
    e.citer(o, [URL], passage="Une phrase.")
    cx.set_trace_callback(None)
    assert not [v for v in vues if v.startswith("DELETE FROM recherche WHERE objet_id")]
    # ligne retirée par ailleurs (transaction annulée, autre connexion) : pas de doublon
    ed.Edition(cx, "Claude").modifier(o, ajout_note="Suite.")
    e.modifier(o, ajout_note="Fin.")
    assert cx.execute("SELECT count(*) FROM recherche WHERE objet_id = ?", (o,)).fetchone()[0] == 1
    cx.close()


def test_citation_d_un_pdf_donne_sa_page(dossier):
    (dossier / "greve.txt").write_text(
        "Une préface.\n\n## Page 11\n\nLa grève commence le 3 mai. Répétée.\n\n"
        "## Page 12\n\nElle finit le 9 juin. Répétée.", encoding="utf-8")
    lot = _lot(dossier, {"type": "Événement", "nom": "Grève d'essai",
                         "note": "Début.{{g: 3 mai}} Fin.{{g: finit … 9 juin}} Deux pages.{{g: Répétée}} Avant.{{g: préface}}",
                         "proprietes": {"Géographie": ["Ville d'essai {{g: 9 juin}}"]}})
    _cli(dossier, "creer", "--fichier", lot, "--appliquer", "--journal", "-")
    cx = ouvrir(dossier / "t.db")
    lues = dict(cx.execute("SELECT extrait, localisation FROM citation WHERE extrait IS NOT NULL AND extrait != ''"))
    cx.close()
    assert lues["La grève commence le 3 mai."] == "version 7, page 11 du PDF"
    assert lues["finit le 9 juin"] == lues["Elle finit le 9 juin."] == "version 7, page 12 du PDF"
    assert lues["Répétée."] == lues["Une préface."] == "version 7"
