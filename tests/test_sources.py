"""Lecture des sources écrites dans le corps des pages Notion."""

from omnipotent.notion.sources import analyser_entree, extraire_sources, liens_au_fil

NOTE = """Texte de la fiche¹.

## Sources

1. [Constitution of Ruritania (Constitute Project)](https://www.constituteproject.org/constitution/Ruritania_2016)
« The King appoints the Prime Minister. » (« Le Roi nomme le Premier ministre. ») (art. 35) ; « The King may dissolve the House. » (« Le Roi peut dissoudre la Chambre. ») (art. 34)
Texte de 2016 : il donne au roi la nomination du Premier ministre.
2. [Wikipédia (en), Directorate](https://en.wikipedia.org/wiki/Directorate) : « the Directorate took control » (« le Directoire prit le contrôle »). Pertinence : établit la prise de la capitale.
- Date précisée (2026-11-30) : ancienne date 2014.
- Wikidata, Q214367 — date de mort (P570) : 23 mars 2014. Établit le jour.

Vérifié le 2026-11-25 : aucune coupe.

## Sources non utilisées

- [Petar Bramov](https://en.wikipedia.org/wiki/Petar_Bramov) (« Bramov became de facto Supreme Commander » ; il est tué le 3 décembre 1917)

## À revoir

À compléter, voir [Ruritanian Civil War](https://en.wikipedia.org/wiki/Ruritanian_Civil_War) et [une fiche](https://app.notion.com/p/X-21a20a9fc3ca80819bb1da13a718993e?pvs=21).
"""


def test_entree_sur_plusieurs_lignes():
    _, entrees = extraire_sources(NOTE)
    e = entrees[0]
    assert e.url == "https://www.constituteproject.org/constitution/Ruritania_2016"
    assert e.extrait == "« The King appoints the Prime Minister. » (art. 35) ; « The King may dissolve the House. » (art. 34)"
    assert e.traduction == "« Le Roi nomme le Premier ministre. » ; « Le Roi peut dissoudre la Chambre. »"
    assert e.commentaire == "Texte de 2016 : il donne au roi la nomination du Premier ministre."


def test_entree_sur_une_ligne():
    e = extraire_sources(NOTE)[1][1]
    assert e.titre == "Wikipédia (en), Directorate"
    assert e.extrait == "« the Directorate took control »"
    assert e.traduction == "« le Directoire prit le contrôle »"
    assert e.commentaire == "Pertinence : établit la prise de la capitale."


def test_wikidata_et_sources_non_retenues():
    _, entrees = extraire_sources(NOTE)
    assert entrees[2].url == "https://www.wikidata.org/wiki/Q214367" and entrees[2].role == "confirme"
    assert "23 mars 2014" in entrees[2].commentaire
    assert entrees[3].role == "non retenue" and entrees[3].url.endswith("Petar_Bramov")
    assert entrees[3].extrait == "« Bramov became de facto Supreme Commander »"
    assert entrees[3].commentaire == "il est tué le 3 décembre 1917"
    assert len(entrees) == 4


def test_rien_n_est_perdu_dans_la_note():
    note, _ = extraire_sources(NOTE)
    assert "Texte de la fiche¹." in note
    assert "## Sources (remarques)" in note  # texte libre et entrée sans source gardés
    assert "- Date précisée (2026-11-30) : ancienne date 2014." in note
    assert "Vérifié le 2026-11-25 : aucune coupe." in note
    assert "constituteproject" not in note and "Bramov" not in note
    assert "Sources non utilisées" not in note  # section entièrement reprise
    assert "## À revoir" in note


def test_liens_au_fil_du_texte_sans_les_pages_notion():
    note, _ = extraire_sources(NOTE)
    assert liens_au_fil(note) == [("Ruritanian Civil War", "https://en.wikipedia.org/wiki/Ruritanian_Civil_War")]


def test_entree_sans_source():
    assert analyser_entree("Aucune tutelle lue pour la période.") is None
    assert analyser_entree("[Fiche](https://app.notion.com/p/X-21a20a9fc3ca80819bb1da13a718993e)") is None


def test_lien_au_milieu_du_texte():
    e = analyser_entree("Wikipédia en anglais, article [Agrarian Party](https://en.wikipedia.org/wiki/A) "
                        "(infobox) : « 12 September 2008 »")
    assert e.url == "https://en.wikipedia.org/wiki/A" and e.extrait is None
    assert e.commentaire == "Wikipédia en anglais, article Agrarian Party (infobox) : « 12 September 2008 »"
