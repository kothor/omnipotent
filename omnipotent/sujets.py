"""Une fiche = une introduction puis un article fait de sujets (Kothor, 23/12). Tout reste dans la note Markdown :

    Une phrase d'introduction.

    ## Les marins
    Certitude : Probable

    Ce qui s'est passé, et ce qu'on en conclut.[^1]

    ### Raisonnement

    - Ce que disent les sources, et leur croisement.[^2]

- introduction : la première ligne de la note, si c'est du texte (pas un titre, une liste, une image…) ;
- sujet : un titre du plus haut niveau de la note, et tout ce qui le suit jusqu'au prochain ;
- certitude : la ligne « Certitude : X » juste sous le titre, facultative. Les valeurs et ce qu'elles veulent dire sont
  dans la table ``certitude`` (commande ``certitude``), pas ici ;
- raisonnement : ce qui suit un sous-titre « Raisonnement ».

Du texte entre l'introduction et le premier titre fait un sujet sans titre : une ancienne note se lit donc sans rien
perdre. ``assembler`` refait la note."""

import re

CERTITUDE = "Certitude"
RAISONNEMENT = "Raisonnement"
TRAVAIL = ("À revoir",)  # anciennes notes de travail : un sujet gardé replié à l'écran

TITRE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
LIGNE_CERTITUDE = re.compile(rf"^{CERTITUDE}[ \t\u00a0\u202f]*:[ \t\u00a0\u202f]*(\S.*?)[ \t]*$", re.IGNORECASE)
CODE = re.compile(r"^[ \t]*(```|~~~)")
# débuts de ligne qui ne sont pas une phrase : titre, liste, citation, tableau, image, code, trait
PAS_UNE_PHRASE = re.compile(r"^(?:#{1,6}\s|[-*+•]\s|\d+[.)]\s|>|\||!\[|<|```|~~~|-{3,}$|\*{3,}$)")
# ancienne écriture d'un sujet, sur une seule ligne : « • Pouvoir : il dirige… »
ETIQUETTE = re.compile(r"^•[ \t]+([^\W\d_][^:\n\[\]()/]{0,59}?)[ \t\u00a0\u202f]+:[ \t\u00a0\u202f]+(\S.*)$")


def _titres(lignes: list[str]) -> dict[int, tuple[int, str]]:
    """{numéro de ligne: (niveau, titre)}, hors des blocs de code."""
    res, code = {}, False
    for i, ligne in enumerate(lignes):
        if CODE.match(ligne):
            code = not code
        elif not code and (m := TITRE.match(ligne)):
            res[i] = (len(m.group(1)), m.group(2))
    return res


def _sujet(titre: str, lignes: list[str], niveau: int) -> dict:
    certitude = None
    premiere = next((i for i, x in enumerate(lignes) if x.strip()), None)
    if titre and premiere is not None and (m := LIGNE_CERTITUDE.match(lignes[premiere].strip())):
        certitude, lignes = m.group(1), lignes[premiere + 1:]
    coupe = next((i for i, (n, t) in _titres(lignes).items()
                  if n > niveau and t.casefold() == RAISONNEMENT.casefold()), None)
    texte, raisonnement = (lignes, []) if coupe is None else (lignes[:coupe], lignes[coupe + 1:])
    return {"titre": titre, "certitude": certitude, "texte": "\n".join(texte).strip("\n"),
            "raisonnement": "\n".join(raisonnement).strip("\n")}


def decouper(note: str | None) -> dict:
    """{"introduction", "sujets": [{"titre", "certitude", "texte", "raisonnement"}], "niveau"} (niveau des titres)."""
    lignes = (note or "").replace("\r\n", "\n").split("\n")
    titres = _titres(lignes)
    niveau = min((n for n, _ in titres.values()), default=2)
    debuts = [i for i, (n, _) in titres.items() if n == niveau]
    avant = lignes[:debuts[0]] if debuts else lignes
    introduction = ""
    premiere = next((i for i, x in enumerate(avant) if x.strip()), None)
    if premiere is not None and not PAS_UNE_PHRASE.match(avant[premiere].strip()):
        introduction, avant = avant[premiere].strip(), avant[premiere + 1:]
    sujets = [_sujet("", avant, niveau)] if any(x.strip() for x in avant) else []
    for debut, fin in zip(debuts, [*debuts[1:], len(lignes)], strict=False):
        sujets.append(_sujet(titres[debut][1], lignes[debut + 1:fin], niveau))
    return {"introduction": introduction, "sujets": sujets, "niveau": niveau}


