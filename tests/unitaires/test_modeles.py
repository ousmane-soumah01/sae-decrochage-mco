"""Tests unitaires de src/modeles.py : préparations, modèles écrits à la main, catalogue, niveau 2."""

import numpy as np
import pandas as pd
import pytest

from src.cases_vides import CAPACITES
from src.modeles import (AVANT, RATIOS, VALEUR_HORS_PLAGE, CalibrationPlatt, NoyauParzen, PreparationArbres,
                         PreparationLisse, apprendre_platt,
                         catalogue, choisir_reglages, construire, fabrique_predire, groupes_de_variables,
                         predire_probabilites, reapprendre)
from src.variables import QUANTITES_MCO, RETIREES_DES_MODELES, VARIABLES_DU_PASSE

pytestmark = pytest.mark.unitaire

BINAIRES = ["a_pediatrie", "a_geriatrie", "a_unv", "a_urgences", "a_smr", "inc_occupation_superieure_a_1_5",
            "inc_lits_vides_avec_journees", "inc_places_vides_avec_venues", "inc_sej0_superieur_a_sejhc",
            "inc_jou_trop_bas", "inc_lits_zero_avec_journees"]


def table_synthetique(n=240, annees=(2013, 2014, 2015, 2016), graine=0):
    """Table au format de la table de modélisation : y dépend de la taille (petits -> y = 1)."""
    r = np.random.default_rng(graine)
    taille = r.lognormal(8, 1, n)
    t = pd.DataFrame({"fi": [f"{i:09d}" for i in range(n)], "t": np.resize(annees, n)})
    for c in QUANTITES_MCO:
        t[c] = np.round(taille * r.uniform(0.01, 0.2, n))
    t["activite"] = t["jou_mco"] + 0.5 * (t["sejhp_mco"] + t["sej0_mco"])
    t["log_activite"] = np.log1p(t["activite"])
    for c in RATIOS:
        t[c] = r.uniform(0, 1, n)
    t["sites_entite"], t["part_site_dans_entite"] = 1, 1.0
    t["stjr"] = r.choice(["1", "2", "3"], n)
    t["catr"] = r.choice(["CH", "CHU", "CLI"], n)
    t["reg_actuelle"] = r.choice(["11", "76", "outre_mer"], n)
    for c in BINAIRES:
        t[c] = (r.random(n) < 0.1).astype(int)
    for c in CAPACITES:
        t[AVANT + c] = t[c]
    t["y"] = (taille < np.quantile(taille, 0.2)).astype(int)
    t["classe"] = np.where(t["y"] == 1, "decrochage", "stable")
    t["partie"] = "entrainement"
    return t


def test_toutes_les_variables_des_modeles_ont_une_preparation():
    g = groupes_de_variables(table_synthetique(10).columns)
    ranges = [c for v in g.values() for c in v]
    assert len(ranges) == len(set(ranges)) == 51
    assert not set(ranges) & set(RETIREES_DES_MODELES)
    with pytest.raises(ValueError, match="sans groupe"):
        groupes_de_variables(list(table_synthetique(10).columns) + ["nouvelle_variable"])


def test_lisse_sans_case_vide_et_apprise_sur_l_entrainement_seul():
    entr, val = table_synthetique(), table_synthetique(40, graine=1)
    entr.loc[:9, "pla_obs"] = np.nan            # 10 capacités vides sans t-1...
    entr.loc[:9, AVANT + "pla_obs"] = np.nan
    entr.loc[10, "pla_obs"] = np.nan            # ... et une avec t-1 = 7
    entr.loc[10, AVANT + "pla_obs"] = 7.0
    entr.loc[:4, "taux_occupation_mco"] = np.nan
    val.loc[0, "pla_obs"], val.loc[0, AVANT + "pla_obs"] = np.nan, np.nan
    val.loc[1, "taux_occupation_mco"] = 50.0
    prep = PreparationLisse().fit(entr)
    x = prep.transform(val)
    assert np.isfinite(x).all() and x.shape == (40, len(prep.noms_))
    m_entr = prep.matrice(entr)
    assert m_entr.loc[10, "pla_obs"] == pytest.approx(np.log1p(7)) and m_entr.loc[10, "vide_pla_obs"] == 0
    assert m_entr.loc[0, "vide_pla_obs"] == 1
    mediane = entr["pla_obs"].iloc[11:].tolist() + [7.0]     # valeurs déclarées, plus celle reprise de t-1
    assert prep.matrice(val).loc[0, "pla_obs"] == pytest.approx(np.log1p(np.median(mediane)))
    assert prep.matrice(val).loc[1, "taux_occupation_mco"] == pytest.approx(entr["taux_occupation_mco"].quantile(0.99))
    assert np.allclose(prep.transform(entr).mean(axis=0), 0, atol=1e-9)
    assert "sites_entite" not in prep.noms_ and "activite" not in prep.noms_ and "log_activite" in prep.noms_


