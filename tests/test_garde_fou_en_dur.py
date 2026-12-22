"""Garde-fou (Kothor, 22/12 : « rien de nouveau codé en dur ») : une PR qui recopie dans l'interface un nom
du catalogue (modèle, tag, lien, état, statut) ou une couleur hors des variables de style.css est refusée.

Ce qui est déjà en dur est listé dans EXCEPTIONS : la liste ne peut que rétrécir. Quand une PR en retire un,
baisser (ou enlever) sa ligne ici."""

import importlib
import sys
from pathlib import Path

import pytest

ICI = Path(__file__).parent
sys.path.insert(0, str(ICI.parent / "outils"))


def outil():
    return importlib.import_module("valeurs_en_dur")


# (fichier, nom) → nombre de fois, au 22/12/2026
EXCEPTIONS = {
    ("Essais.svelte", "brouillon"): 1,     # brouillon d'une PR GitHub, pas l'état d'une fiche
    ("Fiche.svelte", "brouillon"): 1,      # choix de l'état et du statut en modification
    ("Fiche.svelte", "à relire"): 1,
    ("Fiche.svelte", "validée"): 1,
    ("Fiche.svelte", "réel"): 2,
    ("Fiche.svelte", "canon"): 1,
    ("Fiche.svelte", "hypothèse"): 1,
    ("Fiche.svelte", "prédiction"): 1,
    ("Frise.svelte", "Périodes"): 1,       # titres des bandes de la frise
    ("Frise.svelte", "Événements"): 1,
    ("Liste.svelte", "brouillon"): 1,      # filtre sur l'état
    ("Liste.svelte", "à relire"): 1,
    ("Liste.svelte", "validée"): 1,
    ("Nouveau.svelte", "brouillon"): 1,    # état d'une nouvelle fiche
    ("Nouveau.svelte", "à relire"): 1,
    ("Nouveau.svelte", "validée"): 2,
    ("NouvelObjet.svelte", "Événement"): 1,  # familles : seule chose d'un modèle voulue en dur (familles.py)
}


@pytest.fixture(scope="module")
def mots():
    return outil().mots_du_catalogue(outil()._echantillon())


def test_aucun_nouveau_nom_en_dur(mots):
    trouves = outil().noms_en_dur(outil().SOURCES, mots)
    nouveaux = [f"{f} : « {m} » ({n} fois, permis : {EXCEPTIONS.get((f, m), 0)})"
                for (f, m), n in sorted(trouves.items()) if n > EXCEPTIONS.get((f, m), 0)]
    assert not nouveaux, ("valeur écrite en dur dans l'interface, à lire depuis le serveur :\n"
                          + "\n".join(nouveaux))


def test_liste_des_exceptions_a_jour(mots):
    trouves = outil().noms_en_dur(outil().SOURCES, mots)
    en_trop = [f"{f} : « {m} » (permis {n}, reste {trouves.get((f, m), 0)})"
               for (f, m), n in sorted(EXCEPTIONS.items()) if trouves.get((f, m), 0) < n]
    assert not en_trop, "valeur en dur retirée : baisser sa ligne dans EXCEPTIONS\n" + "\n".join(en_trop)


def test_couleurs_seulement_en_variables():
    assert outil().couleurs_en_dur(outil().SOURCES) == []


def test_le_garde_fou_repere_un_ajout(tmp_path, mots):
    (tmp_path / "Essai.svelte").write_text(
        '<script>\n  // "Faction" dans un commentaire ne compte pas\n  const m = "Faction";\n</script>\n'
        '<option>validée</option>\n<span style="color: #ff0000">x</span>\n', encoding="utf-8")
    (tmp_path / "style.css").write_text(":root { --fond: #222; }\n.x { color: #fff; }\n", encoding="utf-8")
    trouves = outil().noms_en_dur(tmp_path, mots)
    assert trouves[("Essai.svelte", "Faction")] == 1 and trouves[("Essai.svelte", "validée")] == 1
    assert outil().couleurs_en_dur(tmp_path) == ["Essai.svelte:6", "style.css:2"]
