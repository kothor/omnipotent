"""« modifier » et « supprimer » visent une fiche, ou toutes celles d'un filtre : une seule commande pour une
fiche et pour beaucoup (elles remplacent « reclasser » et « supprimer-masse »)."""

import csv
import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import masse
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def chemin(tmp_path):
    cx = ouvrir(tmp_path / "t.db")
    importer(cx, Export(ICI / "echantillon"))
    cx.execute("INSERT INTO axe (id, code, libelle) VALUES ('axe:essai', 'essai', 'Essai')")
    for t in ("Vieux", "Neuf", "Autre"):
        cx.execute("INSERT INTO terme (id, axe_id, libelle) VALUES (?, 'axe:essai', ?)", (f"terme:essai:{t}", t))
    cx.commit()
    cx.close()
    return tmp_path / "t.db"


def _factions(cx):
    return [r[0] for r in cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id "
                                     "WHERE t.code = 'Faction' AND o.supprime_le IS NULL ORDER BY o.id")]


def _cli(chemin, *args, ok=True):
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(chemin),
                        "--donnees", str(chemin.parent / "sans-donnees"), *args],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert (r.returncode == 0) == ok, r.stderr + r.stdout
    return r.stdout + r.stderr


def test_modifier_sans_fiche_vise_le_filtre_apercu_puis_appliquer(chemin):
    cx = ouvrir(chemin)
    deja = _factions(cx)[0]
    ed.Edition(cx, "import").modifier(deja, etat="brouillon")
    cx.close()
    j = str(chemin.parent / "j")
    sortie = _cli(chemin, "modifier", "--type", "Faction", "--etat", "brouillon", "--journal", j)
    assert "aperçu" in sortie and "69 changement(s) sur 69 fiche(s)" in sortie  # celle qui l'est déjà : pas comptée
    cx = ouvrir(chemin)
    assert cx.execute("SELECT count(*) FROM objet WHERE etat_redaction='brouillon'").fetchone()[0] == 1
    cx.close()
    sortie = _cli(chemin, "modifier", "--type", "Faction", "--etat", "brouillon", "--appliquer", "--journal", j)
    assert "fait" in sortie and "envoyer" in sortie
    cx = ouvrir(chemin)
    assert {r[0] for r in cx.execute("SELECT etat_redaction FROM objet o WHERE o.id IN "
                                     f"({','.join('?' * 70)})", _factions(cx))} == {"brouillon"}
    autre = _factions(cx)[1]
    assert cx.execute("SELECT count(*) FROM historique WHERE ligne_id=? AND auteur='Claude'", (autre,)).fetchone()[0] == 1
    assert cx.execute("SELECT count(*) FROM historique WHERE ligne_id=? AND auteur='Claude'", (deja,)).fetchone()[0] == 0
    fait = next(p for p in (chemin.parent / "j").glob("*.tsv") if "apercu" not in p.name)
    assert len(list(csv.reader(fait.open(encoding="utf-8"), delimiter="\t"))) == 1 + 69


def test_remplacer_un_classement_garde_ses_dates(chemin):
    cx = ouvrir(chemin)
    a, b = _factions(cx)[:2]
    e = ed.Edition(cx, "import")
    e.modifier(a, classer=["essai:Vieux"])
    e.modifier(b, classer=["essai:Vieux", "essai:Neuf"])
    cx.execute("UPDATE classement SET debut_giga=0, debut_reste=1917 WHERE objet_id=? AND terme_id='terme:essai:Vieux'",
               (a,))
    cx.commit()
    bilan = masse.modifier(ed.Edition(cx, "Claude"), declasser=["essai:Vieux"], classer=["essai:Neuf"],
                           appliquer=True)
    assert bilan.compte == 2
    assert cx.execute("SELECT debut_reste FROM classement WHERE objet_id=? AND terme_id='terme:essai:Neuf'",
                      (a,)).fetchone()[0] == 1917
    assert [r[0] for r in cx.execute("SELECT terme_id FROM classement WHERE objet_id=? AND terme_id LIKE "
                                     "'terme:essai:%'", (b,))] == ["terme:essai:Neuf"]


