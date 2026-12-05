"""Modèles : préparations apprises dans chaque pli, catalogue des 19 modèles, niveaux 1 et 2.

Règles (docs/decisions.md : « Cases vides », « Variables », plan des modèles validé le 20/11/2026) :
  - variables : variables_des_modeles (51 variables, sans les variables de groupe ; 55 avec les
    4 variables du passé, quand la table les garde) ; l'activité
    entre une seule fois (log_activite pour les modèles « lisses », activite pour les arbres :
    l'une est le logarithme exact de l'autre) ;
  - incohérences réglées pour tous les modèles (src/cases_vides.py) : activité vide et capacité
    nulle -> 0 ; capacité vide -> valeur de t-1 si elle est déclarée ; sinon médiane du pli et
    indicateur « non déclaré » ;
  - ratios qui n'existent pas : case vide gardée par les arbres ; médiane + indicateur pour les
    autres modèles ;
  - préparation « lisse » (tous les modèles sauf les arbres) : log(1 + x) des quantités, taux
    d'occupation plafonné au 99e centile du pli, catégorielles en 0/1, centrage-réduction ;
  - préparation « arbres » : valeurs brutes, catégorielles en codes ;
  - variables du passé (si la table les contient : 10_modeles.py --passe) : vides quand le passé est
    inconnu, l'indicateur passe_inconnu le dit ; modèles « lisses » : écarts ramenés entre le 1er et
    le 99e centile du pli, puis case vide -> médiane du pli ; arbres : case vide gardée (AdaBoost :
    médiane du pli) ; une variable du passé sans information dans l'entraînement du pli (toujours
    vide, ou constante : pli 1, appris sur 2013 seul) prend sa valeur constante partout, validation
    comprise (0 si elle est toujours vide ; arbres : vide), car le modèle ne peut rien en apprendre ;
  - tout ce qui est appris (médianes, plafond, modalités, moyennes, écarts-types) l'est sur
    l'entraînement du pli seulement ; y n'est jamais lu par une préparation ;
  - niveau 1 : réglages fixes ; niveau 2 : grille fixée avant tout résultat, réglages choisis
    par une validation croisée par année faite à l'intérieur de l'entraînement du pli (validation
    croisée imbriquée) ; un pli de moins de annees_min années d'entraînement garde le niveau 1 ;
  - calibration de Platt (option) : a et b appris sur des prédictions hors échantillon de
    l'entraînement du pli (validation croisée interne par année, réglages du pli fixés) ; l'ordre
    des établissements ne change pas ; un entraînement d'une seule année garde le score brut.
"""

import numpy as np
import pandas as pd
from scipy.special import expit, logsumexp
from sklearn.base import BaseEstimator, ClassifierMixin, TransformerMixin, clone
from sklearn.decomposition import PCA
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis, QuadraticDiscriminantAnalysis
from sklearn.ensemble import (AdaBoostClassifier, BaggingClassifier, HistGradientBoostingClassifier,
                              RandomForestClassifier)
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import ParameterGrid
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KernelDensity, KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeClassifier

from src.cases_vides import (CAPACITES, MedianeEtIndicateurs, activite_vide_a_zero, capacites_annee_avant,
                             remplir_capacites_annee_avant)
from src.decoupage import plis_par_annee
from src.variables import CATEGORIELLES, QUANTITES_MCO, variables_des_modeles

RATIOS = ["taux_occupation_mco", "part_partielle_mco", "duree_moyenne_sejour_mco",
          "part_journees_med", "part_journees_chi", "part_journees_obs"]
ACTIVITE = ["activite", "log_activite"]
PREFIXES_BINAIRES = ("a_", "inc_")
PASSE_CONTINUES = ["ecart_passe", "ecart_passe_abs", "ecart_capacites_passe"]   # src.variables.VARIABLES_DU_PASSE
PASSE_BINAIRE = "passe_inconnu"
CENTILES_PASSE = (0.01, 0.99)         # écarts du passé ramenés dans ces centiles du pli (modèles lisses)
AVANT = "avant_"                      # capacités déclarées en t-1 (colonnes ajoutées, jamais des variables)
CENTILE_PLAFOND = 0.99                # taux d'occupation plafonné au 99e centile du pli (modèles lisses)
VALEUR_HORS_PLAGE = -1.0              # ratio qui n'existe pas, pour un modèle qui refuse les cases vides


