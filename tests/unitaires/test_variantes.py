"""Tests des variantes promises au test : options de la cible (src/cible.py), src/variantes.py et
scores_par_classe (src/test_final.py), sur données fictives."""

import numpy as np
import pandas as pd
import pytest

from src.cible import classer, construire_passages, ecarts_et_decrochages, reference_mediane, restructurations
from src.config import charger_config
from src.test_final import dans_les_plus_a_risque, scores_par_classe
from src.variantes import VARIANTES, classe_rapport, config_variante, suite_non_confirmable

pytestmark = pytest.mark.unitaire


@pytest.fixture
def config():
    return charger_config()


def panel_exemple():
    """Exemple de tests/unitaires/test_cible.py : A +4,44 %, B −24,89 %, C −8,36 %, D absent, E sous le seuil."""
    lignes = [("A", 2023, "EJ_A", 124_000), ("A", 2024, "EJ_A", 129_500), ("B", 2023, "EJ_B", 22_500),
              ("B", 2024, "EJ_B", 16_900), ("C", 2023, "EJ_C", 6_700), ("C", 2024, "EJ_C", 6_140),
              ("D", 2023, "EJ_D", 9_300), ("E", 2023, "EJ_E", 325), ("E", 2024, "EJ_E", 325)]
    return pd.DataFrame(lignes, columns=["fi", "an", "fi_ej", "activite"])


def identite_vide():
    return pd.DataFrame({"fi": pd.Series(dtype=str), "an": pd.Series(dtype=int)})


def test_reference_mediane_calcul_a_la_main(config):
    ref = reference_mediane(construire_passages(panel_exemple(), config))
    assert ref[2023] == pytest.approx(6_140 / 6_700 - 1)               # médiane de +4,44 %, −24,89 %, −8,36 %
    p = ecarts_et_decrochages(construire_passages(panel_exemple(), config), config, reference="mediane")
    assert p.set_index("fi").loc["C", "ecart_points"] == pytest.approx(0.0)


def test_par_defaut_la_regle_retenue(config):
    passages = construire_passages(panel_exemple(), config)
    pd.testing.assert_frame_equal(ecarts_et_decrochages(passages, config),
                                  ecarts_et_decrochages(passages, config, "ponderee", "fixe"))
    with pytest.raises(ValueError):
        ecarts_et_decrochages(passages, config, reference="moyenne")
    with pytest.raises(ValueError):
        restructurations(classer(passages, panel_exemple(), config), panel_exemple(), identite_vide(), config,
                         regle="autre")


def test_tukey_borne_de_l_annee(config):
    r = np.random.default_rng(0)
    fi = [f"S{i}" for i in range(200)]
    t1 = 10_000 * (1 + r.normal(0, 0.08, 200))
    t1[:5] = 6_000.0                                                           # 5 fortes baisses (−40 %)
    panel = pd.DataFrame({"fi": fi * 2, "an": [2023] * 200 + [2024] * 200, "fi_ej": fi * 2,
                          "activite": np.r_[np.full(200, 10_000.0), t1]})
    p = ecarts_et_decrochages(construire_passages(panel, config), config, seuil="tukey")
    q1, q3 = p["ecart_points"].quantile([0.25, 0.75])
    assert (p["decrochage"] == (p["ecart_points"] < q1 - 1.5 * (q3 - q1))).all()
    assert 0 < p["decrochage"].sum() < 20


def test_sans_fusions_ne_retire_plus_un_site_cite(config):
    panel = pd.DataFrame({"fi": ["X", "Y", "Y"], "an": [2023, 2023, 2024],
                          "fi_ej": ["EX", "EY", "EY"], "activite": [5_000.0, 50_000.0, 50_000.0]})
    identite = pd.DataFrame({"fi": ["Y"], "an": [2024], "fifu1": ["X"]})
    classes = classer(construire_passages(panel, config), panel, config)
    actuelle = restructurations(classes, panel, identite, config).set_index("fi")
    sans = restructurations(classes, panel, identite, config, regle="sans_fusions").set_index("fi")
    assert actuelle.loc["X", "restructuration_probable"] == 1 and sans.loc["X", "restructuration_probable"] == 0


