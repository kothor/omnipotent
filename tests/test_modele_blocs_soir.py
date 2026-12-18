"""Page d'un modèle, petits défauts du 17/12 (Kothor) : plus de cadenas entre « Au plus » et « Encart » ; nom des
propriétés en pastille aux couleurs des tags (héritée orange, réglée ici vert, modèle racine rouge) ;
« + Ajouter une propriété » sous le titre de chaque bloc (plus en bas) ; la barre « Enregistrer » reste au-dessus
de la frise au lieu de passer devant."""

import json
import re
import subprocess
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"
PAGE = (SRC / "Modele.svelte").read_text(encoding="utf-8")
CSS = (SRC / "style.css").read_text(encoding="utf-8")


def test_plus_de_cadenas_dans_les_colonnes_au_moins_au_plus():
    assert 'class="verrou"' not in PAGE and ".au-plus .verrou" not in CSS


def test_nom_des_proprietes_aux_couleurs_des_tags():
    assert 'class="nom-propriete"' in PAGE
    assert '<div class={"ligne-propriete " + provenance(p, !!m.parent)}' in PAGE  # classe : voir provenance
    for classe, couleur in [("heritee", "herite"), ("propre", "propre"), ("racine", "modele")]:
        assert re.search(rf"\.ligne-propriete\.{classe} \.nom-propriete \{{ background: var\(--tag-{couleur}-fond\); "
                         rf"color: var\(--tag-{couleur}-texte\); \}}", CSS), classe


def test_ajouter_une_propriete_sous_le_titre_de_chaque_bloc():
    bloc = PAGE[PAGE.index('<section class={"bloc-regle " + regle}'):]
    titre = bloc.index("<h3>{TITRES[regle]}")
    assert bloc.index("{@render ajoutPropriete(regle)}") > titre
    assert PAGE.count("{@render ajoutPropriete(") == 1  # plus de bouton en bas
    assert "if (deposable(p, regle)) regler(p, regle);" in PAGE  # elle va dans le bloc où on l'a ajoutée


def test_barre_enregistrer_au_dessus_de_la_frise():
    # la frise est sous toute la page (18/12) : la barre se colle en bas de ce qui défile, juste au-dessus d'elle
    assert re.search(r"\.barre-edition \{ position: sticky; bottom: 0;", CSS)
    assert ".bord-largeur { position: absolute; top: 0; bottom: var(--frise-hauteur, 0px);" in CSS
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    assert "bind:offsetHeight={hauteurDock}" in frise and '"--frise-hauteur"' in frise


def test_un_bloc_ne_propose_que_ce_qui_peut_y_aller():
    assert "aAjouter(proprietes, ajoutees, ajout.texte, ajout.regle)" in PAGE
    liens = [{"lien": "a", "libelle": "A", "code": "a", "regle": "interdit", "imposee": "interdit", "fiches": 0},
             {"lien": "b", "libelle": "B", "code": "b", "regle": "interdit", "fiches": 0},
             {"lien": "c", "libelle": "C", "code": "c", "regle": "facultatif", "fiches": 0}]
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"const l = {json.dumps(liens)};"
              "console.log(JSON.stringify(['obligatoire', 'interdit', null].map((r) => m.aAjouter(l, [], '', r).map((p) => p.lien))));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == [["b", "c"], ["a", "b", "c"], ["a", "b", "c"]]