# ------------------------------------------------------------------ variables
def groupes_de_variables(colonnes):
    """Range les variables des modèles par groupe ; refuse une variable qui n'entre dans aucun groupe."""
    variables = variables_des_modeles([c for c in colonnes if c not in ("fi", "t", "y", "classe", "partie")
                                       and not c.startswith(AVANT)])
    groupes = {"quantites": [c for c in QUANTITES_MCO if c in variables],
               "activite": [c for c in ACTIVITE if c in variables],
               "ratios": [c for c in RATIOS if c in variables],
               "categorielles": [c for c in CATEGORIELLES if c in variables],
               "binaires": [c for c in variables if c.startswith(PREFIXES_BINAIRES)]
               + [c for c in [PASSE_BINAIRE] if c in variables],
               "passe": [c for c in PASSE_CONTINUES if c in variables]}
    ranges = {c for g in groupes.values() for c in g}
    oubliees = sorted(set(variables) - ranges)
    if oubliees:
        raise ValueError(f"Variables sans groupe (préparation inconnue) : {oubliees}")
    return groupes


def ajouter_annee_avant(table, panel):
    """Ajoute les capacités du même site au 31 décembre de t-1 (colonnes avant_*), lues dans le panel."""
    avant = capacites_annee_avant(table, panel)[CAPACITES].add_prefix(AVANT)
    return pd.concat([table, avant], axis=1)


def regler_incoherences(table):
    """Activité vide et capacité nulle -> 0, puis capacité vide -> valeur de t-1 si elle est déclarée."""
    manque = [AVANT + c for c in CAPACITES if AVANT + c not in table]
    if manque:
        raise ValueError(f"Capacités de t-1 absentes (ajouter_annee_avant) : {manque[:3]}...")
    table, _ = activite_vide_a_zero(table)
    avant = table[[AVANT + c for c in CAPACITES]].set_axis(CAPACITES, axis=1)
    table, _ = remplir_capacites_annee_avant(table, avant)
    return table


def passe_sans_information(X, colonnes, si_vide):
    """Variables du passé toujours vides ou constantes dans X : {colonne: valeur à mettre partout}.

    Valeur : la constante observée, ou si_vide quand la colonne n'a aucune valeur."""
    constantes = {}
    for c in colonnes:
        valeurs = X[c].dropna().unique()
        if len(valeurs) <= 1:
            constantes[c] = float(valeurs[0]) if len(valeurs) else si_vide
    return constantes


# ------------------------------------------------------------------ préparations
class PreparationLisse(BaseEstimator, TransformerMixin):
    """Modèles linéaires, à distances et paramétriques : rien de vide, tout sur la même échelle."""

    def fit(self, X, y=None):
        X = regler_incoherences(X)
        self.groupes_ = groupes_de_variables(X.columns)
        self.plafond_ = float(X["taux_occupation_mco"].quantile(CENTILE_PLAFOND))
        X = self._plafonner(X)
        self.imputation_ = MedianeEtIndicateurs(self.groupes_["quantites"] + self.groupes_["ratios"]).fit(X)
        self.modalites_ = {c: sorted(X[c].dropna().astype(str).unique()) for c in self.groupes_["categorielles"]}
        self.passe_ = {c: (float(X[c].quantile(CENTILES_PASSE[0])), float(X[c].quantile(CENTILES_PASSE[1])),
                           float(X[c].median())) for c in self.groupes_["passe"]}
        self.passe_constantes_ = passe_sans_information(
            X, self.groupes_["passe"] + [c for c in [PASSE_BINAIRE] if c in self.groupes_["binaires"]], 0.0)
        m = self.matrice(X, deja_regle=True)
        self.noms_ = list(m.columns)
        self.moyennes_, self.ecarts_ = m.mean(), m.std(ddof=0).replace(0, 1.0)
        return self

    def _plafonner(self, X):
        return X.assign(taux_occupation_mco=X["taux_occupation_mco"].clip(upper=self.plafond_))

    def matrice(self, X, deja_regle=False):
        """Variables avant le centrage-réduction (pour lire les valeurs)."""
        if not deja_regle:
            X = self._plafonner(regler_incoherences(X))
        q = self.imputation_.transform(X)
        q[self.groupes_["quantites"]] = np.log1p(q[self.groupes_["quantites"]])
        cat = pd.DataFrame({f"{c}={m}": (X[c].astype(str) == m).astype(float)
                            for c, modalites in self.modalites_.items() for m in modalites}, index=X.index)
        passe = pd.DataFrame({c: X[c].clip(bas, haut).fillna(mediane)
                              for c, (bas, haut, mediane) in self.passe_.items()}, index=X.index)
        m = pd.concat([q, X[["log_activite"] + self.groupes_["binaires"]].astype(float), passe, cat], axis=1)
        for c, valeur in self.passe_constantes_.items():
            m[c] = valeur
        return m

    def transform(self, X):
        m = self.matrice(X)[self.noms_]
        return ((m - self.moyennes_) / self.ecarts_).to_numpy(dtype=float)


