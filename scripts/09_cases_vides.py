"""Étape 09 : les cases vides, du mécanisme au choix de la règle.

Lancement, depuis la racine du dépôt (après scripts/05_table_modelisation.py) :
    python scripts/09_cases_vides.py          (environ 25 minutes : MICE multiple et forêts sont lents)

Lignes : partie « entrainement » de la table de modélisation ; le test n'est jamais lu.
Méthode : cours de J. Park (Missing data and imputation, ch. 4), puis la littérature sur la
prédiction avec des cases vides ; décision dans docs/decisions.md (« Cases vides »).
  1. Les sortes de cases vides : ratios qui n'existent pas (A), capacités non déclarées (B),
     capacités déclarées à 0 avec de l'activité (C, gardées), activité non déclarée (D).
  2. Le mécanisme : comparer les lignes vides et remplies, prévoir la case vide à partir de ce
     qu'on observe, test MCAR de Little, persistance d'une année sur l'autre.
  3. La qualité de l'imputation : masquer des cases de lignes complètes selon les vrais motifs,
     puis comparer valeurs imputées et vraies (erreur et distance d'énergie).
  4. La règle de l'année d'avant : recensement, continuité des capacités de t-1 à t.
  5. L'effet sur la prédiction : logistique L2 et gradient boosting à réglages fixes, validation
     croisée par année, pour chaque méthode ; écarts pli par pli à la méthode de référence.
Les règles retenues sont dans src/cases_vides.py. Ces essais de préparation ne sont pas dans le
journal des expériences, qui enregistre les modèles.
Produit, dans resultats/05_cases_vides/tableaux/ :
  - cases_vides_types.csv, cases_vides_zeros_declares.csv : étape 1 ;
  - cases_vides_mecanisme.csv, cases_vides_persistance.csv, cases_vides_little.csv : étape 2 ;
  - cases_vides_masquage.csv, cases_vides_masquage_par_colonne.csv : étape 3 ;
  - cases_vides_annee_avant.csv, cases_vides_continuite.csv : étape 4 ;
  - cases_vides_prediction.csv, cases_vides_prediction_par_pli.csv, cases_vides_prediction_ecarts.csv : étape 5.
"""

import sys
import time
import warnings
from pathlib import Path

# Affichage en UTF-8 : sinon les accents sont abîmés dans le terminal de Git Bash.
sys.stdout.reconfigure(encoding="utf-8")

# La racine du dépôt passe en premier dans le chemin de Python (imports « from src... »).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingClassifier  # noqa: E402
from sklearn.experimental import enable_iterative_imputer  # noqa: E402,F401
from sklearn.impute import IterativeImputer, KNNImputer  # noqa: E402
from sklearn.linear_model import BayesianRidge, LogisticRegression  # noqa: E402
from sklearn.metrics import roc_auc_score  # noqa: E402
from sklearn.model_selection import StratifiedKFold, cross_val_predict  # noqa: E402

from src.cases_vides import (CAPACITES, MedianeEtIndicateurs, activite_vide_a_zero,  # noqa: E402
                             capacites_annee_avant, rapport_ecart, remplir_capacites_annee_avant)
from src.config import charger_config, chemin_donnees, racine_projet  # noqa: E402
from src.decoupage import plis_par_annee  # noqa: E402
from src.evaluation import evaluer_par_pli, resumer  # noqa: E402
from src.variables import CATEGORIELLES, DISCIPLINES, QUANTITES_MCO, RETIREES_DES_MODELES  # noqa: E402

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", message=".*did not converge.*")
warnings.filterwarnings("ignore", message=".*Early stopping criterion not reached.*")

# Variables des modèles de mesure : sans les variables de groupe (RETIREES_DES_MODELES).
RATIOS = ["taux_occupation_mco", "part_partielle_mco", "duree_moyenne_sejour_mco",
          "part_journees_med", "part_journees_chi", "part_journees_obs"]
AUTRES = ["a_pediatrie", "a_geriatrie", "a_unv", "a_urgences", "a_smr",
          "inc_occupation_superieure_a_1_5", "inc_lits_vides_avec_journees", "inc_places_vides_avec_venues",
          "inc_sej0_superieur_a_sejhc", "inc_jou_trop_bas", "inc_lits_zero_avec_journees"]
QUANTITES = QUANTITES_MCO + ["activite"]
# Ratio métier : capacité -> activité dont on tire le ratio ; séjours de 0 jour -> séjours de complète.
SOURCE_RATIO = {**{f"{c}_{d}": f"{a}_{d}" for d in DISCIPLINES for c, a in (("lit", "jou"), ("jli", "jou"), ("pla", "sejhp"))},
                **{f"sej0_{d}": f"sejhc_{d}" for d in DISCIPLINES}}
