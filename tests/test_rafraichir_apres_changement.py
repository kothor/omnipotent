"""Page principale et aperçu à jour après un changement (Kothor, 18/12) : chaque enregistrement le dit au reste de
l'interface ; la page et l'aperçu rechargent leurs données sur place EN GARDANT ce qui n'est pas encore enregistré
(ex. un tag entraîné ajouté au tag ouvert dans l'aperçu apparaît sur la page du modèle à gauche)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"
avec_node = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")


def lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def _node(tmp_path, corps):
    script = tmp_path / "essai.mjs"
    script.write_text(f"globalThis.window = new EventTarget();\n"
                      f"const m = await import({json.dumps((SRC / 'changements.js').as_uri())});\n{corps}",
                      encoding="utf-8")
    return subprocess.run(["node", str(script)], capture_output=True, text=True, check=True).stdout.split("\n")


@avec_node
def test_l_autre_cote_se_recharge_pas_celui_qui_enregistre(tmp_path):
    sortie = _node(tmp_path, """
const page = {}, apercu = {}; const vus = [];
m.suivreChangements(page, () => vus.push("page"));
const arreter = m.suivreChangements(apercu, () => vus.push("aperçu"));
m.suivreChangements(null, () => vus.push("liste"));
m.annoncerChangement(apercu);   // l'aperçu enregistre : la page et la liste se rechargent
m.annoncerChangement();         // la barre de gauche (ranger un modèle…) : tout le monde
arreter(); m.annoncerChangement(page);
console.log(vus.join(","));
""")
    assert sortie[0] == "page,liste,page,aperçu,liste,liste"


@avec_node
def test_fiche_en_modification_garde_ce_qui_n_est_pas_enregistre(tmp_path):
    sortie = _node(tmp_path, """
const avant = { noms: [{ texte: "PANI" }], etat_redaction: "brouillon", statut_canonique: "canon", note: "a",
  champs: [{ champ: "devise", valeur: "x" }, { champ: "debut", valeur: "1917-10-25" }, { champ: "fin", valeur: "1921" }] };
const apres = { noms: [{ texte: "PANI (renommé)" }], etat_redaction: "à relire", statut_canonique: "canon", note: "b",
  champs: [{ champ: "devise", valeur: "y" }, { champ: "debut", valeur: "1917-11-07" }, { champ: "fin", valeur: "1922" },
           { champ: "chef", valeur: "Makhno" }] };
// la note et la fin ont été tapées (pas enregistrées) ; « début » est une date écrite en julien
const form = { nom: "PANI", etat: "brouillon", statut: "canon", note: "tapée", aClasser: [{ ref: "nature:x" }],
  champs: { devise: "x", debut: "J1917-10-12", fin: "1930" }, initiaux: { debut: "J1917-10-12" }, calendriers: { debut: "Julien" } };
m.reprendreFormulaire(form, avant, apres, (code, v) => code === "debut" ? "J" + v : v);
console.log(JSON.stringify([form.nom, form.etat, form.note, form.champs, form.initiaux, form.aClasser.length]));
""")
    assert json.loads(sortie[0]) == [
        "PANI (renommé)", "à relire", "tapée",
        {"devise": "y", "debut": "J1917-11-07", "fin": "1930", "chef": "Makhno"}, {"debut": "J1917-11-07"}, 1]


def test_chaque_page_suit_les_changements():
    for nom in ("Fiche.svelte", "Modele.svelte", "Tag.svelte", "Liste.svelte"):
        assert "suivreChangements(" in lire(nom), nom
    # l'enregistrement d'un tag prévient enfin le reste (il ne le faisait pas)
    tag = lire("Tag.svelte").split("async function enregistrer()")[1].split("\n  }\n")[0]
    assert "annoncerChangement(moi)" in tag
    assert "annoncerChangement(moi)" in lire("Modele.svelte").split("async function enregistrer()")[1]
    assert "annoncerChangement(moi)" in lire("Fiche.svelte")
    # le modèle et le tag se rechargent sans toucher à leurs changements en attente
    for nom in ("Modele.svelte", "Tag.svelte"):
        rappel = lire(nom).split("suivreChangements(moi,")[1].split("\n")[0]
        assert "attente" not in rappel, nom
