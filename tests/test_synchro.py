"""Simule le PC et le cloud : deux copies du même dépôt de données, synchronisées par git."""

import subprocess
from pathlib import Path

import pytest

from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import ErreurSynchro, envoyer, recuperer

ICI = Path(__file__).parent


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def deux_postes(tmp_path):
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for poste in ("pc", "cloud"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste))
    return tmp_path


def nom_de(base, titre_debut):
    cx = ouvrir(base)
    r = cx.execute("SELECT texte FROM nom WHERE texte LIKE ?", (titre_debut + "%",)).fetchone()
    return r[0] if r else None


def test_pc_vers_cloud_et_retour(deux_postes):
    t = deux_postes
    base_pc, base_cloud = t / "pc.db", t / "cloud.db"
    # sur le PC : import puis envoi
    importer(ouvrir(base_pc), Export(ICI / "echantillon"))
    assert envoyer(t / "pc", base_pc, "Import initial")
    # dans le cloud : récupération
    assert recuperer(t / "cloud", base_cloud)
    assert nom_de(base_cloud, "Guerre civile russe") == "Guerre civile russe"
    # dans le cloud : une modification, puis envoi
    _editer(base_cloud, "Guerre civile russe", "Guerre civile russe (1917-1922)", "Claude")
    assert envoyer(t / "cloud", base_cloud, "Précision du titre", auteur="Claude")
    # sur le PC : récupération de la modification
    assert recuperer(t / "pc", base_pc)
    assert nom_de(base_pc, "Guerre civile russe") == "Guerre civile russe (1917-1922)"
    # rien de neuf : pas de reconstruction, pas d'envoi
    assert not recuperer(t / "pc", base_pc)
    assert not envoyer(t / "pc", base_pc, "rien")


def test_envoi_refuse_si_l_autre_cote_a_change(deux_postes):
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    for poste, titre in (("cloud", "A"), ("pc", "B")):
        _editer(t / f"{poste}.db", "Anarchisme", titre, "Kothor")
    envoyer(t / "cloud", t / "cloud.db", "cloud d'abord")
    with pytest.raises(ErreurSynchro, match="refusé"):
        envoyer(t / "pc", t / "pc.db", "pc ensuite")


def _modifier(base, ancien, nouveau):
    _editer(base, ancien, nouveau, "Kothor")


def test_changements_sur_des_fiches_differentes_se_rejoignent(deux_postes):
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    _modifier(t / "cloud.db", "Anarchisme", "Anarchisme (cloud)")
    _modifier(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)")
    envoyer(t / "cloud", t / "cloud.db", "cloud")
    with pytest.raises(ErreurSynchro, match="refusé"):
        envoyer(t / "pc", t / "pc.db", "pc")
    recuperer(t / "pc", t / "pc.db")
    assert envoyer(t / "pc", t / "pc.db", "pc, après récupération")  # envoie ce qui attendait
    recuperer(t / "cloud", t / "cloud.db")
    for base in ("pc.db", "cloud.db"):
        assert nom_de(t / base, "Anarchisme") == "Anarchisme (cloud)"
        assert nom_de(t / base, "Nestor Makhno") == "Nestor Makhno (pc)"


def test_meme_fiche_des_deux_cotes_signale_un_conflit_sans_rien_perdre(deux_postes):
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    _modifier(t / "cloud.db", "Anarchisme", "Anarchisme A")
    _modifier(t / "pc.db", "Anarchisme", "Anarchisme B")
    envoyer(t / "cloud", t / "cloud.db", "cloud")
    with pytest.raises(ErreurSynchro, match="refusé"):
        envoyer(t / "pc", t / "pc.db", "pc")
    with pytest.raises(ErreurSynchro, match="Conflit"):
        recuperer(t / "pc", t / "pc.db")
    assert nom_de(t / "pc.db", "Anarchisme") == "Anarchisme B"


def _editer(base, ancien, nouveau, auteur):
    from omnipotent.edition import Edition
    cx = ouvrir(base)
    Edition(cx, auteur).modifier(ancien, nom=nouveau)
    cx.close()


def test_editions_historisees_sur_des_fiches_differentes_se_rejoignent(deux_postes):
    """Avec l'historique (une ligne par changement), deux postes qui changent des fiches
    différentes ne doivent pas se gêner."""
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    _editer(t / "cloud.db", "Anarchisme", "Anarchisme (cloud)", "Claude")
    envoyer(t / "cloud", t / "cloud.db", "cloud", auteur="Claude")
    _editer(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)", "Kothor")
    with pytest.raises(ErreurSynchro, match="refusé"):
        envoyer(t / "pc", t / "pc.db", "pc")
    recuperer(t / "pc", t / "pc.db")
    assert envoyer(t / "pc", t / "pc.db", "pc, après récupération")
    recuperer(t / "cloud", t / "cloud.db")
    for base in ("pc.db", "cloud.db"):
        assert nom_de(t / base, "Anarchisme") == "Anarchisme (cloud)"
        assert nom_de(t / base, "Nestor Makhno") == "Nestor Makhno (pc)"
        cx = ouvrir(t / base)
        auteurs = {r[0] for r in cx.execute("SELECT auteur FROM historique WHERE auteur != 'import'")}
        assert auteurs == {"Claude", "Kothor"}