def test_lisse_ne_lit_pas_y_et_ignore_une_modalite_inconnue():
    entr, val = table_synthetique(), table_synthetique(20, graine=2)
    val = val.drop(columns=["y", "classe"])
    val.loc[0, "catr"] = "INCONNUE"
    prep = PreparationLisse().fit(entr)
    m = prep.matrice(val)
    assert m.loc[0, [c for c in prep.noms_ if c.startswith("catr=")]].sum() == 0


def test_arbres_gardent_les_ratios_vides_et_remplissent_les_incoherences():
    entr = table_synthetique()
    entr.loc[0, "part_partielle_mco"] = np.nan
    entr.loc[1, "lit_med"], entr.loc[1, AVANT + "lit_med"] = np.nan, np.nan
    entr.loc[2, "jou_chi"], entr.loc[2, "lit_chi"] = np.nan, 0.0
    x = PreparationArbres().fit(entr).transform(entr)
    assert np.isnan(x.loc[0, "part_partielle_mco"])                 # ratio qui n'existe pas : gardé vide
    assert x.loc[1, "lit_med"] == entr["lit_med"].median() and x.loc[1, "vide_lit_med"] == 1
    assert x.loc[2, "jou_chi"] == 0                                 # activité vide, 0 lit -> 0
    assert x[QUANTITES_MCO].notna().all().all()
    assert "log_activite" not in x and "sites_entite" not in x
    h = PreparationArbres(ratios_vides="hors_plage").fit(entr).transform(entr)
    assert h.loc[0, "part_partielle_mco"] == VALEUR_HORS_PLAGE and not h.isna().any().any()
    p = PreparationArbres(categories="pandas").fit(entr).transform(entr)
    assert isinstance(p["catr"].dtype, pd.CategoricalDtype)


def test_noyau_de_parzen_calcule_a_la_main():
    # Une ligne par classe : x = 0 (y = 0) et x = 2 (y = 1), a priori 1/2 et 1/2, largeur 1.
    # En x = 1 : densités égales -> 0,5. En x = 2 : φ(0) / (φ(0) + φ(2)) = 1 / (1 + e^-2).
    m = NoyauParzen(largeur=1.0).fit(np.array([[0.0], [2.0]]), np.array([0, 1]))
    p = m.predict_proba(np.array([[1.0], [2.0]]))[:, 1]
    assert p[0] == pytest.approx(0.5) and p[1] == pytest.approx(1 / (1 + np.exp(-2)))


def test_les_19_modeles_apprennent_et_predisent():
    entr, val = table_synthetique(), table_synthetique(60, graine=3)
    noms = list(catalogue(42))
    assert len(noms) == 19
    for nom in noms:
        pipe = construire(nom, 42)
        if nom in ("bagging", "foret", "adaboost"):
            pipe.set_params(modele__n_estimators=10)
        pipe.fit(entr, entr["y"])
        p = pipe.predict_proba(val)[:, 1]
        assert len(p) == 60 and np.isfinite(p).all(), nom
        if nom != "regression_lineaire":
            assert ((p >= 0) & (p <= 1)).all(), nom


def test_les_grilles_portent_sur_des_reglages_existants():
    for nom, (_, _, g) in catalogue(42).items():
        reglages = construire(nom, 42).get_params()
        assert set(g) <= set(reglages), nom