class PreparationArbres(BaseEstimator, TransformerMixin):
    """Modèles à arbres : valeurs brutes ; les ratios qui n'existent pas et le passé inconnu restent vides.

    ratios_vides : « garder » (cases vides) ou « hors_plage » (VALEUR_HORS_PLAGE, pour un modèle
    qui refuse les cases vides ; le passé inconnu reçoit alors la médiane du pli) ; categories :
    « codes » (entiers) ou « pandas » (type category, lu tel quel par le gradient boosting).
    Modalité inconnue de l'entraînement : vide.
    """

    def __init__(self, ratios_vides="garder", categories="codes"):
        self.ratios_vides = ratios_vides
        self.categories = categories

    def fit(self, X, y=None):
        if self.ratios_vides not in ("garder", "hors_plage") or self.categories not in ("codes", "pandas"):
            raise ValueError("ratios_vides : garder ou hors_plage ; categories : codes ou pandas")
        X = regler_incoherences(X)
        self.groupes_ = groupes_de_variables(X.columns)
        self.imputation_ = MedianeEtIndicateurs(self.groupes_["quantites"]).fit(X)
        self.modalites_ = {c: sorted(X[c].dropna().astype(str).unique()) for c in self.groupes_["categorielles"]}
        self.medianes_passe_ = X[self.groupes_["passe"]].median()
        self.passe_constantes_ = passe_sans_information(
            X, self.groupes_["passe"] + [c for c in [PASSE_BINAIRE] if c in self.groupes_["binaires"]],
            0.0 if self.ratios_vides == "hors_plage" else np.nan)
        self.noms_ = list(self.transform(X, deja_regle=True).columns)
        return self

    def transform(self, X, deja_regle=False):
        if not deja_regle:
            X = regler_incoherences(X)
        q = self.imputation_.transform(X)
        r = X[self.groupes_["ratios"]].astype(float)
        if self.ratios_vides == "hors_plage":
            r = r.fillna(VALEUR_HORS_PLAGE)
        passe = X[self.groupes_["passe"]].astype(float)
        if self.ratios_vides == "hors_plage":
            passe = passe.fillna(self.medianes_passe_)
        sortie = pd.concat([q, X[["activite"]].astype(float), r, X[self.groupes_["binaires"]].astype(float), passe],
                           axis=1)
        for c, valeur in self.passe_constantes_.items():
            sortie[c] = valeur
        for c, modalites in self.modalites_.items():
            valeurs = X[c].astype(str).where(X[c].notna())
            if self.categories == "pandas":
                sortie[c] = pd.Categorical(valeurs, categories=modalites)
            else:
                codes = valeurs.map({m: float(i) for i, m in enumerate(modalites)})
                sortie[c] = codes.fillna(VALEUR_HORS_PLAGE) if self.ratios_vides == "hors_plage" else codes
        return sortie


# ------------------------------------------------------------------ modèles écrits ici
class RegressionSurY(BaseEstimator, ClassifierMixin):
    """Régression linéaire sur y (0/1) : le score est la valeur prédite, qui peut sortir de [0 ; 1]
    (sans effet sur PR-AUC et ROC-AUC ; le Brier la ramène dans [0 ; 1], src/evaluation.py)."""

    def fit(self, X, y):
        self.classes_ = np.array([0, 1])
        self.modele_ = LinearRegression().fit(X, y)
        return self

    def predict_proba(self, X):
        p = self.modele_.predict(X)
        return np.column_stack([1 - p, p])


