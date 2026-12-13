"""Calendriers déclaratifs : moteur (grégorien, julien, incomplet), stockage, saisie et affichage."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import calendriers as cal
from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser
from omnipotent.temps import SECONDES_PAR_JOUR as J
from omnipotent.temps import civil_depuis_jours, jours_depuis_1970

ICI = Path(__file__).parent
JULIEN = {"origine": "1970-01-14", "premiere_annee": 1970,
          "annee": {"jours": 365, "bissextile": [[4, 1]], "mois_bissextile": 2}, "mois": cal.MOIS_GREGORIENS}
IMPERIAL = {"origine": "-2400000000-01-01", "premiere_annee": 0, "libelle_annee": "An"}


def test_gregorien_declare_egal_au_calcul_de_reference():
    g = cal.gregorien()
    random.seed(1)
    for _ in range(5000):
        n = random.randint(-10**12, 10**12) if random.random() < 0.3 else random.randint(-800_000, 800_000)
        assert g.depuis_secondes(n * J) == civil_depuis_jours(n)
        assert g.en_secondes(*civil_depuis_jours(n)) == n * J


def test_julien():
    j = cal.Calendrier.depuis_definition("Julien", JULIEN)
    revolution = jours_depuis_1970(1917, 11, 7) * J
    assert j.afficher(revolution, "jour") == "25 octobre 1917"
    assert j.afficher(jours_depuis_1970(1582, 10, 15) * J, "jour") == "5 octobre 1582"
    assert j.analyser("1917-10-25") == (revolution, "jour")
    assert j.afficher(j.en_secondes(1900, 2, 29), "jour") == "29 février 1900"  # bissextile en julien
    with pytest.raises(cal.ErreurCalendrier):
        cal.gregorien().en_secondes(1900, 2, 29)
    # connue à l'année près : convertie depuis le milieu de l'année (le 1/1/1917 grégorien est en 1916 julien)
    assert j.afficher(jours_depuis_1970(1917, 1, 1) * J, "année") == "1917"


def test_calendrier_incomplet_compte_en_annees_terrestres():
    i = cal.Calendrier.depuis_definition("Impérial", IMPERIAL)
    assert i.incomplet
    assert i.afficher(jours_depuis_1970(-2400000000, 1, 1) * J, "année") == "An 0 (années terrestres)"
    assert i.afficher(jours_depuis_1970(-2857100000, 1, 1) * J, "année") == "An -457 100 000 (années terrestres)"
    with pytest.raises(cal.ErreurCalendrier, match="pas encore définis"):
        i.analyser("12-3")


def test_calendrier_invente_regulier():
    """Un calendrier libre : 10 mois de 36 jours, + 1 jour tous les 3 ans au dernier mois."""
    d = {"origine": "2000-01-01", "premiere_annee": 1, "libelle_annee": "Cycle",
         "annee": {"jours": 360, "bissextile": [[3, 1]], "mois_bissextile": 10},
         "mois": [[f"lune {i}", 36] for i in range(1, 11)]}
    c = cal.Calendrier.depuis_definition("Lunes", d)
    origine = jours_depuis_1970(2000, 1, 1) * J
    assert c.afficher(origine, "jour") == "1er lune 1 Cycle 1"
    assert c.afficher(origine + 360 * J, "jour") == "1er lune 1 Cycle 2"
    assert c.afficher(c.en_secondes(3, 10, 37), "jour") == "37 lune 10 Cycle 3"  # an 3 : 361 jours
    assert c.afficher(c.en_secondes(3, 10), "mois") == "lune 10 Cycle 3"
    with pytest.raises(cal.ErreurCalendrier, match="font 350 jours"):
        cal.Calendrier.depuis_definition("Faux", {**d, "mois": d["mois"][:-1] + [["court", 26]]})


def _univers(cx):
    """Univers > Univers réels > (Thanarchy, Terres) ; comme les concepts importés de Notion."""
    cx.execute("INSERT OR IGNORE INTO axe (id, code, libelle) VALUES ('axe:categories-notion', 'categories-notion', "
               "'Catégories (Notion)')")
    cx.execute("INSERT OR IGNORE INTO type_relation (id, code, libelle) VALUES ('tr:parent', "
               "'Concepts:élément parent', 'élément parent')")
    concept = cx.execute("SELECT objet_id FROM type WHERE code='Concept'").fetchone()[0]
    for nom in ("Univers", "Univers réels", "Thanarchy", "Terres"):
        cx.execute("INSERT INTO objet (id, type_id) VALUES (?,?)", ("c-" + nom, concept))
        cx.execute("INSERT INTO nom (objet_id, texte) VALUES (?,?)", ("c-" + nom, nom))
    for enfant, parent in (("Univers réels", "Univers"), ("Thanarchy", "Univers réels"), ("Terres", "Univers réels")):
        cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id) VALUES ('tr:parent',?,?)",
                   ("c-" + enfant, "c-" + parent))
    for nom in ("Univers réels", "Thanarchy", "Terres"):
        cx.execute("INSERT INTO terme (id, axe_id, libelle, objet_id) VALUES (?, 'axe:categories-notion', ?, ?)",
                   (f"terme:categories-notion:{nom}", nom, "c-" + nom))
    organiser(cx, CONFIG)


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    _univers(c)
    return c


def test_calendriers_des_univers_et_des_fiches(cx):
    e = ed.Edition(cx, "Kothor")
    e.calendrier("Julien", JULIEN, pour=["Univers réels"])
    e.calendrier("Impérial", IMPERIAL, pour=["Terres"], par_defaut=True)
    assert [c["nom"] for c in cal.lister(cx)] == ["Impérial", "Julien"]
    reel = ed.Edition(cx, "Kothor").creer("Événement", "Révolution", champs={"début": "Julien:1917-10-25"},
                                          classements=["univers:Univers réels"])
    f = ed.fiche(cx, reel)
    assert f["periode"]["debut"] == "1917-11-07"  # stocké tel quel (secondes), affiché en grégorien
    assert [d["texte"] for d in f["dates_calendriers"]["debut"]] == ["25 octobre 1917"]
    # l'encart montre la date une seule fois : l'interface l'affiche dans le calendrier actif (pas de
    # ligne « Date (Julien) » en plus)
    assert any(ligne["cache"].get("sorte") == "periode" for ligne in f["encart"])
    assert not any("Julien" in ligne["libelle"] for ligne in f["encart"])
    # un univers sans calendrier prend ceux de l'univers au-dessus : Thanarchy → Julien
    assert [c.nom for c in cal.de_l_univers(cx, "terme:categories-notion:Thanarchy")] == ["Julien"]
    terres = e.creer("Événement", "An 0", champs={"début": "Impérial:0"}, classements=["univers:Terres"])
    assert ed.fiche(cx, terres)["dates_calendriers"]["debut"][0]["texte"] == "An 0 (années terrestres)"
    # sans univers : grégorien
    assert cal.de_la_fiche(cx, ed.resoudre(cx, "Mort de Talike Panipo"))[0].nom == "Grégorien"
    with pytest.raises(ed.ErreurEdition, match="calendrier inconnu"):
        e.creer("Événement", "X", champs={"début": "Maya:12"})
    with pytest.raises(ed.ErreurEdition, match="illisible|positifs"):
        e.calendrier("Cassé", {"annee": {"jours": -3}})


def test_definition_modifiee_et_historisee(cx):
    e = ed.Edition(cx, "Kothor")
    o = e.calendrier("Impérial", IMPERIAL, pour=["Terres"])
    complet = {**IMPERIAL, "annee": {"jours": 400}, "mois": [["Lune", 400]]}
    assert e.calendrier("Impérial", complet) == o
    assert not cal.trouver(cx, "Impérial")[1].incomplet
    assert ed.historique(cx, o, 1)[0]["resume"].startswith("definition :")
    terres = cx.execute("SELECT objet_id FROM terme WHERE libelle='Terres'").fetchone()[0]
    assert "Impérial" in ed.historique(cx, terres, 1)[0]["resume"]  # lien ajouté sur la fiche de l'univers


def test_ligne_de_commande_et_api(tmp_path, capsys):
    base = tmp_path / "t.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    _univers(c)
    c.close()
    args = ["--base", str(base)]
    assert main([*args, "calendrier", "Julien", "--definition", json.dumps(JULIEN), "--pour", "Univers réels"]) == 0
    assert main([*args, "calendriers"]) == 0
    assert "Julien : Univers réels" in capsys.readouterr().out
    assert main([*args, "date", "Julien:1917-10-25"]) == 0
    sortie = capsys.readouterr().out
    assert "Grégorien : 7 novembre 1917" in sortie and "Julien : 25 octobre 1917" in sortie
    client = TestClient(creer_app(base, auteur="Kothor"))
    assert client.get("/api/calendriers").json()[0]["nom"] == "Julien"


def test_gregorien_declare_pas_en_double(tmp_path, capsys):
    """Le grégorien déclaré comme fiche (calendrier par défaut des Univers réels) ne s'affiche qu'une fois."""
    base = tmp_path / "t.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    _univers(c)
    c.close()
    args = ["--base", str(base)]
    assert main([*args, "calendrier", "Grégorien", "--definition", json.dumps(cal.GREGORIEN),
                 "--pour", "Univers réels", "--par-defaut"]) == 0
    assert main([*args, "calendrier", "Julien", "--definition", json.dumps(JULIEN), "--pour", "Univers réels"]) == 0
    capsys.readouterr()
    assert main([*args, "date", "1917-11-07"]) == 0
    sortie = capsys.readouterr().out
    assert sortie.count("Grégorien :") == 1 and "Julien : 25 octobre 1917" in sortie


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_calendrier_actif_dans_l_interface():
    """Le calendrier choisi en haut de l'écran : toutes les dates affichées (dateFr) y sont converties,
    avec le même moteur que le Python."""
    src = ICI.parent / "interface" / "src"
    script = (f"const c = await import({json.dumps((src / 'calendriers.js').as_uri())});"
              f"const f = await import({json.dumps((src / 'format.js').as_uri())});"
              "const r = [];"
              f"c.activerCalendrier('Julien', {json.dumps(JULIEN)});"
              "r.push(c.calendrierActif(), ...['1917-11-07', '1917', '1917-11', '1900-03-13'].map(f.dateFr));"
              f"c.activerCalendrier('Impérial', {json.dumps(IMPERIAL)});"
              "r.push(...['-2400000000', '1917-11-07', 'pas une date'].map(f.dateFr));"
              "c.activerCalendrier('Grégorien', null);"
              "r.push(c.calendrierActif(), f.dateFr('1917-11-07'));"
              "console.log(JSON.stringify(r.map((t) => t.replace(/[\\u202f\\u00a0]/g, ' '))));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                            check=True).stdout
    assert json.loads(sortie) == [
        "Julien", "25 octobre 1917", "1917", "novembre 1917", "29 février 1900",
        "An 0 (années terrestres)", "An 2 400 001 917 (années terrestres)", "pas une date",
        "Grégorien", "7 novembre 1917"]
    # le Python donne les mêmes textes
    j = cal.Calendrier.depuis_definition("Julien", JULIEN)
    assert j.afficher(jours_depuis_1970(1917, 11, 7) * J, "jour") == "25 octobre 1917"
    assert j.afficher(jours_depuis_1970(1917, 11, 1) * J, "mois") == "novembre 1917"


def test_api_donne_les_definitions(tmp_path):
    base = tmp_path / "t.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    _univers(c)
    ed.Edition(c, "Kothor").calendrier("Julien", JULIEN, pour=["Univers réels"])
    c.commit()
    c.close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    assert client.get("/api/calendriers").json()[0]["definition"] == JULIEN


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_saisie_dans_un_calendrier_choisi():
    """Modifier une fiche : la date s'écrit dans le calendrier choisi dans une liste, au format AAAA-MM-JJ de ce
    calendrier ; changer de calendrier réécrit la date saisie (même jour)."""
    src = ICI.parent / "interface" / "src"
    script = (f"const c = await import({json.dumps((src / 'calendriers.js').as_uri())});"
              f"const J = c.creerCalendrier('Julien', {json.dumps(JULIEN)});"
              f"const I = c.creerCalendrier('Impérial', {json.dumps(IMPERIAL)});"
              "const G = c.GREGORIEN;"
              "console.log(JSON.stringify([c.convertirSaisie('1917-11-07', G, J), c.convertirSaisie('1917-10-25', J, G),"
              "c.convertirSaisie('1917', G, J), c.convertirSaisie('-2400000000', G, I), c.convertirSaisie('pas une date', G, J),"
              "J.format, I.format]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                            check=True).stdout
    assert json.loads(sortie) == ["1917-10-25", "1917-11-07", "1917", "0", "pas une date",
                                  "AAAA, AAAA-MM ou AAAA-MM-JJ", "numéro d'année"]
    # le serveur lit ce que l'interface envoie (« Julien:1917-10-25 ») : même jour
    j = cal.Calendrier.depuis_definition("Julien", JULIEN)
    assert j.analyser("1917-10-25")[0] == jours_depuis_1970(1917, 11, 7) * J
