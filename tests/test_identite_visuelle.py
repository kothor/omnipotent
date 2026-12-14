"""Identité visuelle « Brique » : couleurs et polices en variables, polices libres embarquées, icône
cohérente avec la palette (logo de l'interface et icône du raccourci Windows)."""

import json
import re
import struct
import zlib
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
INTERFACE = RACINE / "interface"
STYLE = INTERFACE / "src" / "style.css"

COULEUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(|(?<![\w-])(?:white|black)(?![\w-])")


def _styles():
    """(fichier, texte CSS) : style.css et les blocs <style> des composants."""
    yield STYLE.name, STYLE.read_text(encoding="utf-8")
    for f in sorted((INTERFACE / "src").glob("*.svelte")):
        for bloc in re.findall(r"<style[^>]*>(.*?)</style>", f.read_text(encoding="utf-8"), re.DOTALL):
            yield f.name, bloc


def _variables(css: str) -> dict[str, str]:
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", css))


def _bloc_sombre(css: str) -> str:
    debut = css.index("@media (prefers-color-scheme: dark)")
    return css[debut:css.index("\n}\n", debut)]


def test_couleurs_ecrites_seulement_dans_les_variables():
    fautes = []
    for nom, css in _styles():
        for ligne in re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL).splitlines():
            # hors des déclarations --variable: valeur;, aucune couleur écrite en dur
            reste = re.sub(r"--[\w-]+\s*:[^;]*;", "", ligne)
            if COULEUR.search(reste):
                fautes.append(f"{nom} : {ligne.strip()}")
    assert not fautes, "couleurs en dur :\n" + "\n".join(fautes)


def test_pas_de_blanc_pur_et_meme_variables_dans_les_deux_themes():
    css = STYLE.read_text(encoding="utf-8")
    assert not re.search(r"#fff\b|#ffffff\b|(?<![\w-])white(?![\w-])", css, re.IGNORECASE)
    clair = _variables(css[:css.index("@media (prefers-color-scheme: dark)")])
    sombre = _variables(_bloc_sombre(css))
    couleurs_claires = {k for k, v in clair.items() if COULEUR.search(v)}
    assert {"--fond", "--panneau", "--texte", "--accent", "--sur-accent"} <= couleurs_claires
    # le thème sombre ne redéfinit que des variables du thème beige (pas de nom à part)
    assert set(sombre) <= set(clair)
    assert clair["--fond"].strip().lower() == "#f1ebe0" and sombre["--fond"].strip().lower() == "#191817"


def test_polices_libres_livrees_avec_l_appli():
    deps = json.loads((INTERFACE / "package.json").read_text(encoding="utf-8"))["dependencies"]
    assert "@fontsource-variable/archivo" in deps
    assert "@fontsource-variable/atkinson-hyperlegible-next" in deps
    main = (INTERFACE / "src" / "main.js").read_text(encoding="utf-8")
    assert "@fontsource-variable/archivo/" in main and "@fontsource-variable/atkinson-hyperlegible-next/" in main
    v = _variables(STYLE.read_text(encoding="utf-8"))
    assert "Archivo" in v["--police-titre"] and "Atkinson Hyperlegible Next" in v["--police-texte"]


def test_icone_aux_couleurs_de_la_palette():
    css = STYLE.read_text(encoding="utf-8")
    palette = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b", css)}
    logo = (INTERFACE / "public" / "logo.svg").read_text(encoding="utf-8")
    couleurs = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b", logo)}
    assert couleurs and couleurs <= palette
    sombre = _variables(_bloc_sombre(css))
    assert sombre["--accent"].strip().lower() in couleurs  # le rouge brique de l'interface


def test_icone_du_raccourci_windows_de_16_a_256_px_aux_memes_couleurs():
    donnees = (RACINE / "omnipotent.ico").read_bytes()
    _, genre, n = struct.unpack("<HHH", donnees[:6])
    assert genre == 1
    tailles, plus_grande = set(), None
    for i in range(n):
        largeur, _, _, _, _, _, taille, debut = struct.unpack("<BBBBHHII", donnees[6 + 16 * i:22 + 16 * i])
        tailles.add(largeur or 256)
        if (largeur or 256) == 256:
            plus_grande = donnees[debut:debut + taille]
    assert {16, 32, 48, 256} <= tailles
    # l'image 256 px est un PNG : à mi-hauteur, le bord gauche est le fond charbon de la palette
    assert plus_grande[:8] == b"\x89PNG\r\n\x1a\n"
    pixel = _pixel_png(plus_grande, 8, 128)
    assert all(abs(a - b) < 12 for a, b in zip(pixel[:3], (0x19, 0x18, 0x17), strict=True))


def _pixel_png(png: bytes, x: int, y: int) -> tuple[int, ...]:
    """Pixel (x, y) d'un PNG RVBA 8 bits non entrelacé, sans bibliothèque d'images."""
    largeur, _, profondeur, genre = struct.unpack(">IIBB", png[16:26])
    assert (profondeur, genre) == (8, 6)
    idat, i = b"", 8
    while i < len(png):
        n, nom = struct.unpack(">I4s", png[i:i + 8])
        if nom == b"IDAT":
            idat += png[i + 8:i + 8 + n]
        i += 12 + n
    brut, pas = zlib.decompress(idat), largeur * 4
    precedente = bytearray(pas)
    for ligne in range(y + 1):
        filtre, donnees = brut[ligne * (pas + 1)], brut[ligne * (pas + 1) + 1:(ligne + 1) * (pas + 1)]
        cour = bytearray(pas)
        for j in range(pas):
            a = cour[j - 4] if j >= 4 else 0
            b = precedente[j]
            c = precedente[j - 4] if j >= 4 else 0
            if filtre == 0:
                pred = 0
            elif filtre == 1:
                pred = a
            elif filtre == 2:
                pred = b
            elif filtre == 3:
                pred = (a + b) // 2
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else b if pb <= pc else c
            cour[j] = (donnees[j] + pred) & 0xFF
        precedente = cour
    return tuple(precedente[x * 4:x * 4 + 4])