def a_afficher(note: str | None) -> dict | None:
    """L'article à montrer sujet par sujet, si la note en a la forme : une introduction et des sujets tous titrés. Chaque
    sujet dit s'il s'agit de notes de travail (« travail »). None : une ancienne note, montrée telle quelle."""
    article = decouper(note)
    if not article["introduction"] or not article["sujets"] or not all(s["titre"] for s in article["sujets"]):
        return None
    return {**article, "sujets": [{**s, "travail": s["titre"] in TRAVAIL} for s in article["sujets"]]}


def assembler(introduction: str, sujets: list[dict], niveau: int = 2) -> str:
    """La note de cette introduction et de ces sujets (l'inverse de ``decouper``)."""
    blocs = [introduction.strip()]
    for s in sujets:
        if s.get("titre"):
            tete = f"{'#' * niveau} {s['titre'].strip()}"
            blocs.append(tete + (f"\n{CERTITUDE} : {s['certitude']}" if s.get("certitude") else ""))
        blocs.append((s.get("texte") or "").strip("\n"))
        if (s.get("raisonnement") or "").strip():
            blocs += [f"{'#' * (niveau + 1)} {RAISONNEMENT}", s["raisonnement"].strip("\n")]
    return "\n\n".join(b for b in blocs if b.strip())


def depuis_l_ecran(introduction: str, sujets: list[dict], niveau: int = 2) -> str:
    """``assembler``, après contrôle : un sujet entièrement vide est oublié, les autres ont un titre (seul le premier peut
    s'en passer : le texte d'une ancienne note)."""
    from omnipotent.edition import ErreurEdition
    gardes = [s for s in sujets if any((s.get(k) or "").strip() for k in ("titre", "texte", "raisonnement"))]
    for i, s in enumerate(gardes):
        if not s["titre"].strip() and (i or s.get("certitude") or s["raisonnement"].strip()):
            raise ErreurEdition("donner un titre à chaque sujet")
    return assembler(introduction, gardes, niveau)


def etiquettes_en_sujets(note: str) -> tuple[str, list[str]]:
    """Chaque ligne « • Pouvoir : … » devient un sujet « Pouvoir » ; le texte ne change pas, sauf sa majuscule.
    Renvoie la note et les titres posés : aucun si des titres sont déjà là avant (l'étiquette est dans un sujet), ou si
    d'autres « • » n'ont pas d'étiquette (c'est une liste)."""
    lignes = note.replace("\r\n", "\n").split("\n")
    etiquettes = {i: m for i, x in enumerate(lignes) if (m := ETIQUETTE.match(x))}
    if not etiquettes:
        return note, []
    titres = _titres(lignes)
    if any(i < max(etiquettes) for i in titres) or any(
            x.startswith("•") for i, x in enumerate(lignes) if i not in etiquettes):
        return note, []
    niveau = min((n for n, _ in titres.values()), default=2)
    sortie: list[str] = []
    for i, ligne in enumerate(lignes):
        if i not in etiquettes:
            sortie.append(ligne)
            continue
        while sortie and not sortie[-1].strip():
            sortie.pop()
        titre, texte = etiquettes[i].groups()
        sortie += ([""] if sortie else []) + [f"{'#' * niveau} {titre}", "", texte[0].upper() + texte[1:]]
        if i + 1 < len(lignes) and i + 1 in titres:
            sortie.append("")
    return "\n".join(sortie), [m.group(1) for m in etiquettes.values()]
