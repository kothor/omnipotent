"""Copie du texte d'une source (Kothor, 22/12) : le texte de la page (ou du fichier) gardé dans l'appli, pour y
sélectionner la citation, avec la date de chargement, le lien et, pour Wikipédia, le numéro de version de la page.

La copie est chargée à la demande (création de la source, ou première citation), depuis le poste où tourne
l'appli ; elle est rangée sur la source comme un fichier joint (``fichiers.ranger``) : un texte Markdown dont
l'en-tête donne le lien, la date et la version, les titres de section en ``## Titre``. Recharger joint une
nouvelle copie et détache l'ancienne (gardée dans l'historique de la source).
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

LEGENDE = "Copie du texte"  # légende du fichier joint : c'est elle qui le désigne comme la copie
EXTENSION = ".md"
TAILLE_MAX = 5 * 1024 * 1024  # page téléchargée ; au-delà, refusée
DELAI = 20  # secondes
AGENT = "omnipotent (logiciel personnel de prise de notes ; copie d'une page citée)"
# fichiers joints dont le texte se lit tel quel (une source « fichier »)
TEXTES = {".txt": "text/plain", ".md": "text/markdown", ".html": "text/html", ".htm": "text/html"}


class ErreurCopie(Exception):
    pass


# --- format du fichier ----------------------------------------------------------------------------
def ecrire(texte: str, lien: str, chargee_le: str, version: str | None = None, titre: str | None = None) -> bytes:
    tete = {"lien": lien, "chargee_le": chargee_le}
    if version:
        tete["version"] = str(version)
    if titre:
        tete["titre"] = titre
    lignes = ["---", *(f"{k}: {v}" for k, v in tete.items()), "---", ""]
    return ("\n".join(lignes) + texte.strip() + "\n").encode("utf-8")


def lire(contenu: bytes) -> dict:
    """{texte, lien, chargee_le, version, titre} d'une copie ; un simple texte (fichier joint) : {texte}."""
    t = contenu.decode("utf-8", errors="replace").replace("\r\n", "\n")
    d: dict = {"lien": None, "chargee_le": None, "version": None, "titre": None}
    m = re.match(r"---\n((?:[a-z_]+: .*\n)*)---\n\n?", t)
    if m:
        for ligne in m.group(1).splitlines():
            k, v = ligne.split(": ", 1)
            if k in d:
                d[k] = v
        t = t[m.end():]
    d["texte"] = t
    return d


def maintenant() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


# --- chargement ------------------------------------------------------------------------------------
def _telecharger(url: str) -> tuple[bytes, str]:
    try:
        with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=DELAI) as r:
            contenu = r.read(TAILLE_MAX + 1)
            type_ = r.headers.get("Content-Type", "")
    except OSError as e:
        raise ErreurCopie(f"page illisible ({getattr(e, 'code', None) or getattr(e, 'reason', None) or e}) : "
                          "la citation peut toujours être copiée à la main") from None
    if len(contenu) > TAILLE_MAX:
        raise ErreurCopie(f"page trop grande (plus de {TAILLE_MAX // 1024 // 1024} Mo)")
    return contenu, type_


def _wikipedia(url: str) -> tuple[str, str] | None:
    """(hôte, titre) d'un article Wikipédia, sinon None."""
    p = urlsplit(url)
    hote = (p.hostname or "").lower().replace(".m.wikipedia.org", ".wikipedia.org")
    if not hote.endswith(".wikipedia.org") or not p.path.startswith("/wiki/"):
        return None
    return hote, unquote(p.path[len("/wiki/"):]).replace("_", " ")