def test_champs_note_et_source_sur_plusieurs_fiches(chemin):
    cx = ouvrir(chemin)
    e = ed.Edition(cx, "Claude")
    a, b = _factions(cx)[:2]
    f = masse.Filtre(ids=[a, b])
    bilan = masse.modifier(e, f, champs={"Devise": "Liberté"}, creer_champ=True, ajout_note="Vérifié.",
                           sources=["https://exemple.org/liste"], appliquer=True)
    assert bilan.fiches == 2 and not bilan.refus
    for o in (a, b):
        fiche = ed.fiche(cx, o)
        assert fiche["note"].endswith("Vérifié.")
        assert any(c["localisation"] == "https://exemple.org/liste" for c in fiche["citations"])
    # la même source n'est pas ajoutée deux fois ; retirer un champ qu'une fiche n'a pas n'est pas une faute
    c = _factions(cx)[2]
    deux = masse.modifier(e, masse.Filtre(ids=[a, c]), retirer_champs=["Devise"],
                          sources=["https://exemple.org/liste"], appliquer=True)
    assert deux.fiches == 2 and not deux.refus
    assert [x[3] for x in deux.lignes if x[0] == a] == ["retiré le champ Devise"]


def test_une_fiche_que_le_modele_refuse_est_sautee(chemin):
    cx = ouvrir(chemin)
    e = ed.Edition(cx, "Claude")
    a, b = _factions(cx)[:2]
    ed.Edition(cx, "import").modifier(b, classer=["essai:Autre"])
    e.limiter("Faction", {"axe:essai": 1})
    bilan = masse.modifier(e, masse.Filtre(ids=[a, b]), classer=["essai:Neuf"], appliquer=True)
    assert bilan.fiches == 1 and len(bilan.refus) == 1 and bilan.refus[0][0] == b
    assert cx.execute("SELECT count(*) FROM classement WHERE objet_id=? AND terme_id LIKE 'terme:essai:%'",
                      (b,)).fetchone()[0] == 1


def test_une_fiche_ou_un_filtre_pas_les_deux(chemin):
    sortie = _cli(chemin, "modifier", "Nestor Inexistant", "--type", "Faction", "--etat", "brouillon", ok=False)
    assert "--nouveau-type" in sortie
    sortie = _cli(chemin, "modifier", "--type", "Faction", "--nom", "X", ok=False)
    assert "--nom-contient" in sortie
    sortie = _cli(chemin, "modifier", "--etat", "brouillon", ok=False)
    assert "au moins un critère" in sortie


def test_changer_le_type_d_une_fiche_et_supprimer_par_filtre(chemin):
    cx = ouvrir(chemin)
    a = _factions(cx)[0]
    nom = ed.nom_principal(cx, a)
    cx.close()
    _cli(chemin, "modifier", a, "--nouveau-type", "Personnage")
    cx = ouvrir(chemin)
    assert ed.type_de(cx, a) == "Personnage"
    b = _factions(cx)[0]
    nom_b = ed.nom_principal(cx, b)
    cx.close()
    sortie = _cli(chemin, "supprimer", "--nom-contient", nom_b, "--journal", "-")
    assert "aperçu" in sortie
    _cli(chemin, "supprimer", "--nom-contient", nom_b, "--appliquer", "--journal", "-")
    cx = ouvrir(chemin)
    assert b in {r["id"] for r in ed.corbeille(cx)} and a not in {r["id"] for r in ed.corbeille(cx)}
    cx.close()
    _cli(chemin, "supprimer", nom)  # une fiche seule se supprime toujours par son nom


def test_les_anciennes_commandes_ont_disparu(chemin):
    aide = _cli(chemin, "-h")
    assert "reclasser" not in aide and "supprimer-masse" not in aide