# Définition de chaque ratio (src/variables.py) : numérateur, dénominateur.
DEFINITIONS_RATIOS = {
    "taux_occupation_mco": ("jou_mco", lambda t: t["jli_mco"]),
    "duree_moyenne_sejour_mco": ("jou_mco", lambda t: t["sejhc_mco"] - t["sej0_mco"]),
    "part_journees_med": ("jou_med", lambda t: t["jou_mco"]),
    "part_journees_chi": ("jou_chi", lambda t: t["jou_mco"]),
    "part_journees_obs": ("jou_obs", lambda t: t["jou_mco"]),
    "part_partielle_mco": ("sejhp_mco", lambda t: t["sejhc_mco"] + t["sejhp_mco"]),
}
assert not set(RATIOS + AUTRES) & set(RETIREES_DES_MODELES)
REPETITIONS_MASQUAGE = 5
C_LOGISTIQUE = 1.0


def log(debut, *texte):
    print(f"[{time.time() - debut:7.1f} s]", *texte, flush=True)


# ------------------------------------------------------------------ données
def charger():
    config = charger_config()
    dossier = chemin_donnees(config, "dossier_preparees")
    table = pd.read_parquet(dossier / "modelisation_mco.parquet")
    panel = pd.read_parquet(dossier / "panel_mco.parquet")
    entr = table[table["partie"] == "entrainement"].sort_values(["t", "fi"]).reset_index(drop=True)
    plis = plis_par_annee(entr["t"].to_numpy(), config["decoupage"]["annees_min_entrainement"])
    return config, entr, panel, plis


def valeur_annee(entr, panel, decalage, colonnes):
    """Valeur du même site en t + decalage (lecture du panel). decalage = +1 : contrôle seulement."""
    p = panel[["fi", "an"] + colonnes].copy()
    p["t"] = p["an"].astype(int) - decalage
    r = entr[["fi", "t"]].merge(p.drop(columns="an"), on=["fi", "t"], how="left", validate="many_to_one")
    r.index = entr.index
    return r[colonnes]


def derniere_valeur_passee(entr, panel):
    """LOCF : dernière valeur déclarée par le site avant t, toutes années passées confondues."""
    p = panel.sort_values(["fi", "an"])[["fi", "an"] + QUANTITES_MCO].copy()
    passe = p.groupby("fi")[QUANTITES_MCO].transform(lambda s: s.shift(1).ffill())
    passe["fi"], passe["t"] = p["fi"], p["an"].astype(int)
    r = entr[["fi", "t"]].merge(passe, on=["fi", "t"], how="left")
    r.index = entr.index
    return r[QUANTITES_MCO]


# ------------------------------------------------------------------ étape 1 : les sortes de cases vides
def etape_types(entr, tableaux):
    lignes = []
    y = entr["y"]
    for r, (num, den) in DEFINITIONS_RATIOS.items():
        vide = entr[r].isna()
        d = den(entr)
        lignes.append({"colonne": r, "type": "A ratio", "cases_vides": int(vide.sum()),
                       "denominateur_nul": int((vide & (d == 0)).sum()), "denominateur_vide": int((vide & d.isna()).sum()),
                       "numerateur_vide": int((vide & entr[num].isna()).sum()),
                       "y1_si_vide": y[vide].mean(), "y1_si_rempli": y[~vide].mean()})
    _, a_zero = activite_vide_a_zero(entr)
    for c in QUANTITES_MCO:
        vide = entr[c].isna()
        if not vide.any():
            continue
        type_ = "B capacite" if c in CAPACITES else "D activite"
        lignes.append({"colonne": c, "type": type_, "cases_vides": int(vide.sum()),
                       "activite_vide_mise_a_0": a_zero.get(c, 0),
                       "y1_si_vide": y[vide].mean(), "y1_si_rempli": y[~vide].mean()})
    types = pd.DataFrame(lignes)
    types.to_csv(tableaux / "cases_vides_types.csv", index=False)
    b = entr[CAPACITES].isna()
    print(f"Capacités vides (B) : {int(b.to_numpy().sum())} cases sur {int(b.any(axis=1).sum())} lignes ; "
          f"activité vide mise à 0 (14/11, 19/11) : {sum(a_zero.values())} cases")
    print(types.round(4).to_string(index=False))

    # C : capacité déclarée à 0 avec de l'activité (gardée)
    zeros = []
    for d in DISCIPLINES:
        for cap, act in ((f"lit_{d}", f"jou_{d}"), (f"pla_{d}", f"sejhp_{d}")):
            m = (entr[cap] == 0) & (entr[act] > 0)
            zeros.append({"cas": f"{cap} = 0 avec {act} > 0", "lignes": int(m.sum()),
                          "y1": y[m].mean() if m.any() else np.nan})
    zeros = pd.DataFrame(zeros)
    zeros.to_csv(tableaux / "cases_vides_zeros_declares.csv", index=False)
    print(zeros.round(4).to_string(index=False))


