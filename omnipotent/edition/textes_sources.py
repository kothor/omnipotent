"""Lecture : la copie du texte d'une source (``omnipotent/textes_sources.py``) et son adresse."""

import sqlite3

from omnipotent import fichiers, references, textes_sources

CHAMP_URL = "champ:Source:url"


def copie(cx: sqlite3.Connection, source: str) -> dict | None:
    """Le fichier qui donne le texte de la source : sa dernière copie (``sorte`` « copie »), sinon un fichier
    texte joint à la source (« fichier » : son texte tel quel), sinon None."""
    r = cx.execute("SELECT chemin FROM piece_jointe WHERE objet_id = ? AND legende = ? ORDER BY id DESC LIMIT 1",
                   (source, textes_sources.LEGENDE)).fetchone()
    if r:
        return {"chemin": r[0], "sorte": "copie"}
    for chemin, legende in cx.execute("SELECT chemin, legende FROM piece_jointe WHERE objet_id = ? ORDER BY id",
                                      (source,)):
        if fichiers.extension(chemin) in textes_sources.TEXTES:
            return {"chemin": chemin, "sorte": "fichier", "nom": legende}
    return None


def adresse(cx: sqlite3.Connection, source: str) -> str | None:
    r = cx.execute("SELECT texte FROM valeur WHERE objet_id = ? AND champ_id = ? ORDER BY id LIMIT 1",
                   (source, CHAMP_URL)).fetchone()
    return r[0] if r and r[0] and r[0].startswith(("http://", "https://")) else None


def source_de_adresse(cx: sqlite3.Connection, url: str) -> str | None:
    """La source (hors corbeille) de cette adresse, même écrite autrement (``references.cle_url``)."""
    cle = references.cle_url(url)
    for sid, u in cx.execute("SELECT v.objet_id, v.texte FROM valeur v JOIN objet o ON o.id = v.objet_id "
                             "WHERE v.champ_id = ? AND o.supprime_le IS NULL ORDER BY o.cree_le, o.id", (CHAMP_URL,)):
        if references.est_url(u) and references.cle_url(u) == cle:
            return sid
    return None