def test_recuperer_ne_perd_pas_les_changements_pas_encore_envoyes(deux_postes):
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    _editer(t / "cloud.db", "Anarchisme", "Anarchisme (cloud)", "Claude")
    envoyer(t / "cloud", t / "cloud.db", "cloud", auteur="Claude")
    _editer(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)", "Kothor")  # pas envoyé
    assert recuperer(t / "pc", t / "pc.db")  # récupère le changement du cloud…
    assert nom_de(t / "pc.db", "Anarchisme") == "Anarchisme (cloud)"
    assert nom_de(t / "pc.db", "Nestor Makhno") == "Nestor Makhno (pc)"  # …sans perdre celui du PC
    assert envoyer(t / "pc", t / "pc.db", "pc")
    recuperer(t / "cloud", t / "cloud.db")
    assert nom_de(t / "cloud.db", "Nestor Makhno") == "Nestor Makhno (pc)"


def test_aller_retour_avec_la_conversion_des_fins_de_ligne_de_windows(deux_postes, monkeypatch):
    """Git pour Windows convertit les fins de ligne par défaut (core.autocrlf=true) : la synchro doit
    rester exacte (avant correction : faux changements, puis échec de l'envoi)."""
    config = deux_postes / "gitconfig"
    config.write_text("[core]\n\tautocrlf = true\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    test_recuperer_ne_perd_pas_les_changements_pas_encore_envoyes(deux_postes)
    assert not envoyer(deux_postes / "pc", deux_postes / "pc.db", "rien")


def test_recuperer_ne_relit_que_les_fiches_changees(deux_postes, monkeypatch):
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    _editer(t / "cloud.db", "Anarchisme", "Anarchisme (cloud)", "Claude")
    envoyer(t / "cloud", t / "cloud.db", "cloud", auteur="Claude")
    _editer(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)", "Kothor")  # pas encore envoyé

    import omnipotent.synchro as s

    def interdit(*a, **k):
        raise AssertionError("tout relire n'aurait pas dû être nécessaire")
    monkeypatch.setattr(s, "lire", interdit)
    etapes = []
    assert recuperer(t / "pc", t / "pc.db", progres=lambda e, f, n: etapes.append(e))
    assert "Mise à jour des fiches" in etapes
    assert nom_de(t / "pc.db", "Anarchisme") == "Anarchisme (cloud)"
    assert nom_de(t / "pc.db", "Nestor Makhno") == "Nestor Makhno (pc)"
    assert s.non_envoyes(t / "pc.db") == 0  # mis de côté (commit local), il reste à l'envoyer
    assert envoyer(t / "pc", t / "pc.db", "pc")
    monkeypatch.undo()
    recuperer(t / "cloud", t / "cloud.db")
    assert nom_de(t / "cloud.db", "Nestor Makhno") == "Nestor Makhno (pc)"


def test_synchroniser_en_une_fois_avec_message_automatique(deux_postes):
    from omnipotent.synchro import synchroniser
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    _editer(t / "cloud.db", "Anarchisme", "Anarchisme (cloud)", "Claude")
    _editer(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)", "Kothor")
    r = synchroniser(t / "cloud", t / "cloud.db", "Claude")
    assert r == {"recupere": False, "envoye": True, "message": "1 fiche : Anarchisme (cloud)"}
    r = synchroniser(t / "pc", t / "pc.db", "Kothor")  # récupère le cloud, puis envoie le PC
    assert r["recupere"] and r["envoye"] and r["message"] == "1 fiche : Nestor Makhno (pc)"
    dernier = subprocess.run(["git", "-C", str(t / "pc"), "log", "-1", "--format=%an|%s"], check=True,
                             capture_output=True, text=True).stdout.strip()
    assert dernier == "Kothor|1 fiche : Nestor Makhno (pc)"
    assert synchroniser(t / "cloud", t / "cloud.db", "Claude") == {
        "recupere": True, "envoye": False, "message": "Synchronisation"}
    assert nom_de(t / "cloud.db", "Nestor Makhno") == "Nestor Makhno (pc)"
    assert nom_de(t / "pc.db", "Anarchisme") == "Anarchisme (cloud)"


def test_une_vue_creee_passe_de_l_autre_cote(deux_postes):
    """Le type « Vue », créé au premier besoin, doit partir avec l'envoi partiel."""
    from omnipotent import vues
    from omnipotent.edition import Edition
    t = deux_postes
    importer(ouvrir(t / "pc.db"), Export(ICI / "echantillon"))
    envoyer(t / "pc", t / "pc.db", "Import initial")
    recuperer(t / "cloud", t / "cloud.db")
    cx = ouvrir(t / "pc.db")
    vues.creer_vue(Edition(cx, "Kothor"), "Personnage", "Ma vue", {"colonnes": [{"sorte": "etat"}]})
    cx.close()
    assert envoyer(t / "pc", t / "pc.db", "vue")
    assert recuperer(t / "cloud", t / "cloud.db")
    assert [v["nom"] for v in vues.lister_vues(ouvrir(t / "cloud.db"), "Personnage")] == ["Ma vue"]