# ------------------------------------------------------------------ étape 2 : le mécanisme
def covariables(df):
    x = pd.DataFrame({"log_activite": np.log1p(df["activite"]), "annee": df["t"].astype(float)})
    for c in ["a_urgences", "a_pediatrie", "a_geriatrie", "a_smr", "sites_entite"]:
        x[c] = df[c].astype(float)
    x = pd.concat([x, pd.get_dummies(df[CATEGORIELLES].astype(str), dtype=float)], axis=1)
    return (x - x.mean()) / x.std().replace(0, 1)


def little_mcar(donnees, iterations=200, tolerance=1e-6):
    """Test MCAR de Little (1988) ; moyenne et covariance estimées par l'algorithme EM (loi normale)."""
    y = np.asarray(donnees, float)
    n, p = y.shape
    mu, s = np.nanmean(y, 0), np.diag(np.nanvar(y, 0))
    motifs, groupe = np.unique(np.isnan(y), axis=0, return_inverse=True)
    for _ in range(iterations):
        t1, t2 = np.zeros(p), np.zeros((p, p))
        for k, motif in enumerate(motifs):
            r = y[groupe == k].copy()
            o, m = ~motif, motif
            c = np.zeros((p, p))
            if m.any():
                b = s[np.ix_(m, o)] @ np.linalg.pinv(s[np.ix_(o, o)])
                r[:, m] = mu[m] + (r[:, o] - mu[o]) @ b.T
                c[np.ix_(m, m)] = s[np.ix_(m, m)] - b @ s[np.ix_(o, m)]
            t1 += r.sum(0)
            t2 += r.T @ r + len(r) * c
        mu_n = t1 / n
        s_n = t2 / n - np.outer(mu_n, mu_n)
        fini = np.max(np.abs(mu_n - mu)) < tolerance and np.max(np.abs(s_n - s)) < tolerance
        mu, s = mu_n, s_n
        if fini:
            break
    d2, ddl = 0.0, -p
    for k, motif in enumerate(motifs):
        o = ~motif
        r = y[groupe == k][:, o]
        ecart = r.mean(0) - mu[o]
        d2 += len(r) * ecart @ np.linalg.pinv(s[np.ix_(o, o)]) @ ecart
        ddl += o.sum()
    return d2, ddl, stats.chi2.sf(d2, ddl), len(motifs)


def log_vraisemblance(x, y):
    m = LogisticRegression(C=1e6, max_iter=5000).fit(x, y)
    p = np.clip(m.predict_proba(x)[:, 1], 1e-12, 1 - 1e-12)
    return np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)), m


