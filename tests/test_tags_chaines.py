"""Entraînements de tags en chaîne (A entraîne B qui entraîne C…) : comptés de proche en proche, et montrés
collés les uns aux autres sur les pages Modèle et Tag, le premier vert (retirable), les suivants bleus (Kothor, 16/12)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import tags
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    cx = _preparer(ouvrir(b))
    _cadre(cx)
    e = ed.Edition(cx, "Kothor")
    for nom in ("Datation", "Chronologie", "Calendrier civil", "Annexe"):
        e.creer_terme("cadre", nom)
    # Histoire → Datation → Chronologie → Calendrier civil → Datation (boucle) ; Histoire → Annexe
    e.regler_tag("cadre:Histoire", {"cadre:Datation": "obligatoire", "cadre:Annexe": "obligatoire"})
    e.regler_tag("cadre:Datation", {"cadre:Chronologie": "obligatoire"})
    e.regler_tag("cadre:Chronologie", {"cadre:Calendrier civil": "obligatoire"})
    e.regler_tag("cadre:Calendrier civil", {"cadre:Datation": "obligatoire"})
    cx.commit()
    cx.close()
    return b


def test_modele_chaine_dans_l_ordre(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    lignes = client.get("/api/modeles/Événement").json()["tags"]
    assert [(x["libelle"], x["entraine_par"], x["attache"]) for x in lignes] == [
        ("Histoire", None, False), ("Annexe", "Histoire", True), ("Datation", "Histoire", True),
        ("Chronologie", "Datation", True), ("Calendrier civil", "Chronologie", True)]
    assert lignes[0]["propre"]


def test_page_tag_suite_recursive_sans_boucle(base):
    cx = ouvrir(base)
    client = TestClient(creer_app(base, auteur="Kothor"))
    t = client.get("/api/tag", params={"id": tags.tag_id(cx, "cadre:Histoire")}).json()
    par = {e["libelle"]: e for e in t["entraine"]}
    assert par["Annexe"]["suite"] == []
    assert [(s["libelle"], s["par"]) for s in par["Datation"]["suite"]] == [
        ("Chronologie", "Datation"), ("Calendrier civil", "Chronologie")]


def test_fiche_du_modele_a_toute_la_chaine(base):
    cx = ouvrir(base)
    d = tags.du_modele(cx, cx.execute("SELECT objet_id FROM type WHERE code = 'Événement'").fetchone()[0])
    noms = {tags.nom_court(cx, k) for k, (r, _) in d.items() if r == "obligatoire"}
    assert {"Histoire", "Datation", "Chronologie", "Calendrier civil", "Annexe"} <= noms


def test_ecran_pastilles_collees():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    chaine = (SRC / "ChaineTags.svelte").read_text(encoding="utf-8")
    css = (SRC / "style.css").read_text(encoding="utf-8")
    # un seul dessin de chaîne pour les deux pages (même taille partout)
    assert "<ChaineTags" in modele and "<ChaineTags" in tag and '<li class="chaine">' in chaine
    assert ".tags-modele .chaine { display: flex; }" in css and "--tag-propre-fond" in css
    assert "border-top-left-radius: 0" in css and "border-top-right-radius: 0" in css


def test_tag_entraine_aussi_pose_reste_dans_la_chaine(base):
    cx = ouvrir(base)
    ed.Edition(cx, "Kothor").regler_tags_modele("Événement", {"cadre:Chronologie": "obligatoire"})
    cx.commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    lignes = client.get("/api/modeles/Événement").json()["tags"]
    assert [(x["libelle"], x["niveau"], x["propre"]) for x in lignes] == [
        ("Histoire", 0, True), ("Annexe", 1, False), ("Datation", 1, False), ("Chronologie", 2, True),
        ("Calendrier civil", 3, False)]


def test_page_tag_entraine_aussi_directement(base):
    cx = ouvrir(base)
    ed.Edition(cx, "Kothor").regler_tag("cadre:Datation", {"cadre:Annexe": "obligatoire"})
    cx.commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    t = client.get("/api/tag", params={"id": tags.tag_id(cx, "cadre:Histoire")}).json()
    assert [e["libelle"] for e in t["entraine"]] == ["Datation"]  # Annexe : dans la chaîne de Datation
    assert [(s["libelle"], s["direct"], s["niveau"]) for s in t["entraine"][0]["suite"]] == [
        ("Annexe", True, 1), ("Chronologie", False, 1), ("Calendrier civil", False, 2)]
    # boucle Datation → Chronologie → Calendrier civil → Datation, toutes entraînées ici : une seule chaîne
    ed.Edition(cx, "Kothor").regler_tag("cadre:Histoire", {"cadre:Chronologie": "obligatoire"})
    cx.commit()
    t = client.get("/api/tag", params={"id": tags.tag_id(cx, "cadre:Histoire")}).json()
    assert [e["libelle"] for e in t["entraine"]] == ["Chronologie"]


def test_ecran_point_et_apercu():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    chaine = (SRC / "ChaineTags.svelte").read_text(encoding="utf-8")
    js = (SRC / "modeles.js").read_text(encoding="utf-8")
    # le point vert remplace la croix sur un tag entraîné ; les chaînes se recalculent avant d'enregistrer
    assert 'class="point-tag"' in chaine and "onbasculer" in modele and "onbasculer" in tag
    assert "export function chainesDepuis" in js and "chainesDepuis(" in tag and "api.entrainements()" in modele
    assert "sera entraîné par" in modele and "sera entraîné par" in tag


def test_api_entrainements(base):
    cx = ouvrir(base)
    g = TestClient(creer_app(base, auteur="Kothor")).get("/api/tags/entrainements").json()
    histoire, datation = tags.tag_id(cx, "cadre:Histoire"), tags.tag_id(cx, "cadre:Datation")
    assert datation in g["entraine"][histoire] and g["noms"][datation] == "Datation"


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_apercu_avant_d_enregistrer_lien_double(tmp_path):
    # Kothor, 16/12 : A ↔ B, A posé ; point vert sur B puis × sur A : avant d'enregistrer, B ouvre la chaîne et A
    # y revient en pâle (il sera entraîné par B)
    script = tmp_path / "essai.mjs"
    script.write_text(f"""import {{ chainesTags }} from {json.dumps((SRC / "modeles.js").as_uri())};
const g = {{ entraine: {{ A: ["B"], B: ["A", "C"] }}, noms: {{ A: "A", B: "B", C: "C" }} }};
const lignes = [{{ id: "A", libelle: "A", propre: true, niveau: 0 }}, {{ id: "B", libelle: "B", niveau: 1 }},
                {{ id: "C", libelle: "C", niveau: 2 }}];
const voir = (cs) => cs.map((c) => c.map((x) => x.id + (x.propre ? "*" : "") + (x.apercu ? "~" : "")).join("-")).join(" | ");
console.log(voir(chainesTags(lignes, {{ tags: {{}} }}, {{}}, g)));
console.log(voir(chainesTags(lignes, {{ tags: {{ B: "obligatoire", A: null }} }}, {{}}, g)));
console.log(voir(chainesTags(lignes, {{ tags: {{ A: null }} }}, {{}}, g)));
""", encoding="utf-8")
    sortie = subprocess.run(["node", str(script)], capture_output=True, text=True, check=True).stdout.split("\n")
    assert sortie[:3] == ["A*-B-C", "B*-A~-C", ""]
