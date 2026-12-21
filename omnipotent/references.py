"""Référence d'une source : la même page écrite de deux façons doit retomber sur la même source.

``cle_url`` ramène une adresse à une forme unique : sans « http(s) », sans « www. », sans la version mobile de
Wikipédia (« fr.m.wikipedia »), sans l'ancre (« #section » : c'est l'endroit cité, pas la source), avec les
caractères encodés décodés (« %28 » = « ( », « %C3%A9 » = « é »), espaces = « _ » et sans « / » final.
Exemple : « https://en.wikipedia.org/wiki/Treaty_of_Bassein_%281802%29 » et
« http://en.m.wikipedia.org/wiki/Treaty_of_Bassein_(1802)/ » donnent la même clé."""

import re
from urllib.parse import unquote, urlsplit

URL = re.compile(r"https?://", re.IGNORECASE)


def est_url(texte: str | None) -> bool:
    return bool(texte and URL.match(texte.strip()))


def cle_url(url: str) -> str:
    """Clé de comparaison d'une adresse (voir le module)."""
    s = urlsplit(url.strip())
    hote = s.netloc.lower().removeprefix("www.")
    hote = re.sub(r"^([a-z-]+)\.m\.(wikipedia|wiktionary|wikisource)\.org$", r"\1.\2.org", hote)
    chemin = unquote(s.path).replace(" ", "_").rstrip("/")
    requete = unquote(s.query)
    return hote + chemin + ("?" + requete if requete else "")