def test_niveau_2_choisit_dans_la_grille_sur_l_entrainement_seul():
    entr = table_synthetique()
    reglages, essais = choisir_reglages("qda", entr, 42)
    assert reglages["modele__reg_param"] in [0.0, 0.1, 0.3, 0.5, 0.9]
    assert len(essais) == 5 and all(e["plis_internes"] == 3 for e in essais)
    assert all(0 <= e["pr_auc_entrainement_interne"] <= 1 for e in essais)
    val = table_synthetique(30, annees=(2017,), graine=4).drop(columns=["y", "classe"])   # y jamais lu
    p, appris = fabrique_predire("qda", 2, 42)(entr, val)
    assert appris["reglages_choisis"] == reglages and len(p) == 30


def test_niveau_2_garde_le_niveau_1_avec_moins_de_3_annees():
    entr = table_synthetique(annees=(2013, 2014))
    p, appris = fabrique_predire("qda", 2, 42)(entr, table_synthetique(20, annees=(2015,), graine=5))
    assert appris["reglages_choisis"].startswith("niveau 1")


def test_acp_parzen_remet_les_composantes_a_variance_1():
    entr = table_synthetique()
    pipe = construire("acp_parzen", 42)
    assert pipe.named_steps["acp"].whiten and pipe.named_steps["modele"].largeur == 0.5
    assert construire("acp_knn", 42).named_steps["acp"].whiten is False      # inchangé pour les autres ACP
    pipe.fit(entr, entr["y"])
    z = pipe[:-1].transform(entr)
    assert z.shape[1] == 5 and np.allclose(z.std(axis=0, ddof=1), 1, atol=1e-6)


def test_lasso_et_elasticnet_sont_reproductibles():
    # liblinear et saga mélangent les lignes au hasard : sans graine, deux apprentissages diffèrent.
    entr, val = table_synthetique(), table_synthetique(60, graine=3)
    for nom in ("lasso", "elasticnet"):
        p1 = construire(nom, 42).fit(entr, entr["y"]).predict_proba(val)[:, 1]
        p2 = construire(nom, 42).fit(entr, entr["y"]).predict_proba(val)[:, 1]
        assert np.array_equal(p1, p2), nom


def test_cart_prend_l_elagage_sur_le_chemin_de_l_entrainement():
    from src.modeles import grille
    g = grille("cart", 42, table_synthetique())
    alphas = sorted({r["modele__ccp_alpha"] for r in g})
    assert alphas[0] == 0.0 and len(alphas) > 1 and len(g) == 3 * len(alphas)


def ajouter_passe(t, graine=7):
    """Les 4 variables du passé, avec des cases vides et des valeurs extrêmes."""
    r = np.random.default_rng(graine)
    t = t.copy()
    t["ecart_passe"] = r.normal(0, 0.15, len(t))
    t.loc[t.index[0], "ecart_passe"] = 4.0                     # valeur extrême
    t["ecart_capacites_passe"] = r.normal(0, 0.1, len(t))
    t.loc[t.index[1:6], ["ecart_passe", "ecart_capacites_passe"]] = np.nan
    t["ecart_passe_abs"] = t["ecart_passe"].abs()
    t["passe_inconnu"] = t["ecart_passe"].isna().astype(int)
    return t


def test_passe_lisse_plafonne_puis_remplit_par_la_mediane():
    entr = ajouter_passe(table_synthetique())
    prep = PreparationLisse().fit(entr)
    assert {"ecart_passe", "ecart_passe_abs", "ecart_capacites_passe", "passe_inconnu"} <= set(prep.noms_)
    assert not any(n.startswith("vide_ecart") for n in prep.noms_)     # passe_inconnu suffit
    m = prep.matrice(entr)
    assert m.loc[0, "ecart_passe"] == pytest.approx(entr["ecart_passe"].quantile(0.99))
    assert m.loc[1, "ecart_passe"] == pytest.approx(entr["ecart_passe"].median())
    assert np.isfinite(prep.transform(entr)).all()
    sans = PreparationLisse().fit(table_synthetique())
    assert not set(sans.noms_) & {"ecart_passe", "passe_inconnu"}      # table sans passé : rien ne change


