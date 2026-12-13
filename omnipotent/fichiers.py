"""Fichiers joints aux fiches (images, cartes, documents), rangés hors de la base.

Le contenu est écrit dans le dossier des données, sous ``fichiers/<2 caractères>/<empreinte>.<extension>`` :
il voyage avec la synchronisation (git), comme les fiches. La base ne garde que ce chemin, dans
``piece_jointe`` (avec le type et la légende). Le nom du fichier est l'empreinte de son contenu : la même
image jointe deux fois n'est stockée qu'une fois, et un fichier écrit n'est jamais modifié (pas de conflit
possible entre le PC et le cloud).

Dans une note, une image jointe s'écrit ``![légende](fichier:ab/abcdef….png)`` ; à l'affichage, le lien
devient l'adresse où l'interface la lit (``/api/fichiers/…``).
"""

import hashlib
import mimetypes
import re
from pathlib import Path

DOSSIER = "fichiers"
TAILLE_MAX = 20 * 1024 * 1024  # GitHub refuse au-delà de 100 Mo et avertit dès 50 Mo : on reste bien en dessous
CHEMIN = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{20,64}(\.[a-z0-9]{1,8})?$")
SCHEMA = "fichier:"
LIEN_NOTE = re.compile(r"\(fichier:([0-9a-f]{2}/[0-9a-f]{20,64}(?:\.[a-z0-9]{1,8})?)\)")
URL = "/api/fichiers/"


class ErreurFichier(Exception):
    pass


def extension(nom: str) -> str:
    ext = Path(nom).suffix.lower()
    return ext if re.fullmatch(r"\.[a-z0-9]{1,8}", ext) else ""


def chemin_pour(contenu: bytes, nom: str) -> str:
    """Chemin relatif (dans le dossier des fichiers) d'un contenu : son empreinte, et l'extension du nom."""
    # 24 caractères : assez pour ne jamais se confondre, et pas 32 (la longueur des identifiants Notion,
    # que l'interface transforme en liens vers les fiches)
    empreinte = hashlib.sha256(contenu).hexdigest()[:24]
    return f"{empreinte[:2]}/{empreinte}{extension(nom)}"


def type_mime(nom: str) -> str | None:
    return mimetypes.guess_type(nom)[0]


def ranger(dossier: str | Path, contenu: bytes, nom: str) -> str:
    """Écrit le contenu dans ``dossier`` (le dossier des fichiers) s'il n'y est pas déjà ; renvoie son chemin."""
    if not contenu:
        raise ErreurFichier("le fichier est vide")
    if len(contenu) > TAILLE_MAX:
        raise ErreurFichier(f"le fichier fait {len(contenu) / 1024 / 1024:.1f} Mo : au plus "
                            f"{TAILLE_MAX // 1024 // 1024} Mo (il serait recopié dans chaque synchronisation)")
    relatif = chemin_pour(contenu, nom)
    cible = Path(dossier) / relatif
    if not cible.exists():
        cible.parent.mkdir(parents=True, exist_ok=True)
        temporaire = cible.with_name(cible.name + ".partiel")
        temporaire.write_bytes(contenu)
        temporaire.replace(cible)
    return relatif


def trouver(dossiers: list[Path], relatif: str) -> Path | None:
    """Le fichier sur le disque, cherché dans ces dossiers dans l'ordre (None s'il n'y est pas).
    Seuls les chemins de la forme rangée sont acceptés : rien d'autre du disque ne peut être lu."""
    if not CHEMIN.match(relatif or ""):
        return None
    for d in dossiers:
        f = Path(d) / relatif
        if f.is_file():
            return f
    return None


def dans_la_note(markdown: str) -> set[str]:
    """Les fichiers joints qu'une note affiche déjà (``fichier:…``)."""
    return set(LIEN_NOTE.findall(markdown or ""))


def note_avec_adresses(markdown: str) -> str:
    """La note, où ``fichier:…`` devient l'adresse lue par l'interface."""
    return LIEN_NOTE.sub(lambda m: f"({URL}{m.group(1)})", markdown or "")