def etape_mecanisme(entr, panel, tableaux, graine):
    x = covariables(entr)
    y = entr["y"].to_numpy()
    taille = np.log1p(entr[["activite"]]).to_numpy()
    ll0, _ = log_vraisemblance(taille, y)
    groupes = {"A : un ratio n'existe pas (un des 6)": entr[list(DEFINITIONS_RATIOS)].isna().any(axis=1),
               "B : une capacité vide (une des 12)": entr[CAPACITES].isna().any(axis=1)}
    groupes.update({c: entr[c].isna() for c in QUANTITES_MCO if entr[c].isna().sum() >= 10})
    lignes = []
    for nom, vide in groupes.items():
        m = vide.to_numpy().astype(int)
        p_vide = cross_val_predict(LogisticRegression(max_iter=5000), x, m, method="predict_proba",
                                   cv=StratifiedKFold(5, shuffle=True, random_state=graine))[:, 1]
        ll1, m1 = log_vraisemblance(np.column_stack([taille, m]), y)
        lignes.append({"colonne": nom, "cases_vides": int(m.sum()),
                       "y1_si_vide": y[m == 1].mean(), "y1_si_rempli": y[m == 0].mean(),
                       "activite_mediane_si_vide": float(entr["activite"][m == 1].median()),
                       "activite_mediane_si_rempli": float(entr["activite"][m == 0].median()),
                       "p_taille_mann_whitney": stats.mannwhitneyu(taille[m == 1, 0], taille[m == 0, 0]).pvalue,
                       "p_statut_chi2": stats.chi2_contingency(pd.crosstab(m, entr["stjr"]))[1],
                       "p_annee_chi2": stats.chi2_contingency(pd.crosstab(m, entr["t"]))[1],
                       "auc_case_vide_selon_observe": roc_auc_score(m, p_vide),
                       "coef_case_vide_y_a_taille_egale": float(m1.coef_[0, 1]),
                       "p_case_vide_predit_y_a_taille_egale": stats.chi2.sf(2 * (ll1 - ll0), 1)})
    meca = pd.DataFrame(lignes)
    meca.to_csv(tableaux / "cases_vides_mecanisme.csv", index=False)
    print(meca.round(4).to_string(index=False))

    precedente = valeur_annee(entr, panel, -1, CAPACITES)
    present = valeur_annee(entr, panel.assign(present=1), -1, ["present"])["present"].notna().to_numpy()
    pers = []
    for c in CAPACITES:
        vide = entr[c].isna().to_numpy()
        if vide.sum() < 10:
            continue
        vide_avant = precedente[c].isna().to_numpy() & present
        rempli_avant = precedente[c].notna().to_numpy()
        pers.append({"colonne": c, "cases_vides": int(vide.sum()),
                     "p_vide_si_vide_l_an_d_avant": vide[vide_avant].mean(),
                     "p_vide_si_rempli_l_an_d_avant": vide[rempli_avant].mean()})
    pers = pd.DataFrame(pers)
    pers.to_csv(tableaux / "cases_vides_persistance.csv", index=False)
    print(pers.round(4).to_string(index=False))

    colonnes = ["pla_obs", "pla_med", "jli_med", "jli_obs", "lit_med", "lit_obs",
                "jou_med", "jou_obs", "sejhp_med", "sejhp_obs", "activite"]
    d2, ddl, p, motifs = little_mcar(np.log1p(entr[colonnes].to_numpy(float)))
    pd.DataFrame([{"variables": " ".join(colonnes), "echelle": "log(1 + x)", "lignes": len(entr),
                   "motifs": motifs, "d2": d2, "ddl": ddl, "p": p}]).to_csv(tableaux / "cases_vides_little.csv", index=False)
    print(f"Test de Little : d² = {d2:.1f}, {ddl} degrés de liberté, {motifs} motifs, p = {p:.3g}")


# ------------------------------------------------------------------ imputation des méthodes comparées
def imputer(la, lb, methode, entr, val, locf, graine):
    """Complète les quantités en log(1 + x) ; la / lb : entraînement / validation, avec des cases vides."""
    cols = list(la.columns)
    a, b = la.copy(), lb.copy()
    med = a.median()
    if methode in ("mediane", "mediane_sans_indicateur", "cas_complets"):
        return a.fillna(med), b.fillna(med)
    if methode == "constante_0":
        return a.fillna(0.0), b.fillna(0.0)
    if methode == "ratio_metier":
        sortie = []
        for l, df in ((a, entr), (b, val)):
            l = l.copy()
            for c in cols:
                vide = l[c].isna()
                if not vide.any():
                    continue
                source = SOURCE_RATIO.get(c)
                if source is None:
                    l.loc[vide, c] = med[c]
                    continue
                ok = (entr[c] > 0) & (entr[source] > 0)
                rapport = entr.loc[ok, c] / entr.loc[ok, source]
                par_statut = rapport.groupby(entr.loc[ok, "stjr"]).median()
                act = df.loc[vide, source]
                v = np.log1p(act * df.loc[vide, "stjr"].map(par_statut).fillna(rapport.median()))
                v[act.isna()] = med[c]
                l.loc[vide, c] = v
            sortie.append(l)
        return sortie[0], sortie[1]
    if methode == "locf":
        return tuple(l.fillna(np.log1p(locf.reindex(columns=cols).loc[l.index])).fillna(med) for l in (a, b))
    aux_a = pd.get_dummies(entr["stjr"].astype(str), prefix="stjr", dtype=float)
    aux_b = pd.get_dummies(val["stjr"].astype(str), prefix="stjr", dtype=float)
    xa = pd.concat([a, aux_a], axis=1)
    xb = pd.concat([b, aux_b], axis=1).reindex(columns=xa.columns, fill_value=0.0)
    mu, sd = xa.mean(), xa.std().replace(0, 1)
    if methode == "knn":
        imp = KNNImputer(n_neighbors=5)
    elif methode in ("mice", "mice_multiple"):
        imp = IterativeImputer(estimator=BayesianRidge(), max_iter=10, skip_complete=True,
                               sample_posterior=(methode == "mice_multiple"), random_state=graine)
    elif methode == "missforest":
        imp = IterativeImputer(estimator=ExtraTreesRegressor(n_estimators=30, min_samples_leaf=3, n_jobs=-1,
                                                             random_state=graine),
                               max_iter=5, skip_complete=True, random_state=graine)
    else:
        raise ValueError(methode)
    imp.fit((xa - mu) / sd)
    ia = pd.DataFrame(imp.transform((xa - mu) / sd), index=xa.index, columns=xa.columns) * sd + mu
    ib = pd.DataFrame(imp.transform((xb - mu) / sd), index=xb.index, columns=xb.columns) * sd + mu
    return ia[cols].clip(lower=0), ib[cols].clip(lower=0)


