# ruff: noqa: F811  (fixture « depots » reprise des tests du bouton « Mettre à jour »)
"""Mise à jour du code à l'ouverture (omnipotent.bat, Kothor 17/12) : la nouvelle version est prise toute seule,
une fois l'interface construite sur GitHub ; l'encadré « Mettre à jour » ne sert que quand omnipotent est ouvert."""

import hashlib
from pathlib import Path

from omnipotent import __main__ as principal
from omnipotent import mise_a_jour
from omnipotent.mise_a_jour import au_lancement
from tests.test_mise_a_jour import construire_interface, depots, ecrire, fusionner_pr, git, tete  # noqa: F401

ICI = Path(__file__).parent
BAT = ICI.parent / "omnipotent.bat"


def lancer(depots, dormir=lambda s: None, attente=180):
    dit = []
    r = au_lancement(depots.pc, attente=attente, pause=10, afficher=dit.append, dormir=dormir)
    return r, dit


def test_une_pr_fusionnee_est_prise_toute_seule(depots):
    fusionner_pr(depots.dev, 130, "Correctif", {"omnipotent/coeur.py": "VERSION = 2\n"})
    r, dit = lancer(depots)
    assert r["code"] == "mis-a-jour" and [p["numero"] for p in r["prs"]] == [130]
    assert tete(depots.pc) == tete(depots.github, "main")
    assert (depots.pc / "omnipotent" / "coeur.py").read_text(encoding="utf-8") == "VERSION = 2\n"
    assert any("#130" in d for d in dit)


def test_rien_de_neuf_rien_a_dire(depots):
    r, dit = lancer(depots)
    assert r["code"] == "a-jour" and dit == []


def test_attend_l_interface_meme_si_le_pull_a_deja_pris_la_fusion(depots):
    """Ouvert juste après une fusion : le « git pull » du lanceur prend le code sans son interface ;
    on attend que GitHub l'ait construite, puis on la prend."""
    fusionner_pr(depots.dev, 131, "Nouvel écran", {"interface/src/App.svelte": "<p>2</p>"})
    git(depots.pc, "pull", "-q", "--ff-only")  # ce que fait omnipotent.bat juste avant
    attentes = []

    def dormir(s):
        attentes.append(s)
        if len(attentes) == 2:
            construire_interface(depots.dev, "<p>interface 2</p>")

    r, dit = lancer(depots, dormir)
    assert attentes == [10, 10] and r["code"] == "mis-a-jour"
    assert (depots.pc / "omnipotent" / "statique" / "index.html").read_text(encoding="utf-8") == "<p>interface 2</p>"
    assert "en préparation" in dit[0]


def test_interface_trop_longue_a_construire_on_ouvre_quand_meme(depots):
    fusionner_pr(depots.dev, 132, "Nouvel écran", {"interface/src/App.svelte": "<p>2</p>"})
    avant = tete(depots.pc)
    r, dit = lancer(depots, attente=30)
    assert r["code"] == "erreur" and tete(depots.pc) == avant  # ni code neuf sans interface, ni blocage
    assert len([d for d in dit if "en préparation" in d]) == 3 and "version actuelle" in dit[-1]


def test_code_modifie_sur_le_pc_dit_en_clair(depots):
    fusionner_pr(depots.dev, 133, "Correctif", {"omnipotent/coeur.py": "VERSION = 3\n"})
    ecrire(depots.pc, "omnipotent/coeur.py", "VERSION = 'à moi'\n")
    avant = tete(depots.pc)
    r, dit = lancer(depots)
    assert r["code"] == "erreur" and tete(depots.pc) == avant
    assert "modifiés sur ce PC" in dit[0] and "version actuelle" in dit[0]


def test_pas_d_internet_on_ouvre_quand_meme(depots):
    git(depots.pc, "remote", "set-url", "origin", str(depots.tmp / "introuvable.git"))
    r, _ = lancer(depots)
    assert r["code"] in ("a-jour", "erreur") and r["prs"] == []


def test_commande_jamais_en_echec(monkeypatch):
    vu = []
    monkeypatch.setattr(mise_a_jour, "au_lancement", lambda code, afficher: vu.append(code) or {"code": "erreur"})
    assert principal.main(["mettre-a-jour"]) == 0 and vu == [principal.RACINE]


def test_le_lanceur_met_a_jour_avant_d_ouvrir():
    lignes = BAT.read_text(encoding="utf-8").splitlines()
    pull = next(i for i, ligne in enumerate(lignes) if ligne.startswith("git pull -q --ff-only"))
    maj = next(i for i, ligne in enumerate(lignes) if "-m omnipotent mettre-a-jour" in ligne)
    composants = next(i for i, ligne in enumerate(lignes) if "pip install" in ligne)
    ouverture = next(i for i, ligne in enumerate(lignes) if "-m omnipotent interface" in ligne)
    assert pull < maj < composants < ouverture


def test_le_debut_du_lanceur_ne_bouge_pas():
    """Windows relit un .bat en cours au même endroit, octet par octet : le « git pull » de l'ancien lanceur
    réécrit ce fichier pendant qu'il tourne. Tout ce qui précède la fin du pull doit rester identique."""
    contenu = BAT.read_bytes()
    fin_du_pull = contenu.index(b"\r\n", contenu.index(b"git pull -q --ff-only")) + 2
    assert hashlib.sha256(contenu[:fin_du_pull]).hexdigest()[:16] == "e25565b9d2be8fc8"
