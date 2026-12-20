"""Tests unitaires de src/cases_vides.py, sur de petits exemples calculés à la main."""

import numpy as np
import pandas as pd
import pytest

from src.cases_vides import (CAPACITES, MedianeEtIndicateurs, activite_vide_a_zero, capacites_annee_avant,
                             preparer_cases_vides, remplir_capacites_annee_avant)

pytestmark = pytest.mark.unitaire


def ligne(**valeurs):
    """Une ligne avec toutes les quantités à 1, sauf celles données."""
    base = {f"{m}_{d}": 1.0 for m in ("lit", "jli", "jou", "sejhc", "sej0", "pla", "sejhp")
            for d in ("med", "chi", "obs", "mco")}
    base.update(valeurs)
    return base


def test_mediane_des_valeurs_declarees_et_indicateur():
    # pla_med déclaré : 4, 10, vide, 2, 6 -> médiane de (2, 4, 6, 10) = 5 ; l'établissement 3 reçoit 5
    # et vide_pla_med = 1, les autres 0.
    entr = pd.DataFrame({"pla_med": [4, 10, np.nan, 2, 6], "lit_med": [1, 2, 3, 4, 5]}, dtype=float)
    x = MedianeEtIndicateurs(["pla_med", "lit_med"]).fit_transform(entr)
    assert x["pla_med"].tolist() == [4, 10, 5, 2, 6]
    assert x["vide_pla_med"].tolist() == [0, 0, 1, 0, 0]
    assert "vide_lit_med" not in x  # aucune case vide à l'entraînement : pas d'indicateur


def test_la_validation_recoit_la_mediane_de_l_entrainement():
    entr = pd.DataFrame({"a": [1.0, 2.0, np.nan, 100.0]})
    val = pd.DataFrame({"a": [np.nan, 7.0]})
    x = MedianeEtIndicateurs(["a"]).fit(entr).transform(val)
    assert x["a"].tolist() == [2.0, 7.0]  # médiane de (1, 2, 100), pas de la validation
    assert x["vide_a"].tolist() == [1.0, 0.0]


def test_colonnes_toujours_vides_ensemble_partagent_un_indicateur():
    entr = pd.DataFrame({"jou_chi": [1.0, np.nan, 3.0], "sejhc_chi": [5.0, np.nan, 6.0], "b": [np.nan, 1.0, 2.0]})
    imp = MedianeEtIndicateurs(["jou_chi", "sejhc_chi", "b"]).fit(entr)
    assert list(imp.indicateurs_) == ["vide_jou_chi", "vide_b"]


def test_colonne_sans_valeur_declaree_refusee():
    with pytest.raises(ValueError, match="sans aucune valeur"):
        MedianeEtIndicateurs(["a"]).fit(pd.DataFrame({"a": [np.nan, np.nan]}))


def test_activite_vide_a_zero_seulement_si_capacite_nulle():
    t = pd.DataFrame([ligne(jou_chi=np.nan, lit_chi=0.0),          # 0 lit -> 0
                      ligne(jou_chi=np.nan, lit_chi=12.0),         # lits déclarés -> reste vide
                      ligne(sejhp_obs=np.nan, pla_obs=0.0),        # 0 place -> 0
                      ligne(sej0_med=np.nan, lit_med=np.nan),      # sej0 : lit vide compté 0 -> 0
                      ligne(sej0_med=np.nan, lit_med=30.0)])       # sej0 avec des lits -> reste vide
    r, comptes = activite_vide_a_zero(t)
    assert r.loc[0, "jou_chi"] == 0 and np.isnan(r.loc[1, "jou_chi"])
    assert r.loc[2, "sejhp_obs"] == 0
    assert r.loc[3, "sej0_med"] == 0 and np.isnan(r.loc[4, "sej0_med"])
    assert comptes["jou_chi"] == 1 and comptes["sej0_med"] == 1


def test_capacite_de_l_annee_d_avant():
    # Site A : présent en 2016 avec pla_obs = 0 ; site B : présent en 2016, pla_obs vide ;
    # site C : absent en 2016 ; site D : présent en 2016 (12) et en 2018 (99), t = 2017.
    panel = pd.DataFrame([{"fi": f, "an": an, **{c: 1.0 for c in CAPACITES}} for f, an in
                          (("A", 2016), ("B", 2016), ("D", 2016), ("D", 2018))])
    panel["pla_obs"] = [0.0, np.nan, 12.0, 99.0]
    table = pd.DataFrame([{"fi": f, "t": 2017, **ligne(pla_obs=np.nan)} for f in "ABCD"])
    avant = capacites_annee_avant(table, panel)
    assert avant["site_present_t_1"].tolist() == [True, True, False, True]
    r, remplies = remplir_capacites_annee_avant(table, avant)
    assert r.loc[0, "pla_obs"] == 0          # 0 déclaré en t-1 : gardé
    assert np.isnan(r.loc[1, "pla_obs"])     # vide en t-1 aussi : reste vide
    assert np.isnan(r.loc[2, "pla_obs"])     # absent en t-1 : reste vide
    assert r.loc[3, "pla_obs"] == 12         # t-1, jamais t+1 (99)
    assert remplies["pla_obs"].tolist() == [True, False, False, True]


def test_une_capacite_declaree_en_t_n_est_pas_remplacee():
    panel = pd.DataFrame([{"fi": "A", "an": 2016, **{c: 50.0 for c in CAPACITES}}])
    table = pd.DataFrame([{"fi": "A", "t": 2017, **ligne(lit_med=30.0)}])
    r, remplies = remplir_capacites_annee_avant(table, capacites_annee_avant(table, panel))
    assert r.loc[0, "lit_med"] == 30 and not remplies.to_numpy().any()


def test_preparer_cases_vides_indicateur_a_zero_quand_t_1_est_repris():
    # Entraînement : A (pla_obs repris de t-1 = 8), B (vide, sans t-1 -> médiane + indicateur).
    panel = pd.DataFrame([{"fi": "A", "an": 2016, **{c: 8.0 for c in CAPACITES}}])
    entr = pd.DataFrame([{"fi": "A", "t": 2017, **ligne(pla_obs=np.nan)},
                         {"fi": "B", "t": 2017, **ligne(pla_obs=np.nan)},
                         {"fi": "C", "t": 2017, **ligne(pla_obs=2.0)},
                         {"fi": "E", "t": 2017, **ligne(pla_obs=4.0)}])
    val = pd.DataFrame([{"fi": "Z", "t": 2018, **ligne(pla_obs=np.nan)}])
    xa, xv = preparer_cases_vides(entr, val, ["pla_obs"], capacites_annee_avant(entr, panel),
                                  capacites_annee_avant(val, panel))
    # médiane de (8, 2, 4) = 4
    assert xa["pla_obs"].tolist() == [8, 4, 2, 4]
    assert xa["vide_pla_obs"].tolist() == [0, 1, 0, 0]
    assert xv["pla_obs"].tolist() == [4] and xv["vide_pla_obs"].tolist() == [1]