class NoyauParzen(BaseEstimator, ClassifierMixin):
    """Une densité par classe, estimée par un noyau gaussien de largeur « largeur » (poly 03) :
    P(y = 1 | x) = π1 f1(x) / (π0 f0(x) + π1 f1(x)), calculée en logarithmes."""

    def __init__(self, largeur=1.0):
        self.largeur = largeur

    def fit(self, X, y):
        y = np.asarray(y)
        self.classes_ = np.array([0, 1])
        self.densites_ = [KernelDensity(bandwidth=self.largeur).fit(X[y == k]) for k in self.classes_]
        self.log_a_priori_ = np.log([np.mean(y == k) for k in self.classes_])
        return self

    def predict_proba(self, X):
        lv = np.column_stack([d.score_samples(X) + lp for d, lp in zip(self.densites_, self.log_a_priori_)])
        return np.exp(lv - logsumexp(lv, axis=1, keepdims=True))


# ------------------------------------------------------------------ catalogue
def catalogue(graine):
    """Les 19 modèles : préparation, modèle au niveau 1, grille du niveau 2 (plan du 20/11/2026 ; grille
    de Parzen élargie et ACP + Parzen ajouté le 05/12/2026 ; grilles de Ridge, Lasso, bagging et AdaBoost
    complétées le 05/12/2026 avant le niveau 2, ainsi que celles d'ElasticNet, ACP + logistique, forêt et
    gradient boosting, docs/decisions.md).

    Modèle précédé d'une ACP : ("acp", modèle) ou ("acp", modèle, options de l'ACP).

    Clés des grilles : noms scikit-learn dans le pipeline (modele__C, acp__n_components...).
    CART : la grille de ccp_alpha vient du chemin de coût-complexité, calculé sur l'entraînement.
    """
    C = [0.001, 0.01, 0.1, 1, 10]
    lisse, arbres = "lisse", "arbres"
    return {
        "regression_lineaire": (lisse, RegressionSurY(), {}),
        "logistique": (lisse, LogisticRegression(penalty=None, max_iter=5000), {}),
        "lda": (lisse, LinearDiscriminantAnalysis(solver="svd"), {}),
        "lda_retrecissement": (lisse, LinearDiscriminantAnalysis(solver="lsqr", shrinkage="auto"),
                               {"modele__shrinkage": ["auto", 0.1, 0.3, 0.5]}),
        "qda": (lisse, QuadraticDiscriminantAnalysis(reg_param=0.1),
                {"modele__reg_param": [0.0, 0.1, 0.3, 0.5, 0.9]}),
        "bayes_naif": (lisse, GaussianNB(), {"modele__var_smoothing": [1e-9, 1e-3, 1e-2, 1e-1]}),
        "knn": (lisse, KNeighborsClassifier(n_neighbors=101),
                {"modele__n_neighbors": [1, 3, 5, 11, 21, 51, 101, 201, 401],
                 "modele__weights": ["uniform", "distance"]}),
        "parzen": (lisse, NoyauParzen(largeur=1.0), {"modele__largeur": [0.5, 1.0, 2.0, 4.0, 8.0]}),
        "acp_knn": (lisse, ("acp", KNeighborsClassifier(n_neighbors=101)),
                    {"acp__n_components": [5, 8, 15], "modele__n_neighbors": [21, 51, 101, 201]}),
        # Composantes remises à variance 1 (whiten) : une seule largeur a alors le même sens sur chaque axe.
        "acp_parzen": (lisse, ("acp", NoyauParzen(largeur=0.5), {"whiten": True}),
                       {"acp__n_components": [5, 8, 15], "modele__largeur": [0.25, 0.5, 1.0, 2.0]}),
        "ridge": (lisse, LogisticRegression(penalty="l2", C=1.0, max_iter=5000),
                  {"modele__C": C + [100], "modele__class_weight": [None, "balanced"]}),
        # liblinear et saga mélangent les lignes au hasard : graine fixée (reproductibilité, 05/12/2026).
        "lasso": (lisse, LogisticRegression(penalty="l1", C=1.0, solver="liblinear", max_iter=5000,
                                            random_state=graine),
                  {"modele__C": C + [100], "modele__class_weight": [None, "balanced"]}),
        "elasticnet": (lisse, LogisticRegression(penalty="elasticnet", C=1.0, l1_ratio=0.5, solver="saga",
                                                 max_iter=5000, random_state=graine),
                       {"modele__C": C + [100], "modele__l1_ratio": [0.2, 0.5, 0.8]}),
        "acp_logistique": (lisse, ("acp", LogisticRegression(penalty="l2", C=1.0, max_iter=5000)),
                           {"acp__n_components": [5, 8, 15, 30]}),
        "cart": (arbres, DecisionTreeClassifier(min_samples_leaf=50, random_state=graine),
                 {"modele__min_samples_leaf": [20, 50, 100], "modele__ccp_alpha": "chemin"}),
        "bagging": (arbres, BaggingClassifier(DecisionTreeClassifier(), n_estimators=300, n_jobs=-1,
                                              random_state=graine),
                    {"modele__max_samples": [0.5, 1.0], "modele__estimator__min_samples_leaf": [1, 20]}),
        "foret": (arbres, RandomForestClassifier(n_estimators=300, max_features="sqrt", n_jobs=-1,
                                                 random_state=graine),
                  {"modele__max_features": ["sqrt", 0.3], "modele__min_samples_leaf": [1, 5, 20, 50]}),
        # Arbre de base écrit explicitement (profondeur 1 = le défaut de scikit-learn) pour le régler au niveau 2.
        "adaboost": (arbres, AdaBoostClassifier(DecisionTreeClassifier(max_depth=1), n_estimators=100,
                                                random_state=graine),
                     {"modele__n_estimators": [100, 300], "modele__learning_rate": [0.1, 0.5, 1.0],
                      "modele__estimator__max_depth": [1, 2, 3]}),
        "gradient_boosting": (arbres, HistGradientBoostingClassifier(random_state=graine),
                              {"modele__learning_rate": [0.03, 0.1], "modele__max_leaf_nodes": [15, 31],
                               "modele__l2_regularization": [0.0, 1.0, 10.0]}),
    }