# ------------------------------------------------------------------ étape 3 : qualité par masquage
def etape_masquage(entr, locf, tableaux, graine, debut):
    a_zero, _ = activite_vide_a_zero(entr)
    colonnes = [c for c in QUANTITES_MCO if a_zero[c].isna().sum() >= 10]
    vrai = np.log1p(a_zero[QUANTITES_MCO])
    vides = a_zero[colonnes].isna()
    lignes_motifs = np.where(vides.any(axis=1))[0]
    completes = np.where(a_zero[QUANTITES_MCO].notna().all(axis=1))[0]
    x = covariables(entr)
    propension = LogisticRegression(max_iter=5000).fit(x, vides.any(axis=1)).predict_proba(x)[:, 1]
    log(debut, f"Masquage : {len(colonnes)} colonnes, {len(lignes_motifs)} motifs, {len(completes)} lignes complètes")
    methodes = ["mediane", "constante_0", "ratio_metier", "locf", "knn", "mice", "missforest"]
    resultats = []
    tirage = np.random.default_rng(graine)
    for schema in ("MCAR", "MAR"):
        for rep in range(REPETITIONS_MASQUAGE):
            poids = None if schema == "MCAR" else propension[completes] / propension[completes].sum()
            cibles = tirage.choice(completes, size=len(lignes_motifs), replace=False, p=poids)
            masque = pd.DataFrame(False, index=entr.index, columns=colonnes)
            masque.iloc[cibles] = vides.iloc[tirage.permutation(lignes_motifs)].to_numpy()
            l_masque, e_masque = vrai.copy(), a_zero.copy()
            for c in colonnes:
                l_masque.loc[masque[c], c] = np.nan
                e_masque.loc[masque[c], c] = np.nan
            for methode in methodes:
                imp, _ = imputer(l_masque, l_masque.iloc[:1], methode, e_masque, e_masque.iloc[:1], locf, graine)
                for c in colonnes:
                    m = masque[c].to_numpy()
                    if m.sum() < 5:
                        continue
                    v, i = vrai.loc[m, c].to_numpy(), imp.loc[m, c].to_numpy()
                    resultats.append({"schema": schema, "repetition": rep, "methode": methode, "colonne": c,
                                      "cases": int(m.sum()),
                                      "erreur_relative": np.sqrt(np.mean((i - v) ** 2)) / vrai.loc[a_zero[c].notna(), c].std(),
                                      "distance_energie": stats.energy_distance(i, v),
                                      "ecart_type_impute_sur_vrai": i.std() / v.std() if v.std() > 0 else np.nan})
            log(debut, f"masquage {schema} {rep + 1}/{REPETITIONS_MASQUAGE}")
    r = pd.DataFrame(resultats)
    rangs = r.groupby(["schema", "repetition", "colonne"])[["erreur_relative", "distance_energie"]].rank()
    r[["rang_erreur", "rang_energie"]] = rangs.to_numpy()
    resume = r.groupby(["schema", "methode"]).agg(
        erreur_relative=("erreur_relative", "mean"), distance_energie=("distance_energie", "mean"),
        ecart_type_impute_sur_vrai=("ecart_type_impute_sur_vrai", "median"),
        rang_erreur=("rang_erreur", "mean"), rang_energie=("rang_energie", "mean")).reset_index()
    resume.sort_values(["schema", "rang_energie"]).to_csv(tableaux / "cases_vides_masquage.csv", index=False)
    r.groupby(["schema", "colonne", "methode"])[["erreur_relative", "distance_energie"]].mean().reset_index().to_csv(
        tableaux / "cases_vides_masquage_par_colonne.csv", index=False)
    print(resume.round(3).sort_values(["schema", "rang_energie"]).to_string(index=False))


