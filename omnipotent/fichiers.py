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

from omnipotent.tableaux import EXTENSIONS as TABLEAUX
from omnipotent.tableaux import ErreurTableau, est_tableau
from omnipotent.tableaux import verifier as verifier_tableau

DOSSIER = "fichiers"
ATTENTE = "fichiers-en-attente"  # à côté de la base : envoyés mais pas encore enregistrés (mode Modifier)
# seulement des images (choix de Kothor) ; pas de SVG, qui peut contenir du code
IMAGES = {".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".gif": b"GIF8",
          ".webp": b"RIFF", ".bmp": b"BM", ".avif": None, ".ico": b"\x00\x00\x01\x00"}
# documents qu'une source peut porter (en plus des jeux de données) : un PDF, ou un texte (dont la copie du texte
# d'une page, ``textes_sources``) ; le texte est seulement lu, jamais affiché comme une page (pas de code exécuté)
DOCUMENTS = {".pdf": b"%PDF", ".txt": None, ".md": None, ".html": None, ".htm": None}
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
    return TABLEAUX.get(extension(nom)) or mimetypes.guess_type(nom)[0]


def verifier_image(contenu: bytes, nom: str) -> None:
    """Refuse ce qui n'est pas une image (d'après l'extension, et le début du contenu)."""
    ext = extension(nom)
    if ext not in IMAGES:
        raise ErreurFichier(f"« {nom} » n'est pas une image : seuls les formats "
                            f"{', '.join(e[1:] for e in IMAGES)} sont acceptés")
    signature = IMAGES[ext]
    if ext == ".avif":
        ok = contenu[4:8] == b"ftyp"
    elif ext == ".webp":
        ok = contenu.startswith(signature) and contenu[8:12] == b"WEBP"
    else:
        ok = contenu.startswith(signature)
    if contenu and not ok:
        raise ErreurFichier(f"« {nom} » ne contient pas une image {ext[1:]} lisible")


def verifier_document(contenu: bytes, nom: str) -> None:
    ext = extension(nom)
    signature = DOCUMENTS[ext]
    if signature and contenu and not contenu.startswith(signature):
        raise ErreurFichier(f"« {nom} » ne contient pas un document {ext[1:]} lisible")
    if signature is None and b"\x00" in contenu[:8192]:
        raise ErreurFichier(f"« {nom} » n'est pas un fichier texte")


def ranger(dossier: str | Path, contenu: bytes, nom: str, tableaux: bool = False) -> str:
    """Écrit le contenu dans ``dossier`` (le dossier des fichiers) s'il n'y est pas déjà ; renvoie son chemin.
    ``tableaux`` (fichier d'une source) : accepte aussi un jeu de données (CSV, TSV, TAB, ``tableaux.py``) et un
    document (PDF, texte)."""
    if tableaux and est_tableau(nom):
        try:
            verifier_tableau(contenu, nom)
        except ErreurTableau as e:
            raise ErreurFichier(str(e)) from None
    elif tableaux and extension(nom) in DOCUMENTS:
        verifier_document(contenu, nom)
    else:
        verifier_image(contenu, nom)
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


def deplacer(depuis: Path, vers: Path, relatif: str) -> None:
    """Range un fichier en attente (mode Modifier) dans le dossier des données, une fois enregistré."""
    cible = Path(vers) / relatif
    source = Path(depuis) / relatif
    if cible.exists() or not source.is_file():
        return
    cible.parent.mkdir(parents=True, exist_ok=True)
    temporaire = cible.with_name(cible.name + ".partiel")
    temporaire.write_bytes(source.read_bytes())
    temporaire.replace(cible)
    source.unlink(missing_ok=True)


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