# AdaBoost refuse les cases vides (scikit-learn 1.7) ; le gradient boosting lit les catégories.
OPTIONS_ARBRES = {"adaboost": {"ratios_vides": "hors_plage"}, "gradient_boosting": {"categories": "pandas"}}


def construire(nom, graine):
    """Pipeline du modèle au niveau 1 : préparation, (ACP), modèle."""
    preparation, modele, _ = catalogue(graine)[nom]
    etapes = [("preparation", PreparationLisse() if preparation == "lisse"
               else PreparationArbres(**OPTIONS_ARBRES.get(nom, {})))]
    if isinstance(modele, tuple):
        options = modele[2] if len(modele) == 3 else {}
        etapes.append(("acp", PCA(n_components=5, random_state=graine, **options)))
        modele = modele[1]
    etapes.append(("modele", clone(modele)))
    return Pipeline(etapes)


def probabilites(pipeline, table):
    return pipeline.predict_proba(table)[:, 1]


def grille(nom, graine, entrainement=None, valeurs_chemin=8):
    """Liste des réglages du niveau 2. CART : ccp_alpha pris le long du chemin de coût-complexité
    d'un arbre appris sur « entrainement » (jamais sur la validation)."""
    g = dict(catalogue(graine)[nom][2])
    if g.get("modele__ccp_alpha") == "chemin":
        pipe = construire(nom, graine)
        x = pipe.named_steps["preparation"].fit(entrainement).transform(entrainement)
        chemin = pipe.named_steps["modele"].cost_complexity_pruning_path(x, entrainement["y"]).ccp_alphas[:-1]
        g["modele__ccp_alpha"] = sorted({0.0, *np.quantile(chemin, np.linspace(0, 1, valeurs_chemin)).round(8)})
    return list(ParameterGrid(g)) if g else [{}]