# ------------------------------------------------------------------ étape 4 : la règle de l'année d'avant
def etape_annee_avant(entr, panel, avant, tableaux):
    apres = valeur_annee(entr, panel, +1, CAPACITES)  # contrôle seulement, jamais dans un modèle
    lignes = []
    for c in CAPACITES:
        vide = entr[c].isna()
        if not vide.any():
            continue
        present, av = avant["site_present_t_1"], avant[c]
        lignes.append({"colonne": c, "cases_vides": int(vide.sum()),
                       "site_absent_t_1": int((vide & ~present).sum()),
                       "vide_aussi_en_t_1": int((vide & present & av.isna()).sum()),
                       "regle_t_1_egal_0": int((vide & (av == 0)).sum()),
                       "regle_t_1_positif": int((vide & (av > 0)).sum()),
                       "controle_t_1_et_t_plus_1_declares": int((vide & av.notna() & apres[c].notna()).sum()),
                       "controle_dont_t_plus_1_egal_t_1": int((vide & av.notna() & (apres[c] == av)).sum())})
    recensement = pd.DataFrame(lignes)
    total = recensement.drop(columns="colonne").sum()
    recensement = pd.concat([recensement, pd.DataFrame([{"colonne": "total", **total}])], ignore_index=True)
    recensement["regle_s_applique"] = recensement["regle_t_1_egal_0"] + recensement["regle_t_1_positif"]
    recensement.to_csv(tableaux / "cases_vides_annee_avant.csv", index=False)
    print(recensement.to_string(index=False))

    continuite = []
    for c in CAPACITES:
        ok = entr[c].notna() & avant[c].notna() & ((entr[c] > 0) | (avant[c] > 0))
        vt, va = entr.loc[ok, c].to_numpy(), avant.loc[ok, c].to_numpy()
        ecart = rapport_ecart(vt, va)
        continuite.append({"colonne": c, "paires_avec_une_valeur_positive": int(ok.sum()),
                           "identiques_pct": 100 * np.mean(vt == va),
                           "ecart_au_plus_10_pct": 100 * np.mean(ecart <= 0.10),
                           "ecart_relatif_median_pct": 100 * np.median(ecart),
                           "ecart_relatif_90e_centile_pct": 100 * np.quantile(ecart, 0.9)})
    continuite = pd.DataFrame(continuite)
    continuite.to_csv(tableaux / "cases_vides_continuite.csv", index=False)
    print(continuite.round(2).to_string(index=False))


# ------------------------------------------------------------------ étape 5 : effet sur la prédiction
def encoder(entr, val, xa, xb, modele):
    """Ajoute les catégorielles ; logistique : 0/1 et centrage-réduction ; arbres : codes entiers."""
    if modele == "logistique":
        ca = pd.get_dummies(entr[CATEGORIELLES].astype(str), dtype=float)
        cb = pd.get_dummies(val[CATEGORIELLES].astype(str), dtype=float).reindex(columns=ca.columns, fill_value=0.0)
        xa, xb = pd.concat([xa, ca], axis=1), pd.concat([xb, cb], axis=1)
        mu, sd = xa.mean(), xa.std().replace(0, 1)
        return (xa - mu) / sd, (xb - mu) / sd, None
    xa, xb = xa.copy(), xb.copy()
    for c in CATEGORIELLES:
        codes = {m: i for i, m in enumerate(sorted(entr[c].astype(str).unique()))}
        xa[c] = entr[c].astype(str).map(codes).astype(float)
        xb[c] = val[c].astype(str).map(codes).astype(float)
    return xa, xb, [xa.columns.get_loc(c) for c in CATEGORIELLES]


def plafonner(ra, rb, modele):
    if modele == "logistique":
        plafond = ra["taux_occupation_mco"].quantile(0.99)
        ra, rb = ra.copy(), rb.copy()
        ra["taux_occupation_mco"] = ra["taux_occupation_mco"].clip(upper=plafond)
        rb["taux_occupation_mco"] = rb["taux_occupation_mco"].clip(upper=plafond)
    return ra, rb


