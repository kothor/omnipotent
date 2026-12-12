"""Fabrique omnipotent.ico (icône du raccourci Windows) à partir du dessin du logo.

Le logo de référence est interface/public/logo.svg ; ce script redessine les mêmes formes avec
Pillow (pas de dépendance pour lire le SVG). À relancer seulement si le logo change :
    python outils/logo.py        (demande : pip install pillow)
"""

from pathlib import Path

from PIL import Image, ImageDraw

FOND, OR, BLEU = "#161a24", "#d9a441", "#7fb4e6"


def dessiner(taille: int) -> Image.Image:
    k = 8  # dessin 8 fois plus grand puis réduit : bords lisses
    e = taille * k / 64  # unités du SVG (64 × 64) → pixels
    img = Image.new("RGBA", (taille * k, taille * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def cercle(cx, cy, r, **opts):
        d.ellipse([(cx - r) * e, (cy - r) * e, (cx + r) * e, (cy + r) * e], **opts)

    cercle(32, 32, 30, fill=FOND)
    cercle(32, 32, 26, outline=OR, width=round(3 * e))
    # orbite inclinée : ellipse dessinée à plat puis tournée de 30°
    orbite = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(orbite).ellipse([10 * e, 24 * e, 54 * e, 40 * e], outline=BLEU, width=round(2.5 * e))
    img.alpha_composite(orbite.rotate(30, center=(32 * e, 32 * e), resample=Image.BICUBIC))
    cercle(32, 32, 9, fill=OR)
    cercle(49.5, 22, 3.2, fill=BLEU)
    return img.resize((taille, taille), Image.LANCZOS)


if __name__ == "__main__":
    cible = Path(__file__).resolve().parent.parent / "omnipotent.ico"
    tailles = [16, 24, 32, 48, 64, 128, 256]
    images = [dessiner(t) for t in tailles]
    images[-1].save(cible, sizes=[(t, t) for t in tailles], append_images=images[:-1])
    print(f"écrit : {cible}")