def choisir_reglages(nom, entrainement, graine):
    """Validation croisée par année à l'intérieur de l'entraînement : réglages de meilleure PR-AUC
    moyenne de validation interne (le premier de la grille en cas d'égalité), c'est-à-dire le creux de
    l'erreur de validation le long de la grille. Chaque essai garde aussi sa PR-AUC d'entraînement
    interne (courbe de complexité). Renvoie (réglages, tableau des essais)."""
    entrainement = entrainement.reset_index(drop=True)
    plis = plis_par_annee(entrainement["t"].to_numpy())
    essais = []
    for reglages in grille(nom, graine, entrainement):
        pr, pr_entr = [], []
        for i_e, i_v in plis:
            e, v = entrainement.iloc[i_e], entrainement.iloc[i_v]
            pipe = construire(nom, graine).set_params(**reglages).fit(e, e["y"])
            pr.append(average_precision_score(v["y"], probabilites(pipe, v)))
            pr_entr.append(average_precision_score(e["y"], probabilites(pipe, e)))
        essais.append({"reglages": reglages, "pr_auc_interne": float(np.mean(pr)),
                       "pr_auc_entrainement_interne": float(np.mean(pr_entr)), "plis_internes": len(plis)})
    meilleur = max(range(len(essais)), key=lambda i: (essais[i]["pr_auc_interne"], -i))
    return essais[meilleur]["reglages"], essais


def parametres_appris(pipeline):
    """Ce que le modèle a appris, pour le journal : coefficients (modèles linéaires, avec les noms
    des variables) ou importances (arbres) ; rien pour les autres."""
    prep, modele = pipeline.named_steps["preparation"], pipeline.named_steps["modele"]
    noms = prep.noms_ if "acp" not in pipeline.named_steps else [
        f"axe_{k + 1}" for k in range(pipeline.named_steps["acp"].n_components_)]
    if hasattr(modele, "coef_") and np.ndim(modele.coef_) == 2 and modele.coef_.shape[1] == len(noms):
        return {"coefficients": dict(zip(noms, np.round(modele.coef_[0], 5).tolist())),
                "ordonnee": float(np.ravel(modele.intercept_)[0])}
    if hasattr(modele, "feature_importances_") and len(modele.feature_importances_) == len(noms):
        return {"importances": dict(zip(noms, np.round(modele.feature_importances_, 5).tolist()))}
    return {}


EPSILON_PLATT = 1e-6


class CalibrationPlatt:
    """Calibration de Platt : p = 1 / (1 + exp(-(a x f(s) + b))), f(s) = logit(s'), avec
    s' = ε + (1 - 2ε) s (ε = EPSILON_PLATT), ou f(s) = s pour un score qui sort de [0 ; 1] (régression
    linéaire sur y). Le rétrécissement s -> s' est strictement croissant et borne le logit à ±13,8 :
    un score nul (k voisins, arbres) ou de 1e-300 (Parzen) ne donne plus un logit de -700 qui écrase
    la pente a. Seuls les scores sous ~1e-22 deviennent égaux (arrondi des réels en machine).
    Fonction croissante (a > 0 attendu) : l'ordre ne change pas. fit(scores hors échantillon, y) ;
    predict(scores) -> probabilités."""

    def __init__(self, logit=True):
        self.logit = logit

    def _f(self, scores):
        s = np.asarray(scores, dtype=float)
        if self.logit:
            s = EPSILON_PLATT + (1 - 2 * EPSILON_PLATT) * np.clip(s, 0.0, 1.0)
            s = np.log(s) - np.log1p(-s)
        return s.reshape(-1, 1)

    def fit(self, scores, y):
        m = LogisticRegression(C=1e6, max_iter=1000).fit(self._f(scores), np.asarray(y))
        self.a_, self.b_ = float(m.coef_[0, 0]), float(m.intercept_[0])
        return self

    def predict(self, scores):
        return expit(self.a_ * self._f(scores)[:, 0] + self.b_)


def apprendre_platt(nom, graine, entrainement, reglages=None):
    """Platt appris sur l'entraînement seul : prédictions hors échantillon par validation croisée
    interne par année (chaque année prédite par un modèle appris sur les années d'avant, mêmes
    réglages). Renvoie (CalibrationPlatt, lignes hors échantillon), ou (None, 0) si l'entraînement
    n'a qu'une année."""
    entrainement = entrainement.reset_index(drop=True)
    plis = plis_par_annee(entrainement["t"].to_numpy())
    if not plis:
        return None, 0
    scores, y = [], []
    for i_e, i_v in plis:
        e, v = entrainement.iloc[i_e], entrainement.iloc[i_v]
        pipe = construire(nom, graine).set_params(**(reglages or {})).fit(e, e["y"])
        scores.append(probabilites(pipe, v))
        y.append(v["y"].to_numpy())
    scores, y = np.concatenate(scores), np.concatenate(y)
    return CalibrationPlatt(logit=nom != "regression_lineaire").fit(scores, y), len(y)