def preparer_comparee(entr, val, methode, modele, locf, graine):
    """Préparation des méthodes comparées : activité vide à 0 (14/11), puis la méthode ; « natif » :
    rien n'est rempli (arbres)."""
    if methode != "natif":
        entr, _ = activite_vide_a_zero(entr)
        val, _ = activite_vide_a_zero(val)
    la, lb = np.log1p(entr[QUANTITES]), np.log1p(val[QUANTITES])
    ra, rb = plafonner(entr[RATIOS], val[RATIOS], modele)
    ia, ib = pd.DataFrame(index=entr.index), pd.DataFrame(index=val.index)
    if methode not in ("natif", "mediane_sans_indicateur", "cas_complets"):
        vus = []
        for c in QUANTITES + RATIOS:
            motif = (la[c] if c in la else ra[c]).isna()
            if not motif.any() or any(motif.equals(v) for v in vus):
                continue
            vus.append(motif)
            ia[f"vide_{c}"] = motif.astype(float)
            ib[f"vide_{c}"] = (lb[c] if c in lb else rb[c]).isna().astype(float)
    if methode != "natif":
        la, lb = imputer(la, lb, methode, entr, val, locf, graine)
        med = ra.median()
        ra, rb = ra.fillna(med), rb.fillna(med)
    xa = pd.concat([la, ra, entr[AUTRES].astype(float), ia], axis=1)
    xb = pd.concat([lb, rb, val[AUTRES].astype(float), ib], axis=1)
    return encoder(entr, val, xa, xb, modele)


def preparer_retenue(entr, val, modele, avant, positif_seulement=False, indicateur_garde=False):
    """Règle retenue (src/cases_vides.py) : activité vide à 0, capacité de t-1, médiane + indicateur.

    Variantes écartées : positif_seulement (t-1 repris seulement s'il est positif) ;
    indicateur_garde (t-1 repris, mais l'indicateur « non déclaré » reste à 1).
    """
    entr, _ = activite_vide_a_zero(entr)
    val, _ = activite_vide_a_zero(val)
    vide_a, vide_b = entr[CAPACITES].isna(), val[CAPACITES].isna()
    if positif_seulement:
        avant = avant.assign(**{c: avant[c].where(avant[c] > 0) for c in CAPACITES})
    entr, _ = remplir_capacites_annee_avant(entr, avant.loc[entr.index])
    val, _ = remplir_capacites_annee_avant(val, avant.loc[val.index])
    ra, rb = plafonner(entr[RATIOS], val[RATIOS], modele)
    entr, val = entr.assign(**ra), val.assign(**rb)
    imputation = MedianeEtIndicateurs(QUANTITES + RATIOS).fit(entr)
    xa, xb = imputation.transform(entr), imputation.transform(val)
    if indicateur_garde:
        for c in CAPACITES:
            if vide_a[c].any():
                xa[f"vide_{c}"], xb[f"vide_{c}"] = vide_a[c].astype(float), vide_b[c].astype(float)
    xa[QUANTITES], xb[QUANTITES] = np.log1p(xa[QUANTITES]), np.log1p(xb[QUANTITES])
    xa = pd.concat([xa, entr[AUTRES].astype(float)], axis=1)
    xb = pd.concat([xb, val[AUTRES].astype(float)], axis=1)
    return encoder(entr, val, xa, xb, modele)


def ajuster(xa, ya, xb, modele, categorielles, graine):
    if modele == "logistique":
        m = LogisticRegression(C=C_LOGISTIQUE, max_iter=5000)
    else:
        m = HistGradientBoostingClassifier(random_state=graine, categorical_features=categorielles)
    return m.fit(xa, ya).predict_proba(xb)[:, 1]


def fabrique(methode, modele, locf, avant, graine):
    """Fonction predire(entrainement, validation) d'une méthode, pour src.evaluation.evaluer_par_pli."""
    def predire(entr, val):
        if methode == "cas_complets":
            entr = activite_vide_a_zero(entr)[0]
            entr = entr[entr[QUANTITES_MCO + RATIOS].notna().all(axis=1)]
        if methode == "mice_multiple":
            p = []
            for k in range(5):
                xa, xb, cat = preparer_comparee(entr, val, methode, modele, locf, graine + k)
                p.append(ajuster(xa, entr["y"], xb, modele, cat, graine))
            return np.mean(p, axis=0), {"lignes_entrainement": len(entr), "imputations": 5}
        if methode == "regle_retenue":
            xa, xb, cat = preparer_retenue(entr, val, modele, avant)
        elif methode == "annee_avant_si_positif":
            xa, xb, cat = preparer_retenue(entr, val, modele, avant, positif_seulement=True)
        elif methode == "annee_avant_indicateur_garde":
            xa, xb, cat = preparer_retenue(entr, val, modele, avant, indicateur_garde=True)
        elif methode == "annee_avant_puis_natif":
            e2, _ = remplir_capacites_annee_avant(entr, avant.loc[entr.index])
            v2, _ = remplir_capacites_annee_avant(val, avant.loc[val.index])
            xa, xb, cat = preparer_comparee(e2, v2, "natif", modele, locf, graine)
        else:
            xa, xb, cat = preparer_comparee(entr, val, methode, modele, locf, graine)
        return ajuster(xa, entr["y"], xb, modele, cat, graine), {"lignes_entrainement": len(entr),
                                                                   "variables": xa.shape[1]}
    return predire


