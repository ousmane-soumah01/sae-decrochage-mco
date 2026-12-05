"""Tests du test final (src/test_final.py), sur données fictives."""
import time

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import average_precision_score, brier_score_loss

from src.test_final import (bootstrap_test, brier_pondere, calibration_par_dixieme, marquer_lancement,
                            poids_bootstrap_par_site, pr_auc_ponderee, precision_parmi_les_k, quintiles_de_taille,
                            scores_par_sous_groupe, scores_test, verifier_premier_lancement)


def lignes_fictives(sites=700, graine=0):
    """Deux années (2023, 2024), chaque site présent les deux années ; p informative pour « bon »."""
    r = np.random.default_rng(graine)
    fi = np.r_[np.arange(sites), np.arange(sites)].astype(str)
    t = np.r_[np.full(sites, 2023), np.full(sites, 2024)]
    risque = r.normal(size=sites)[np.r_[np.arange(sites), np.arange(sites)]]
    y = (r.random(2 * sites) < 1 / (1 + np.exp(-(risque * 1.5 - 3)))).astype(int)
    return pd.DataFrame({"fi": fi, "t": t, "y": y, "classe": np.where(y == 1, "decrochage", "stable"),
                         "bon": 1 / (1 + np.exp(-(risque * 1.5 - 3))), "naif": r.random(2 * sites),
                         "hasard": np.full(2 * sites, y.mean())})


def test_un_seul_lancement(tmp_path):
    fichier = verifier_premier_lancement(tmp_path)
    marquer_lancement(fichier, {"etat": "commencé"})
    with pytest.raises(RuntimeError, match="déjà été lancé"):
        verifier_premier_lancement(tmp_path)


def test_pr_auc_ponderee_egale_sklearn_avec_ex_aequo():
    r = np.random.default_rng(1)
    y = (r.random(500) < 0.1).astype(int)
    p = np.round(r.random(500), 1)                                   # beaucoup d'ex aequo
    w = r.integers(0, 4, size=(3, 500))
    attendu = [average_precision_score(y, p, sample_weight=wi) for wi in w]
    assert np.allclose(pr_auc_ponderee(y, p, w), attendu, atol=1e-12)
    assert np.isclose(pr_auc_ponderee(y, p, np.ones(500)), average_precision_score(y, p))
    assert np.isclose(pr_auc_ponderee(y, np.full(500, 0.3), np.ones(500)), y.mean())   # hasard : la part de y = 1
    assert np.isnan(pr_auc_ponderee(y, p, np.where(y == 1, 0, 1)))  # tirage sans y = 1
    assert np.isclose(brier_pondere(y, p, w[0]), brier_score_loss(y, p, sample_weight=w[0]))


def test_bootstrap_un_site_emporte_ses_deux_annees():
    sites = np.array(["a", "b", "c", "a", "b", "c"])
    w = poids_bootstrap_par_site(sites, 1000, np.random.default_rng(0))
    assert np.array_equal(w[:, :3], w[:, 3:]) and (w[:, :3].sum(axis=1) == 3).all()


def test_bootstrap_reproductible_et_centre():
    lignes = lignes_fictives()
    colonnes = {"F": "bon", "N": "naif", "H": "hasard"}
    debut = time.time()
    a, ecarts = bootstrap_test(lignes, colonnes, "F", ["N", "H"], 4000, 42, paquet=1000)
    duree = time.time() - debut
    b, _ = bootstrap_test(lignes, colonnes, "F", ["N", "H"], 4000, 42, paquet=1000)
    pd.testing.assert_frame_equal(a, b)
    r = a.set_index("statistique")
    attendu = np.mean([average_precision_score(g["y"], g["bon"]) for _, g in lignes.groupby("t")])
    assert np.isclose(r.at["pr_auc_F", "estimation"], attendu)
    assert r.at["pr_auc_F", "borne_basse_95"] < attendu < r.at["pr_auc_F", "borne_haute_95"]
    assert r.at["pr_auc_F_moins_N", "borne_basse_95"] > 0          # le bon modèle bat nettement un score au hasard
    assert len(ecarts["N"]) == 4000
    print(f"bootstrap : 4 000 tirages en {duree:.1f} s sur {len(lignes)} lignes")


def test_scores_test_moyenne_des_annees():
    lignes = lignes_fictives()
    t = scores_test(lignes, "bon", 0.05)
    toutes = t[t["population"] == "toutes"].set_index("annee")
    assert np.isclose(toutes.at["moyenne", "pr_auc"], toutes.loc[["2023", "2024"], "pr_auc"].mean())
    assert t[t["population"] == "decrochages"]["brier"].isna().all()


def test_calibration_et_precision_parmi_les_k():
    y = np.array([1, 0, 1, 0, 0, 0, 0, 0, 0, 1])
    p = np.array([0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05])
    k = precision_parmi_les_k(y, p, [1, 3, 10]).set_index("k")
    assert k.at[1, "precision"] == 1 and k.at[3, "vrais_y1"] == 2 and np.isclose(k.at[3, "rappel"], 2 / 3)
    assert k.at[10, "rappel"] == 1
    c = calibration_par_dixieme(np.r_[y, y], np.r_[p, p], groupes=5)
    assert c["lignes"].sum() == 20 and (c["lignes"] == 4).all() and c["p_annoncee"].is_monotonic_increasing


def test_quintiles_bornes_de_l_entrainement_et_sous_groupes():
    q, bornes = quintiles_de_taille(np.arange(1, 101), [1, 20, 21, 50, 100, 1000])
    assert list(q) == [1, 1, 2, 3, 5, 5] and len(bornes) == 4
    lignes = lignes_fictives().assign(groupe=lambda d: np.where(d["fi"].astype(int) < 30, "petit", "grand"))
    s = scores_par_sous_groupe(lignes, "bon", "groupe", 0.05).set_index("modalite")
    assert bool(s.at["grand", "trop_peu_de_cas"]) is False
    assert s.at["petit", "y1"] < 10 and bool(s.at["petit", "trop_peu_de_cas"])