def test_ancienne_regle_groupe_qui_ne_decroche_pas(config):
    # A perd 1 000, B (même groupe) croît comme la France : compensation < 50 % (pas une restructuration),
    # mais le groupe ne décroche pas et a 2 sites : restructuration selon l'ancienne règle.
    panel = pd.DataFrame({"fi": ["A", "A", "B", "B", "H", "H"], "an": [2023, 2024] * 3,
                          "fi_ej": ["G", "G", "G", "G", "K", "K"],
                          "activite": [2_000.0, 1_000.0, 100_000.0, 103_000.0, 1_000_000.0, 1_030_000.0]})
    classes = classer(construire_passages(panel, config), panel, config)
    actuelle = restructurations(classes, panel, identite_vide(), config).set_index("fi")
    ancienne = restructurations(classes, panel, identite_vide(), config, regle="ancienne").set_index("fi")
    assert actuelle.loc["A", "restructuration_probable"] == 0
    assert ancienne.loc["A", "restructuration_probable"] == 1
    assert ancienne.loc["B", "restructuration_probable"] == 0                  # y = 0


def test_ancienne_regle_site_seul_qui_decroche(config):
    # B est seul dans son groupe et décroche : son groupe décroche aussi, pas de restructuration.
    panel = panel_exemple()
    classes = classer(construire_passages(panel, config), panel, config)
    c = restructurations(classes, panel, identite_vide(), config, regle="ancienne").set_index("fi")
    assert c.loc["B", "classe"] == "decrochage" and c.loc["B", "restructuration_probable"] == 0


def test_config_variante_ne_touche_pas_l_original(config):
    c = config_variante(config, VARIANTES["poids_1_3"][1])
    assert c["activite"]["poids_partielle"] == pytest.approx(1 / 3) and config["activite"]["poids_partielle"] == 0.5
    assert config_variante(config, VARIANTES["sans_reprise"][1])["cible"]["reprise"]["active"] is False
    with pytest.raises(KeyError):
        config_variante(config, {("cible", "inconnue"): 1})
    assert VARIANTES["base"][1:] == ({}, {}, None)
    assert len(VARIANTES) == 15


def test_suite_non_confirmable():
    classes = pd.DataFrame({"fi": ["a", "b", "c", "d"], "t": [2024, 2024, 2024, 2023], "t1": [2025, 2025, 2025, 2024],
                            "classe": ["sortie", "sortie", "decrochage", "sortie"]})
    identite = pd.DataFrame({"fi": ["a", "c", "d"], "an": [2025, 2025, 2024]})
    assert suite_non_confirmable(classes, identite, 2025).tolist() == [True, False, False, False]


def test_classe_rapport():
    lignes = pd.DataFrame({"fi": ["s", "d", "f", "m", "x"], "t": [2023] * 5, "y": [0, 1, 1, 1, 1],
                           "classe": ["stable", "decrochage", "sortie", "sortie", "sortie"]})
    panel = pd.DataFrame({"fi": ["s", "d", "f", "m", "x", "d"], "an": [2023] * 5 + [2024],
                          "activite": [5000.0] * 6})
    identite = pd.DataFrame({"fi": ["m", "x"], "an": [2025, 2024]})
    smr = pd.DataFrame({"fi": ["m"], "an": ["2025"], "gde": ["SSR_TOT"], "jouhc": ["100"], "jouhp": [None]})
    assert classe_rapport(lignes, panel, identite, smr, 2025).tolist() == [
        "stable", "décrochage", "fermeture", "arrêt du MCO", "fermeture ou arrêt du MCO"]


def test_scores_par_classe_et_plus_a_risque():
    r = np.random.default_rng(3)
    n = 400
    classe = np.array(["stable"] * n, dtype=object)
    for debut in (0, 200):                                                     # 18 cas par année, k = 20
        classe[debut:debut + 15], classe[debut + 15:debut + 18] = "décrochage", "fermeture"
    p = np.where(classe == "stable", r.random(n) * 0.5, 0.5 + r.random(n) * 0.5)
    lignes = pd.DataFrame({"fi": [str(i) for i in range(n)], "t": np.r_[np.full(200, 2023), np.full(200, 2024)],
                           "y": (classe != "stable").astype(int), "classe_rapport": classe, "p": p})
    assert dans_les_plus_a_risque(lignes, "p").sum() == 40                    # 10 % de 200, deux années
    s = scores_par_classe(lignes, "p", "classe_rapport", 0.05).set_index("classe")
    assert s.at["décrochage", "cas"] == 30 and not s.at["décrochage", "trop_peu_de_cas"]
    assert s.at["fermeture", "trop_peu_de_cas"] and s.at["fermeture", "dans_les_plus_a_risque"] == 6
    assert s.at["décrochage", "roc_auc"] == pytest.approx(1.0) and s.at["décrochage", "rappel_plus_a_risque"] == 1.0