def fabrique_predire(nom, niveau, graine, annees_min=3, platt=False):
    """Fonction predire(entrainement, validation) pour src.evaluation.evaluer_par_pli.

    Niveau 2 : réglages choisis dans l'entraînement du pli s'il a au moins annees_min années,
    sinon ceux du niveau 1 (pas assez d'années pour une validation croisée interne).
    platt : les probabilités sont calibrées (apprendre_platt, sur l'entraînement du pli seulement,
    avec les réglages retenus pour le pli) ; entraînement d'une seule année : score brut.
    """
    if niveau not in (1, 2):
        raise ValueError("niveau : 1 ou 2")

    def predire(entrainement, validation):
        pipe, appris = construire(nom, graine), {}
        if niveau == 2:
            if entrainement["t"].nunique() >= annees_min:
                reglages, essais = choisir_reglages(nom, entrainement, graine)
                pipe.set_params(**reglages)
                appris["reglages_choisis"] = reglages
                appris["essais_internes"] = essais
            else:
                appris["reglages_choisis"] = "niveau 1 (moins de {} années d'entraînement)".format(annees_min)
        pipe.fit(entrainement, entrainement["y"])
        appris.update(parametres_appris(pipe))
        p = probabilites(pipe, validation)
        if platt:
            reglages = appris["reglages_choisis"] if isinstance(appris.get("reglages_choisis"), dict) else {}
            calibration, n = apprendre_platt(nom, graine, entrainement, reglages)
            if calibration is None:
                appris["platt"] = "entraînement d'une seule année : score brut"
            else:
                appris["platt"] = {"a": calibration.a_, "b": calibration.b_, "lignes_hors_echantillon": n}
                p = calibration.predict(p)
        return p, appris

    return predire


def reapprendre(nom, niveau, graine, entrainement, platt=False, annees_min=3, annees_interdites=()):
    """Réapprentissage final sur tout l'entraînement (C5, docs/decisions.md) : la procédure de
    fabrique_predire dans un pli, appliquée à toutes les lignes reçues.

    Niveau 2 : réglages choisis par validation croisée par année à l'intérieur de l'entraînement
    (choisir_reglages) s'il a au moins annees_min années, sinon ceux du niveau 1. platt : a et b
    appris sur des prédictions hors échantillon de l'entraînement (apprendre_platt, avec les réglages
    retenus) ; une seule année : pas de calibration. Erreur si une ligne n'est pas de l'entraînement
    (colonne partie) ou tombe une année interdite (test, période covid).
    Renvoie un dict : pipeline, calibration (CalibrationPlatt ou None), reglages, essais_internes,
    lignes_hors_echantillon, colonnes (reçues, dans l'ordre), annees, lignes, parametres (appris).
    """
    if niveau not in (1, 2):
        raise ValueError("niveau : 1 ou 2")
    if "partie" in entrainement and set(entrainement["partie"]) != {"entrainement"}:
        raise ValueError("reapprendre n'utilise que l'entraînement : le test n'est jamais appris.")
    interdites = sorted(set(entrainement["t"]) & set(annees_interdites))
    if interdites:
        raise ValueError(f"Années interdites dans l'entraînement : {interdites}")
    pipe, reglages, essais = construire(nom, graine), {}, None
    if niveau == 2 and entrainement["t"].nunique() >= annees_min:
        reglages, essais = choisir_reglages(nom, entrainement, graine)
        pipe.set_params(**reglages)
    pipe.fit(entrainement, entrainement["y"])
    calibration, n = apprendre_platt(nom, graine, entrainement, reglages) if platt else (None, 0)
    return {"pipeline": pipe, "calibration": calibration, "reglages": reglages, "essais_internes": essais,
            "lignes_hors_echantillon": n, "colonnes": list(entrainement.columns),
            "annees": sorted(int(a) for a in set(entrainement["t"])), "lignes": len(entrainement),
            "parametres": parametres_appris(pipe)}


def predire_probabilites(modele, table):
    """Probabilités d'un modèle réappris (reapprendre) : le pipeline, puis la calibration s'il en a une."""
    p = probabilites(modele["pipeline"], table)
    return modele["calibration"].predict(p) if modele["calibration"] is not None else p
