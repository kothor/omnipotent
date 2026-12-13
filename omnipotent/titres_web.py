"""Un titre lisible pour une page web, déduit de sa seule adresse (sans rien télécharger).

Depuis le cloud, la plupart des sites (Wikipédia, Wikidata…) sont inaccessibles ; et l'adresse d'un article
Wikipédia contient déjà son titre exact. Les titres suivent la forme déjà la plus courante dans la base :
« Wikipédia (fr), « Nestor Makhno » », « Wikidata, Q1234 », « site.org, « Titre tiré de l'adresse » ».
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urlsplit

# projets Wikimedia à langue (sous-domaine) : nom affiché
WIKIMEDIA = {"wikipedia": "Wikipédia", "wikisource": "Wikisource", "wiktionary": "Wiktionnaire",
             "wikiquote": "Wikiquote", "wikibooks": "Wikibooks", "wikinews": "Wikinews",
             "wikiversity": "Wikiversité", "wikivoyage": "Wikivoyage"}
# morceaux d'adresse qui ne disent rien de la page
VIDES = {"index", "default", "home", "accueil", "print", "printable", "node", "article", "articles", "a",
         "news", "en", "fr", "es", "de", "it", "pt", "ru", "html", "page", "pages", "view", "show", "doc",
         "docs", "download", "files", "file", "content", "wiki", "w", "item", "id", "p", "ogl", "s", "b"}
EXTENSIONS = re.compile(r"\.(s?html?|php\d?|aspx?|jsp|cfm|pdf|docx?|htm|txt|xml)$", re.IGNORECASE)


def _hote(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h.removeprefix("www.")


def _wikimedia(parts, hote: str) -> str | None:
    morceaux = hote.split(".")
    if hote in ("wikidata.org", "m.wikidata.org"):
        q = re.search(r"\b([QPL]\d+)\b", unquote(parts.path) + " " + parts.query)
        if not q:
            return "Wikidata"
        lien = re.search(r"Special:GoToLinkedPage/(\w+?)wiki/", unquote(parts.path))
        return f"Wikidata, {q.group(1)}" + (f" (vers Wikipédia {lien.group(1)})" if lien else "")
    if hote == "commons.wikimedia.org":
        titre = _titre_wiki(parts)
        return f"Wikimedia Commons, « {titre} »" if titre else "Wikimedia Commons"
    if len(morceaux) >= 3 and morceaux[-1] == "org" and morceaux[-2] in WIKIMEDIA:
        projet, langue = WIKIMEDIA[morceaux[-2]], morceaux[0]
        titre = _titre_wiki(parts)
        if not titre:
            return f"{projet} ({langue})"
        section = unquote(parts.fragment).replace("_", " ").strip()
        return f"{projet} ({langue}), « {titre} »" + (f", section « {section} »" if section else "")
    return None


def _titre_wiki(parts) -> str | None:
    chemin = unquote(parts.path)
    if chemin.startswith("/wiki/"):
        titre = chemin[len("/wiki/"):]
    else:
        titre = (parse_qs(parts.query).get("title") or [""])[0]
    titre = titre.replace("_", " ").strip()
    return titre or None


def _slug(segment: str) -> str | None:
    """« vietnams-2g-decision-paved-way-197144990.htm » -> « Vietnams 2g decision paved way »."""
    s = EXTENSIONS.sub("", unquote(segment)).strip()
    mots = [m for m in re.split(r"[-_+\s]+", s) if m]
    while len(mots) > 1 and mots[-1].isdigit():  # identifiant numérique collé à la fin
        mots.pop()
    if not mots or not re.search(r"[^\W\d_]", " ".join(mots)):
        return None
    if len(mots) == 1 and (mots[0].lower() in VIDES or len(mots[0]) < 3
                           or re.fullmatch(r"(?=.*\d)[0-9a-f]{6,}", mots[0].lower())):  # empreinte (b77a83e137)
        return None
    texte = " ".join(mots)
    return texte[:1].upper() + texte[1:]


def titre_depuis_url(url: str) -> str:
    """Titre lisible d'une adresse web ; repli : l'adresse elle-même si elle n'est pas une adresse web."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url
    hote = _hote(url)
    if parts.scheme not in ("http", "https") or not hote:
        return url
    special = _wikimedia(parts, hote)
    if special:
        return special
    segments = [s for s in parts.path.split("/") if s]
    for seg in reversed(segments):
        titre = _slug(seg)
        if titre:
            return f"{hote}, « {titre} »"
    numeros = re.findall(r"\d+", parts.query) or [s for s in segments if s.isdigit()]
    if numeros:
        return f"{hote} (page {numeros[-1]})"
    return hote


def nom_illisible(nom: str, url: str) -> bool:
    """Le nom d'une source n'est que son adresse, que le nom du site (« en.wikipedia.org »), ou un nom générique
    que l'adresse précise (« Wikidata » pour « …/wiki/Q42 »)."""
    n = nom.strip()
    if not n:
        return True
    if re.match(r"https?://", n, re.IGNORECASE):
        return True
    titre = titre_depuis_url(url)
    if titre != n and titre.startswith(n + ","):  # « Wikidata » seul, alors que l'adresse donne « Wikidata, Q42 »
        return True
    hote = (urlsplit(url).hostname or "").lower()
    return bool(hote) and n.lower() in (hote, hote.removeprefix("www."), "www." + hote.removeprefix("www."))
