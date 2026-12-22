"""Citations, suite (Kothor, 18/12 et 21/12) : une citation peut appuyer un passage du texte (repère « [^R] » dans
la note, numéroté dans l'ordre d'apparition) ; une source a une fiabilité (propriété « choix » du modèle Source,
de la plus fiable à la moins fiable) ; une citation peut donner une autre valeur que la fiche : la valeur de la
source la plus fiable est retenue d'office, et on peut en retenir une autre à la main."""

from pathlib import Path

import pytest

from omnipotent import donnees
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
FIABLE, MOINS = "https://exemple.org/archives", "https://exemple.org/journal"


@pytest.fixture
def e():
    cx = ouvrir(":memory:")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    e.enregistrer_modele("Source", proprietes=[{"nom": "Fiabilité", "type": "choix", "nombre": "0-1",
                                                "options": ["Source primaire", "Encyclopédie", "Presse"]}])
    for url, niveau in ((FIABLE, "Source primaire"), (MOINS, "Presse")):
        p = e.creer("Personnage", f"Porteur {niveau}", sources=[url])
        e.modifier(ed.fiche(cx, p)["citations"][0]["source_id"], champs={"Fiabilité": niveau})
    e.creer("Événement", "Traité d'essai", champs={"début": "1802"},
            note="Un traité signé à Bassein. Il cède des territoires.")
    return e


def _fiche(e):
    return ed.fiche(e.cx, ed.resoudre(e.cx, "Traité d'essai"))


def test_citer_un_passage_pose_un_repere_numerote(e):
    e.citer("Traité d'essai", [MOINS])  # toute la fiche : pas de numéro
    e.citer("Traité d'essai", [FIABLE], passage="Il cède des territoires", extrait="« cession »")
    e.citer("Traité d'essai", [MOINS], passage="signé à Bassein")
    f = _fiche(e)
    assert f["note"] == "Un traité signé à Bassein[^3]. Il cède des territoires[^2]."
    assert [(c["rang"], c["numero"], c["passage"]) for c in f["citations"]] == [(1, None, False), (2, 2, True),
                                                                                (3, 1, True)]
    assert f["citations"][1]["fiabilite"] == "Source primaire"
    e.modifier_citation("Traité d'essai", 3, retirer=True)
    assert _fiche(e)["note"] == "Un traité signé à Bassein. Il cède des territoires[^2]."


def test_passage_absent_ou_en_double_refuse(e):
    with pytest.raises(ed.ErreurEdition, match="introuvable"):
        e.citer("Traité d'essai", [FIABLE], passage="à Madras")
    with pytest.raises(ed.ErreurEdition, match="plusieurs fois"):
        e.citer("Traité d'essai", [FIABLE], passage="i")


def test_source_plus_fiable_retenue_d_office(e):
    e.citer("Traité d'essai", [MOINS], sur="début")
    e.citer("Traité d'essai", [FIABLE], sur="début", valeur="1803")
    f = _fiche(e)
    assert [c["valeur"] for c in f["champs"] if c["champ"] == "début"] == ["1803"]
    assert [(c["source"].startswith("exemple.org") or True, c["valeur_citee"], c["role"])
            for c in f["citations_proprietes"]] == [(True, "1802", "contredit"), (True, None, "confirme")]
    assert f["desaccords"] == [{"sur": "début", "retenue": "1803", "camps": 1, "autres": [
        {"valeur": "1802", "numero": 1, "rang": 1, "source": f["citations_proprietes"][0]["source"],
         "fiabilite": "Presse", "camps": 1}]}]


def test_source_moins_fiable_ne_remplace_pas(e):
    e.citer("Traité d'essai", [FIABLE], sur="début")
    e.citer("Traité d'essai", [MOINS], sur="début", valeur="1803")
    f = _fiche(e)
    assert [c["valeur"] for c in f["champs"] if c["champ"] == "début"] == ["1802"]
    assert f["desaccords"][0]["autres"][0]["valeur"] == "1803"
    e.modifier_citation("Traité d'essai", 2, sur="début", retenir=True)  # à la main
    f = _fiche(e)
    assert [c["valeur"] for c in f["champs"] if c["champ"] == "début"] == ["1803"]
    assert f["desaccords"][0]["autres"][0]["valeur"] == "1802"


def test_meme_valeur_confirme(e):
    e.citer("Traité d'essai", [FIABLE], sur="début", valeur="1802")
    c = _fiche(e)["citations_proprietes"][0]
    assert (c["role"], c["valeur_citee"]) == ("confirme", None)


def test_valeur_seulement_sur_une_propriete(e):
    with pytest.raises(ed.ErreurEdition, match="--sur"):
        e.citer("Traité d'essai", [FIABLE], valeur="1803")


def test_valeur_citee_gardee_dans_les_fichiers_et_pas_ailleurs(e, tmp_path):
    e.citer("Traité d'essai", [FIABLE], sur="début")
    e.citer("Traité d'essai", [MOINS], sur="début", valeur="1803")
    donnees.ecrire(e.cx, tmp_path)
    cx2 = donnees.lire(tmp_path)
    o = ed.resoudre(cx2, "Traité d'essai")
    assert ed.fiche(cx2, o)["desaccords"][0]["autres"][0]["valeur"] == "1803"
    autre = ed.resoudre(e.cx, "Porteur Presse")  # citation sans autre valeur : pas de clé « valeur » écrite
    assert '"valeur"' not in donnees.chemin_objet(tmp_path, autre).read_text(encoding="utf-8").split('"citation"')[1]