def test_passe_arbres_garde_les_cases_vides_sauf_adaboost():
    entr = ajouter_passe(table_synthetique())
    x = PreparationArbres().fit(entr).transform(entr)
    assert x.loc[1, "ecart_passe"] != x.loc[1, "ecart_passe"] and x.loc[0, "ecart_passe"] == 4.0   # vide, brut
    h = PreparationArbres(ratios_vides="hors_plage").fit(entr).transform(entr)
    assert h.loc[1, "ecart_passe"] == pytest.approx(entr["ecart_passe"].median()) and not h.isna().any().any()


def test_les_modeles_apprennent_avec_le_passe():
    entr, val = ajouter_passe(table_synthetique()), ajouter_passe(table_synthetique(60, graine=3), graine=8)
    for nom in ("lasso", "acp_logistique", "gradient_boosting", "adaboost", "foret"):
        pipe = construire(nom, 42)
        if nom in ("foret", "adaboost"):
            pipe.set_params(modele__n_estimators=10)
        p = pipe.fit(entr, entr["y"]).predict_proba(val)[:, 1]
        assert np.isfinite(p).all(), nom


def test_passe_sans_information_au_pli_1_ne_change_rien_en_validation():
    # Entraînement sur une seule année sans passé (pli 1 : 2013) : variables toutes vides, indicateur à 1.
    entr = ajouter_passe(table_synthetique(annees=(2013,)))
    entr[["ecart_passe", "ecart_passe_abs", "ecart_capacites_passe"]] = np.nan
    entr["passe_inconnu"] = 1
    val = ajouter_passe(table_synthetique(60, annees=(2014,), graine=3), graine=8)
    m = PreparationLisse().fit(entr).matrice(val)
    assert (m["ecart_passe"] == 0).all() and (m["passe_inconnu"] == 1).all()
    a = PreparationArbres().fit(entr).transform(val)
    assert a["ecart_passe"].isna().all() and (a["passe_inconnu"] == 1).all()
    h = PreparationArbres(ratios_vides="hors_plage").fit(entr).transform(val)
    assert (h["ecart_passe"] == 0).all()
    avec = construire("lasso", 42).fit(entr, entr["y"]).predict_proba(val)[:, 1]
    sans = construire("lasso", 42).fit(entr.drop(columns=VARIABLES_DU_PASSE), entr["y"]).predict_proba(
        val.drop(columns=VARIABLES_DU_PASSE))[:, 1]
    # liblinear : des colonnes constantes en plus changent un peu le chemin de l'optimisation, pas le modèle
    assert np.allclose(avec, sans, rtol=1e-2, atol=1e-6)


def test_platt_garde_l_ordre_et_recale_la_moyenne():
    r = np.random.default_rng(0)
    s = r.uniform(0.001, 0.999, 2000)
    y = (r.random(2000) < 0.05 + 0.1 * (s > 0.9)).astype(int)        # scores bien rangés, beaucoup trop hauts
    c = CalibrationPlatt().fit(s, y)
    p = c.predict(s)
    assert c.a_ > 0 and np.array_equal(np.argsort(p, kind="stable"), np.argsort(s, kind="stable"))
    assert abs(p.mean() - y.mean()) < 0.01 and p.max() < 0.5
    lineaire = CalibrationPlatt(logit=False).fit(np.r_[s, -0.2], np.r_[y, 0])  # score hors de [0 ; 1] accepté
    assert np.isfinite(lineaire.predict([-0.5, 1.5])).all()


def test_platt_logit_borne_pour_les_scores_nuls():
    # 30 % de scores nuls (comme les k voisins) et des scores de 1e-300 (comme Parzen) : le logit reste
    # dans [-13,9 ; 13,9], la pente n'est pas écrasée vers 0, et l'ordre des scores > 1e-20 est gardé.
    r = np.random.default_rng(1)
    s = np.r_[np.zeros(600), np.full(10, 1e-300), r.uniform(0.01, 0.6, 1390)]
    y = (r.random(2000) < np.where(s > 0, 0.02 + 0.3 * s, 0.005)).astype(int)
    c = CalibrationPlatt().fit(s, y)
    assert np.abs(c._f(s)).max() < 13.9 and c.a_ > 0.3
    haut = s > 1e-20
    p = c.predict(s)
    assert np.array_equal(np.argsort(p[haut], kind="stable"), np.argsort(s[haut], kind="stable"))
    assert p[s == 0].max() <= p[haut].min()


