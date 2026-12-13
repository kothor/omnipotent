"""Lecture des sources écrites dans le corps des pages Notion.

Dans Notion, les sources d'une fiche étaient du texte, dans une section « ## Sources » (ou « Sources non
utilisées », « Sources (suite) »…), une entrée par élément de liste :

    1. [Titre](https://…)
    « citation originale » (« traduction ») (art. 4) ; « autre citation » (« sa traduction »)
    Commentaire : pertinence, nature de la source, date de lecture…

ou sur une seule ligne : ``- [Titre](https://…) : « … » (« … »). Pertinence : …``.

Ici, chaque entrée devient une donnée (source, citation originale, traduction, commentaire) ; la fiche
reconstruira l'affichage. Une entrée sans source reconnaissable (pas de lien ni d'élément Wikidata) et le
texte libre d'une section restent dans la note : rien n'est perdu.
"""

import re
from dataclasses import dataclass

SECTION = re.compile(r"^(#+) (Sources[^\n]*)\n(.*?)(?=^#|\Z)", re.MULTILINE | re.DOTALL)
ELEMENT = re.compile(r"^(?:\d+\.|-) ")
# l'adresse peut contenir des parenthèses équilibrées (…/wiki/Siege_of_Danzig_(1945))
LIEN = re.compile(r"\[([^\]]*)\]\((https?://(?:[^()\s]|\([^()\s]*\))+)\)")
WIKIDATA = re.compile(r"\bWikidata\b[^\n]{0,15}?\b(Q\d+)\b")
NOTION = re.compile(r"https?://(?:app\.notion\.com|www\.notion\.so)/")
# une citation : « … », suivie éventuellement de sa traduction (« … ») et d'un repère court (art. 4)
UNITE = r"«[^»]*»(?:\s*\(«.*?»\))?(?:\s*\([^()«»\n]{1,40}\))?"
BLOC = re.compile(UNITE + r"(?:\s*(?:;|…|,|et)?\s*" + UNITE + r")*", re.DOTALL)
TRADUCTION = re.compile(r"\s*\((«.*?»)\)", re.DOTALL)


@dataclass
class Entree:
    url: str
    titre: str
    extrait: str | None = None
    traduction: str | None = None
    commentaire: str | None = None
    role: str = "confirme"


def _propre(texte: str) -> str | None:
    texte = re.sub(r"\s+", " ", texte).strip()
    texte = re.sub(r"^[\s.;:,—–-]+", "", texte).strip()
    return texte or None


def analyser_entree(texte: str, role: str = "confirme") -> Entree | None:
    """Une entrée de liste de sources ; None si elle ne désigne pas de source reconnaissable."""
    lien = LIEN.search(texte)
    structuree = bool(lien) and lien.start() == 0  # forme habituelle : le lien d'abord, puis les citations
    if lien:
        titre, url = lien.group(1).strip(), lien.group(2)
        if NOTION.match(url):
            return None
        reste = texte[:lien.start()] + " " + texte[lien.end():] if lien.start() > 0 else texte[lien.end():]
    else:
        wd = WIKIDATA.search(texte)
        if not wd:
            return None
        url, titre = f"https://www.wikidata.org/wiki/{wd.group(1)}", f"Wikidata, {wd.group(1)}"
        reste = texte[wd.end():]
    e = Entree(url=url, titre=titre or url, role=role)
    if not structuree:  # forme libre : tout le texte en commentaire, le lien remplacé par son titre
        e.commentaire = _propre(LIEN.sub(lambda m: m.group(1), texte))
        return e
    bloc = BLOC.search(reste)
    if bloc:
        traductions = [t.group(1) for t in TRADUCTION.finditer(bloc.group(0))]
        e.extrait = _propre(TRADUCTION.sub("", bloc.group(0)))
        e.traduction = _propre(" ; ".join(traductions)) if traductions else None
        reste = reste[:bloc.start()] + " " + reste[bloc.end():]
    e.commentaire = _propre(reste.strip(" ()"))
    return e


def _elements(corps: str) -> tuple[list[str], list[str]]:
    """Découpe une section en éléments de liste (lignes qui se suivent) et en texte libre."""
    elements, libre, courant = [], [], None
    for ligne in corps.split("\n"):
        if ELEMENT.match(ligne):
            courant = [ELEMENT.sub("", ligne, count=1)]
            elements.append(courant)
        elif ligne.strip() and courant is not None:
            courant.append(ligne)
        else:
            courant = None  # une ligne vide termine l'élément ; la suite est du texte libre
            libre.append(ligne)
    return ["\n".join(e) for e in elements], libre


def extraire_sources(markdown: str) -> tuple[str, list[Entree]]:
    """(note sans les sources reconnues, entrées de sources). Le reste de chaque section est gardé."""
    entrees: list[Entree] = []

    def remplacer(m: re.Match) -> str:
        role = "non retenue" if "non utilis" in m.group(2).lower() else "confirme"
        elements, libre = _elements(m.group(3))
        gardes = []
        for texte in elements:
            e = analyser_entree(texte, role)
            if e:
                entrees.append(e)
            else:
                gardes.append("- " + texte)
        reste = "\n".join(gardes + [x for x in libre if x.strip()]).strip()
        return f"{m.group(1)} {m.group(2)} (remarques)\n\n{reste}\n\n" if reste else ""

    note = SECTION.sub(remplacer, markdown)
    return re.sub(r"\n{3,}", "\n\n", note).strip(), entrees


def liens_au_fil(markdown: str) -> list[tuple[str, str]]:
    """Liens web cités ailleurs dans la note (hors pages Notion) : (titre, url), sans doublon."""
    vus, res = set(), []
    for titre, url in LIEN.findall(markdown):
        if not NOTION.match(url) and url not in vus:
            vus.add(url)
            res.append((titre.strip() or url, url))
    return res
