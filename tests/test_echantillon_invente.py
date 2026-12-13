"""L'échantillon de test est inventé : le dépôt de code est public, il ne contient pas les vraies fiches."""

import importlib
import re
import sys
from pathlib import Path

ICI = Path(__file__).parent
sys.path.insert(0, str(ICI.parent / "outils"))


def outil():
    return importlib.import_module("anonymiser_echantillon")

URL = re.compile(r"https?://([^/\s)]+)")
AUTORISES = re.compile(r"(^|\.)exemple\.org$|^www\.wikidata\.org$|^app\.notion\.com$")


def test_echantillon_sans_adresse_web_reelle():
    hotes = {m.group(1) for f in (ICI / "echantillon").rglob("*") if f.suffix in (".md", ".csv")
             for m in URL.finditer(f.read_text(encoding="utf-8"))}
    assert hotes and all(AUTORISES.search(h) for h in hotes), sorted(h for h in hotes if not AUTORISES.search(h))


def test_mot_invente_stable_et_mots_gardes():
    a = outil()
    assert a.mot_invente("Makhno") == a.mot_invente("Makhno") != "Makhno"
    assert a.mot_invente("makhno") == a.mot_invente("Makhno").lower()
    assert a.mot_invente("URSS").isupper()
    for garde in ("de", "la", "République", "Sources", "Wikidata", "utilisées"):
        assert a.mot_invente(garde) == garde


def test_texte_invente_garde_structure():
    a = outil()
    t = ("Culture: Ukrainien (https://app.notion.com/p/Ukrainien-21220a9fc3ca80cab42cd7b758455ce4?pvs=21), "
         "Univers réels (../../Concepts/Univers%20r%C3%A9els%202ec20a9fc3ca80f3a153f835f5a073cb.md) 1917 Q42 "
         "[Wikipédia](https://en.wikipedia.org/wiki/Makhno)")
    r = a.texte_invente(t)
    assert "Ukrainien" not in r and "Makhno" not in r and "wikipedia" not in r
    assert "21220a9fc3ca80cab42cd7b758455ce4?pvs=21" in r  # identifiant Notion gardé : les liens se résolvent
    assert "../../Concepts/Univers%20r%C3%A9els%202ec20a9fc3ca80f3a153f835f5a073cb.md" in r  # catégories gardées
    assert "1917" in r and ".exemple.org/" in r
    assert a.texte_invente(t) == r  # même entrée, même sortie
    assert a.valeur_inventee("Type", "Événement prolongé") == "Événement prolongé"