def test_platt_appris_sur_l_entrainement_seul():
    entr = table_synthetique()
    c, n = apprendre_platt("lasso", 42, entr)
    assert n == 180 and c.a_ > 0                                   # 2014, 2015, 2016 prédites hors échantillon
    assert apprendre_platt("lasso", 42, table_synthetique(annees=(2013,)))[0] is None
    val = table_synthetique(30, annees=(2017,), graine=4).drop(columns=["y", "classe"])   # y jamais lu
    brut, _ = fabrique_predire("lasso", 1, 42)(entr, val)
    p, appris = fabrique_predire("lasso", 1, 42, platt=True)(entr, val)
    assert appris["platt"]["lignes_hors_echantillon"] == 180
    assert np.array_equal(np.argsort(p, kind="stable"), np.argsort(brut, kind="stable"))
    p1, appris1 = fabrique_predire("lasso", 1, 42, platt=True)(table_synthetique(annees=(2013,)), val)
    assert isinstance(appris1["platt"], str)                       # une seule année : score brut


def test_reapprendre_niveau_2_choisit_sur_tout_l_entrainement():
    entr = table_synthetique(annees=(2013, 2014, 2015, 2016))
    m = reapprendre("qda", 2, 42, entr, annees_min=3)
    attendus, _ = choisir_reglages("qda", entr, 42)
    assert m["reglages"] == attendus and m["essais_internes"] is not None
    assert m["pipeline"].get_params()["modele__reg_param"] == attendus["modele__reg_param"]
    assert m["annees"] == [2013, 2014, 2015, 2016] and m["lignes"] == 240 and m["calibration"] is None


def test_reapprendre_donne_les_probabilites_de_l_experience():
    # Même procédure que dans un pli : mêmes probabilités que fabrique_predire, au niveau 1 et 2, avec Platt.
    entr, val = table_synthetique(annees=(2013, 2014, 2015, 2016)), table_synthetique(60, annees=(2017,), graine=3)
    for nom, niveau in (("lasso", 1), ("qda", 2)):
        p, appris = fabrique_predire(nom, niveau, 42, platt=True)(entr, val)
        m = reapprendre(nom, niveau, 42, entr, platt=True)
        assert np.array_equal(predire_probabilites(m, val), p)
        assert (m["calibration"].a_, m["calibration"].b_) == (appris["platt"]["a"], appris["platt"]["b"])


def test_reapprendre_platt_appris_sur_l_entrainement_seul():
    entr = table_synthetique(annees=(2013, 2014, 2015, 2016))
    m = reapprendre("lasso", 1, 42, entr, platt=True)
    assert m["lignes_hors_echantillon"] == 180                      # 240 lignes moins la première année (60)
    assert reapprendre("lasso", 1, 42, table_synthetique(annees=(2013,)), platt=True)["calibration"] is None


def test_reapprendre_enregistre_puis_relu_memes_probabilites(tmp_path):
    import joblib
    entr, val = table_synthetique(annees=(2013, 2014, 2015, 2016)), table_synthetique(60, annees=(2017,), graine=3)
    m = reapprendre("lasso", 1, 42, entr, platt=True)
    joblib.dump(m, tmp_path / "m.joblib")
    assert np.array_equal(predire_probabilites(joblib.load(tmp_path / "m.joblib"), val), predire_probabilites(m, val))


def test_reapprendre_refuse_le_test_et_les_annees_interdites():
    entr = table_synthetique(annees=(2013, 2014, 2015, 2016))
    with pytest.raises(ValueError, match="entraînement"):
        reapprendre("lasso", 1, 42, entr.assign(partie=np.where(entr["t"] == 2016, "test", "entrainement")))
    with pytest.raises(ValueError, match="interdites"):
        reapprendre("lasso", 1, 42, entr, annees_interdites=[2016, 2023])
    with pytest.raises(ValueError, match="niveau"):
        reapprendre("lasso", 3, 42, entr)
