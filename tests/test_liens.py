from omnipotent.notion.liens import extraire_ids

A = "21320a9fc3ca80a5b133f8c1578965c3"
B = "21220a9fc3ca80c782fde2380cef5b4b"


def test_lien_markdown():
    assert extraire_ids(f"Irak (../Worldbuilding/Factions/Irak%20{A}.md)") == [A]


def test_lien_url_et_titre_avec_parentheses():
    cellule = (f"Mexique (porfiriat) (../Worldbuilding/Factions/Mexique%20(porfiriat)%20{A}.md), "
               f"Arabe (https://app.notion.com/p/Arabe-{B}?pvs=21)")
    assert extraire_ids(cellule) == [A, B]


def test_url_nue_et_doublon():
    assert extraire_ids(f"https://app.notion.com/{A}, https://app.notion.com/{A}") == [A]


def test_cellule_vide():
    assert extraire_ids("") == []
    assert extraire_ids(None) == []
