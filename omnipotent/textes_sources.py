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
import shutil
import subprocess
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

from omnipotent import references

LEGENDE = "Copie du texte"  # légende du fichier joint : c'est elle qui le désigne comme la copie
EXTENSION = ".md"
TAILLE_MAX = 5 * 1024 * 1024  # page téléchargée ; au-delà, refusée
DELAI = 20  # secondes
AGENT = "omnipotent (logiciel personnel de prise de notes ; copie d'une page citée)"
# fichiers joints dont le texte se lit tel quel (une source « fichier »)
TEXTES = {".txt": "text/plain", ".md": "text/markdown", ".html": "text/html", ".htm": "text/html"}


class ErreurCopie(Exception):
    """``ralentir`` : le site demande de revenir plus tard, dans ``attendre`` secondes s'il le dit ; ``code`` : sa
    réponse (404…), None s'il n'a pas répondu."""

    def __init__(self, message: str, ralentir: bool = False, attendre: int | None = None, code: int | None = None):
        super().__init__(message)
        self.ralentir, self.attendre, self.code = ralentir, attendre, code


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
def _telecharger(url: str, taille_max: int = TAILLE_MAX) -> tuple[bytes, str]:
    try:
        with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=DELAI) as r:
            contenu = r.read(taille_max + 1)
            type_ = r.headers.get("Content-Type", "")
    except OSError as e:
        delai = str((getattr(e, "headers", None) or {}).get("Retry-After") or "")
        raise ErreurCopie(f"page illisible ({getattr(e, 'code', None) or getattr(e, 'reason', None) or e}) : "
                          "la citation peut toujours être copiée à la main",
                          getattr(e, "code", None) == 429, int(delai) if delai.isdigit() else None,
                          getattr(e, "code", None)) from None
    if len(contenu) > taille_max:
        raise ErreurCopie(f"page trop grande (plus de {taille_max // 1024 // 1024} Mo)")
    return contenu, type_


def _wikipedia(url: str) -> tuple[str, str] | None:
    """(hôte, titre) d'un article Wikipédia, sinon None."""
    p = urlsplit(url)
    hote = (p.hostname or "").lower().replace(".m.wikipedia.org", ".wikipedia.org")
    if not hote.endswith(".wikipedia.org") or not p.path.startswith("/wiki/"):
        return None
    return hote, unquote(p.path[len("/wiki/"):]).replace("_", " ")


def charger(url: str, telecharger=None) -> dict:
    """Le texte d'une page web : {texte, lien, chargee_le, version, titre}, et les « auteurs » et la « parution »
    que la page déclare. Wikipédia : l'article seul, par son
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
        return {"texte": pdf_en_texte(contenu), "lien": url, "chargee_le": maintenant(), "version": None,
                "titre": None}
    texte, infos = _decoder(contenu, type_), {}
    if "html" in type_.lower() or re.search(r"<(html|body|p)\b", texte[:5000], re.IGNORECASE):
        infos = infos_html(texte)
        titre, texte = html_en_texte(texte)
        titre = infos.pop("titre", None) or titre
    else:
        titre = None
    if not texte.strip():
        raise ErreurCopie("la page ne contient pas de texte lisible (page faite en JavaScript ?)")
    return {"texte": texte, "lien": url, "chargee_le": maintenant(), "version": None, "titre": titre, **infos}


def _decoder(contenu: bytes, type_: str) -> str:
    """Le jeu de caractères annoncé par le serveur, sinon par la page ; sinon UTF-8, ou celui des vieilles pages."""
    jeu = re.search(r"charset=[\"']?([\w-]+)", type_ + " " + contenu[:3000].decode("ascii", errors="ignore"))
    for nom in (jeu.group(1) if jeu else None, "utf-8"):
        try:
            return contenu.decode(nom) if nom else contenu.decode("utf-8")
        except (LookupError, UnicodeDecodeError):
            continue
    return contenu.decode("cp1252", errors="replace")


def pdf_en_texte(contenu: bytes) -> str:
    """Le texte d'un PDF, une section « ## Page N » par page (le numéro du fichier, pas celui imprimé), par l'outil
    « pdftotext » s'il est installé sur ce poste."""
    outil = shutil.which("pdftotext")
    if not outil:
        raise ErreurCopie("le texte d'un PDF ne se lit pas sur ce poste (il faut l'outil « pdftotext ») : joindre le "
                          "fichier à la source")
    r = subprocess.run([outil, "-enc", "UTF-8", "-", "-"], input=contenu, capture_output=True, check=False)
    pages = []
    for n, page in enumerate(r.stdout.decode("utf-8", errors="replace").split("\f"), 1):
        page = re.sub("\u00ad\\s*", "", page)  # mot coupé en fin de ligne
        lignes = [" ".join(p.split()) for p in re.split(r"\n\s*\n", page)]
        if any(lignes):
            pages.append(f"## Page {n}\n\n" + "\n\n".join(p for p in lignes if p))
    if not pages:
        raise ErreurCopie("ce PDF ne contient pas de texte lisible (pages scannées ?) : joindre le fichier à la source")
    return "\n\n".join(pages)