def charger(url: str, telecharger=None) -> dict:
    """Le texte d'une page web : {texte, lien, chargee_le, version, titre}. Wikipédia : l'article seul, par son
    API (sections en ``## …``, numéro de version) ; ailleurs : le texte de la page, sans menus ni scripts.
    ``telecharger`` (tests) : remplace le téléchargement (url -> (contenu, type))."""
    telecharger = telecharger or _telecharger
    url = url.strip()
    if urlsplit(url).scheme not in ("http", "https"):
        raise ErreurCopie(f"pas une adresse web : {url}")
    wiki = _wikipedia(url)
    if wiki:
        hote, titre = wiki
        api = (f"https://{hote}/w/api.php?action=query&format=json&formatversion=2&redirects=1"
               f"&prop=extracts|revisions&rvprop=ids&explaintext=1&exsectionformat=wiki&titles={quote(titre)}")
        contenu, _ = telecharger(api)
        try:
            page = json.loads(contenu)["query"]["pages"][0]
        except (ValueError, KeyError, IndexError):
            raise ErreurCopie("réponse de Wikipédia illisible") from None
        if page.get("missing") or "extract" not in page:
            raise ErreurCopie(f"article introuvable sur {hote} : « {titre} »")
        version = (page.get("revisions") or [{}])[0].get("revid")
        return {"texte": sections_wiki(page["extract"]), "lien": url, "chargee_le": maintenant(),
                "version": str(version) if version else None, "titre": page.get("title")}
    contenu, type_ = telecharger(url)
    if "pdf" in type_.lower() or contenu.startswith(b"%PDF"):
        raise ErreurCopie("le texte d'un PDF ne se lit pas encore : joindre le fichier à la source")
    jeu = re.search(r"charset=([\w-]+)", type_)
    texte = contenu.decode(jeu.group(1) if jeu else "utf-8", errors="replace")
    if "html" in type_.lower() or re.search(r"<(html|body|p)\b", texte[:5000], re.IGNORECASE):
        titre, texte = html_en_texte(texte)
    else:
        titre = None
    if not texte.strip():
        raise ErreurCopie("la page ne contient pas de texte lisible (page faite en JavaScript ?)")
    return {"texte": texte, "lien": url, "chargee_le": maintenant(), "version": None, "titre": titre}


def sections_wiki(texte: str) -> str:
    """« == Titre == » (texte brut de Wikipédia) -> « ## Titre »."""
    def titre(m):
        return "\n\n" + "#" * len(m.group(1)) + " " + m.group(2).strip() + "\n\n"
    texte = re.sub(r"^(={2,6})\s*(.*?)\s*\1\s*$", titre, texte, flags=re.MULTILINE)
    return re.sub(r"\n{3,}", "\n\n", texte).strip()


class _Texte(HTMLParser):
    IGNORES = frozenset({"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "template",
               "button", "select"})
    BLOCS = frozenset({"p", "div", "li", "br", "tr", "section", "article", "blockquote", "dd", "dt", "table", "ul", "ol",
             "figcaption", "pre"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.morceaux: list[str] = []
        self.ignore = 0
        self.titre_page = ""
        self.dans_title = False
        self.niveau = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORES:
            self.ignore += 1
        elif tag == "title":
            self.dans_title = True
        elif re.fullmatch(r"h[1-6]", tag) and not self.ignore:
            self.niveau = int(tag[1])
            self.morceaux.append("\n\n" + "#" * max(2, self.niveau) + " ")
        elif tag in self.BLOCS and not self.ignore:
            self.morceaux.append("\n")

    def handle_endtag(self, tag):
        if tag in self.IGNORES:
            self.ignore = max(0, self.ignore - 1)
        elif tag == "title":
            self.dans_title = False
        elif re.fullmatch(r"h[1-6]", tag) and not self.ignore:
            self.niveau = 0
            self.morceaux.append("\n\n")
        elif tag in self.BLOCS and not self.ignore:
            self.morceaux.append("\n")

    def handle_data(self, data):
        if self.dans_title:
            self.titre_page += data
        elif not self.ignore:
            self.morceaux.append(re.sub(r"\s+", " ", data))


def html_en_texte(html: str) -> tuple[str | None, str]:
    """(titre, texte) d'une page HTML : paragraphes séparés par une ligne vide, titres en ``## …``."""
    p = _Texte()
    p.feed(html)
    lignes = [ligne.strip() for ligne in "".join(p.morceaux).splitlines()]
    texte = re.sub(r"\n{3,}", "\n\n", "\n".join(lignes)).strip()
    texte = re.sub(r"^(#{2,6}) *\n+", "", texte, flags=re.MULTILINE)  # titre vide
    return (p.titre_page.strip() or None), texte