def etape_prediction(entr, plis, locf, avant, tableaux, graine, debut):
    essais = [("logistique", m) for m in ("cas_complets", "mediane_sans_indicateur", "mediane", "constante_0",
                                          "ratio_metier", "locf", "knn", "mice", "mice_multiple", "missforest",
                                          "regle_retenue", "annee_avant_si_positif",
                                          "annee_avant_indicateur_garde")]
    essais += [("boosting", m) for m in ("natif", "cas_complets", "mediane_sans_indicateur", "mediane", "constante_0",
                                         "ratio_metier", "locf", "knn", "mice", "mice_multiple", "missforest",
                                         "regle_retenue", "annee_avant_puis_natif")]
    resume, detail = [], []
    for modele, methode in essais:
        t1 = time.time()
        sc, _ = evaluer_par_pli(entr, plis, fabrique(methode, modele, locf, avant, graine))
        sc.insert(0, "methode", methode)
        sc.insert(0, "modele", modele)
        detail.append(sc)
        resume.append({"modele": modele, "methode": methode, **resumer(sc),
                       "pr_auc_decrochages": sc.loc[sc["population"] == "decrochages", "pr_auc"].mean(),
                       "pr_auc_sorties": sc.loc[sc["population"] == "sorties", "pr_auc"].mean(),
                       "secondes": time.time() - t1})
        log(debut, f"{modele:10s} {methode:24s} PR-AUC {resume[-1]['pr_auc_7_plis']:.4f}")
    resume = pd.DataFrame(resume)
    resume.to_csv(tableaux / "cases_vides_prediction.csv", index=False)
    detail = pd.concat(detail)
    detail.to_csv(tableaux / "cases_vides_prediction_par_pli.csv", index=False)
    print(resume.round(4).to_string(index=False))

    ecarts = []
    for population in ("toutes", "decrochages", "sorties"):
        d = detail[detail["population"] == population]
        for modele, reference in (("logistique", "mediane"), ("boosting", "natif")):
            x = d[d["modele"] == modele].pivot(index="methode", columns="annee_validee", values="pr_auc")
            diff = x.sub(x.loc[reference], axis=1).drop(index=reference)
            for methode, ligne in diff.iterrows():
                ecarts.append({"population": population, "modele": modele, "reference": reference, "methode": methode,
                               "ecart_moyen_pr_auc": ligne.mean(), "ecart_type_entre_plis": ligne.std(),
                               "plis_gagnes": int((ligne > 0).sum()), "plis_perdus": int((ligne < 0).sum())})
    ecarts = pd.DataFrame(ecarts)
    ecarts.to_csv(tableaux / "cases_vides_prediction_ecarts.csv", index=False)
    print(ecarts[ecarts["population"] == "toutes"].round(4).to_string(index=False))


def main():
    debut = time.time()
    config, entr, panel, plis = charger()
    graine = config["projet"]["graine"]
    tableaux = racine_projet() / "resultats" / "05_cases_vides" / "tableaux"
    tableaux.mkdir(parents=True, exist_ok=True)
    log(debut, f"Entraînement : {len(entr)} lignes, {len(plis)} plis, {int(entr['y'].sum())} y = 1")
    avant = capacites_annee_avant(entr, panel)
    locf = derniere_valeur_passee(entr, panel)
    print("\n1. Les sortes de cases vides")
    etape_types(entr, tableaux)
    print("\n2. Le mécanisme")
    etape_mecanisme(entr, panel, tableaux, graine)
    print("\n4. La règle de l'année d'avant")
    etape_annee_avant(entr, panel, avant, tableaux)
    print("\n3. La qualité de l'imputation (masquage)")
    etape_masquage(entr, locf, tableaux, graine, debut)
    print("\n5. L'effet sur la prédiction")
    etape_prediction(entr, plis, locf, avant, tableaux, graine, debut)
    log(debut, f"Tableaux dans {tableaux.relative_to(racine_projet())}")


if __name__ == "__main__":
    main()