class _Infos(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.metas: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            d = dict(attrs)
            nom = d.get("name") or d.get("property") or d.get("itemprop")
            valeur = " ".join((d.get("content") or "").split())
            if nom and valeur and "modif" not in nom.lower():  # la date de mise à jour n'est pas la parution
                self.metas.append((re.split(r"[:._]", nom.lower())[-1], valeur))


def _prenom_nom(auteur: str) -> str:
    """« Nom, Prénom » (catalogues de bibliothèque) → « Prénom Nom », comme les fiches."""
    m = re.fullmatch(r"([^,\s]+(?: [^,\s]+)?), ([^,\s]+(?: [^,\s]+)?)", auteur)
    return f"{m[2]} {m[1]}" if m else auteur


def infos_html(html: str) -> dict:
    """Ce que la page déclare sur elle-même dans ses balises « meta », quel que soit le vocabulaire (« author »,
    « citation_author », « dc.creator », « article:published_time »…) : {titre, auteurs, parution}, absents si non dits."""
    p = _Infos()
    p.feed(html)
    titres = [v for n, v in p.metas if n == "title"]
    auteurs = [_prenom_nom(v) for n, v in p.metas if n in ("author", "creator") and re.match(r"[^\W\d_]", v)
               and not references.est_url(v)]
    dates = [m.group(0) for n, v in p.metas if n in ("date", "time", "issued", "datepublished")
             and (m := re.match(r"\d{4}(?:-\d{2}(?:-\d{2})?)?(?!\d)", v.replace("/", "-")))]
    return ({"titre": titres[0]} if titres else {}) | ({"auteurs": list(dict.fromkeys(auteurs))} if auteurs else {}) \
        | ({"parution": dates[0]} if dates else {})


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
        self.vers_une_note = False  # dans un lien vers un endroit de la page (« #note37 »)

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORES:
            self.ignore += 1
        elif tag == "a":
            self.vers_une_note = (dict(attrs).get("href") or "").startswith("#")
        elif tag == "title":
            self.dans_title = not self.titre_page  # le premier : les suivants titrent des images SVG
        elif re.fullmatch(r"h[1-6]", tag) and not self.ignore:
            self.niveau = int(tag[1])
            self.morceaux.append("\n\n" + "#" * max(2, self.niveau) + " ")
        elif tag in self.BLOCS and not self.ignore:
            self.morceaux.append("\n")

    def handle_endtag(self, tag):
        if tag in self.IGNORES:
            self.ignore = max(0, self.ignore - 1)
        elif tag == "a":
            self.vers_une_note = False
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
        elif not self.ignore and not self._appel_de_note(data):
            if self._numero_de_paragraphe(data):
                self.morceaux.pop()
            self.morceaux.append(re.sub(r"\s+", " ", data))

    def _numero_de_paragraphe(self, data: str) -> bool:
        """Le morceau d'avant n'est qu'un numéro en début de paragraphe, collé à la phrase (« 13Bien que… »)."""
        return len(self.morceaux) > 1 and re.fullmatch(r"\d{1,4}", self.morceaux[-1]) is not None \
            and self.morceaux[-2].endswith("\n") and data[:1].isalpha() and data[:1].isupper()

    def _appel_de_note(self, data: str) -> bool:
        """Le numéro d'une note collé au texte (« 70 000 morts³⁷ ») : il fausserait la phrase citée. Le numéro en tête
        de la note elle-même, en début de ligne, reste."""
        avant = self.morceaux[-1] if self.morceaux else ""
        return self.vers_une_note and bool(re.fullmatch(r"\s*[\[(]?(\d{1,3}|\*+)[\])]?\s*", data)) \
            and bool(avant) and not avant[-1].isspace()


def html_en_texte(html: str) -> tuple[str | None, str]:
    """(titre, texte) d'une page HTML : paragraphes séparés par une ligne vide, titres en ``## …``."""
    p = _Texte()
    p.feed(html)
    lignes = [ligne.strip() for ligne in "".join(p.morceaux).splitlines()]
    texte = re.sub(r"\n{3,}", "\n\n", "\n".join(lignes)).strip()
    texte = re.sub(r"^(#{2,6}) *\n+", "", texte, flags=re.MULTILINE)  # titre vide
    return (p.titre_page.strip() or None), texte

