"""Test final (bloc D, docs/decisions.md « Le test (bloc D) : une seule fois, tout fixé avant ») :
mesures, bootstrap par établissement, fiabilité. Aucune fonction n'apprend quoi que ce soit sur le test.

Fonctions pures (testées dans tests/unitaires/test_test_final.py) :
  - verifier_premier_lancement : refuse un second lancement (test_fait.json) ;
  - pr_auc_ponderee : PR-AUC (précision moyenne) avec des poids, vectorisée sur des milliers de tirages,
    égale à sklearn.metrics.average_precision_score(sample_weight=...) ;
  - poids_bootstrap_par_site : un tirage d'établissements avec remise ; un site tiré emporte toutes ses
    années (même poids sur ses lignes de 2023 et de 2024) ;
  - bootstrap_test : PR-AUC moyenne des années et Brier moyen, et les écarts appariés entre modèles ;
  - calibration_par_dixieme, precision_parmi_les_k, quintiles_de_taille, scores_par_sous_groupe ;
  - scores_par_classe (décrochage, fermeture, arrêt du MCO contre les stables) et dans_les_plus_a_risque,
    pour les variantes promises (src/variantes.py).
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.evaluation import POPULATIONS, scores

FICHIER_TEST_FAIT = "test_fait.json"
CAS_MIN_SOUS_GROUPE = 10


def verifier_premier_lancement(dossier):
    """Erreur si le test a déjà été lancé (test_fait.json présent dans dossier)."""
    fichier = Path(dossier) / FICHIER_TEST_FAIT
    if fichier.exists():
        raise RuntimeError(f"Le test a déjà été lancé ({fichier}) : il ne se relance pas. Contenu : "
                           f"{fichier.read_text(encoding='utf-8')}")
    return fichier


def marquer_lancement(fichier, contenu):
    Path(fichier).parent.mkdir(parents=True, exist_ok=True)
    Path(fichier).write_text(json.dumps(contenu, ensure_ascii=False, indent=2), encoding="utf-8")


def pr_auc_ponderee(y, p, poids):
    """PR-AUC (précision moyenne) de sklearn avec sample_weight, pour une ou plusieurs lignes de poids.

    y, p : vecteurs de longueur n ; poids : (n,) ou (tirages, n). Les ex aequo de p forment un seul seuil,
    comme dans sklearn. Renvoie un réel ou un vecteur (tirages,) ; NaN si un tirage n'a aucun y = 1.
    """
    y, p = np.asarray(y, dtype=float), np.asarray(p, dtype=float)
    w = np.atleast_2d(np.asarray(poids, dtype=float))
    ordre = np.argsort(-p, kind="mergesort")
    y, p, w = y[ordre], p[ordre], w[:, ordre]
    fin_de_seuil = np.r_[np.diff(p) != 0, True]                 # dernière ligne de chaque groupe d'ex aequo
    vp = np.cumsum(w * y, axis=1)[:, fin_de_seuil]
    tout = np.cumsum(w, axis=1)[:, fin_de_seuil]
    positifs = vp[:, -1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        precision = np.where(tout > 0, vp / tout, 0.0)
        rappel = vp / positifs
        gain = np.diff(np.c_[np.zeros(len(w)), rappel], axis=1)
        ap = np.sum(np.where(gain > 0, gain * precision, 0.0), axis=1)
    ap = np.where(positifs[:, 0] > 0, ap, np.nan)
    return ap if np.ndim(poids) == 2 else float(ap[0])


def brier_pondere(y, p, poids):
    y, p = np.asarray(y, dtype=float), np.clip(np.asarray(p, dtype=float), 0, 1)
    w = np.atleast_2d(np.asarray(poids, dtype=float))
    b = (w * (p - y) ** 2).sum(axis=1) / w.sum(axis=1)
    return b if np.ndim(poids) == 2 else float(b[0])


def poids_bootstrap_par_site(sites, tirages, rng):
    """Poids (tirages, lignes) : nombre de fois où le site de chaque ligne est tiré (avec remise, autant
    de tirages que de sites distincts). Toutes les lignes d'un même site ont le même poids."""
    codes, sites_uniques = pd.factorize(pd.Series(sites))
    k = len(sites_uniques)
    comptes = rng.multinomial(k, np.full(k, 1.0 / k), size=tirages)
    return comptes[:, codes]


def bootstrap_test(lignes, colonnes, final, references, tirages, graine, paquet=2000):
    """Bootstrap par établissement sur le test.

    lignes : une ligne par passage évalué (colonnes fi, t, y et une colonne de probabilités par modèle).
    colonnes : {id: colonne de probabilités}. final : id du modèle final ; references : ids comparés.
    Statistiques par tirage : PR-AUC moyenne des années et Brier moyen des années pour le final, et
    écarts appariés final − référence (mêmes tirages). Renvoie (résumé, tirages des écarts de PR-AUC),
    le résumé avec l'estimation sur les vraies données, les centiles 2,5 et 97,5 et les tirages sans y = 1.
    """
    rng = np.random.default_rng(graine)
    lignes = lignes.sort_values(["t", "fi"]).reset_index(drop=True)    # les poids sont découpés par année
    annees = sorted(lignes["t"].unique())
    par_annee = [lignes[lignes["t"] == a] for a in annees]
    modeles = [final, *references]
    pr = {m: [] for m in modeles}
    br = {m: [] for m in modeles}
    for debut in range(0, tirages, paquet):
        n = min(paquet, tirages - debut)
        w = poids_bootstrap_par_site(lignes["fi"].to_numpy(), n, rng)
        pos = 0
        pr_paquet = {m: [] for m in modeles}
        br_paquet = {m: [] for m in modeles}
        for g in par_annee:
            wa = w[:, pos:pos + len(g)]
            pos += len(g)
            for m in modeles:
                pr_paquet[m].append(pr_auc_ponderee(g["y"], g[colonnes[m]], wa))
                br_paquet[m].append(brier_pondere(g["y"], g[colonnes[m]], wa))
        for m in modeles:
            pr[m].append(np.mean(pr_paquet[m], axis=0))
            br[m].append(np.mean(br_paquet[m], axis=0))
    pr = {m: np.concatenate(v) for m, v in pr.items()}
    br = {m: np.concatenate(v) for m, v in br.items()}

    def estimation(m, mesure):
        f = pr_auc_ponderee if mesure == "pr_auc" else brier_pondere
        return float(np.mean([f(g["y"], g[colonnes[m]], np.ones(len(g))) for g in par_annee]))

    resume, ecarts = [], {}

    def ajouter(nom, valeur, distribution):
        ok = distribution[~np.isnan(distribution)]
        resume.append({"statistique": nom, "estimation": valeur, "borne_basse_95": float(np.percentile(ok, 2.5)),
                       "borne_haute_95": float(np.percentile(ok, 97.5)), "tirages": tirages,
                       "tirages_sans_y1": int(np.isnan(distribution).sum())})

    ajouter(f"pr_auc_{final}", estimation(final, "pr_auc"), pr[final])
    ajouter(f"brier_{final}", estimation(final, "brier"), br[final])
    for r in references:
        d = pr[final] - pr[r]
        ecarts[r] = d
        ajouter(f"pr_auc_{final}_moins_{r}", estimation(final, "pr_auc") - estimation(r, "pr_auc"), d)
        ajouter(f"brier_{final}_moins_{r}", estimation(final, "brier") - estimation(r, "brier"), br[final] - br[r])
    return pd.DataFrame(resume), ecarts


def scores_test(lignes, colonne, p_hasard):
    """PR-AUC, ROC-AUC et Brier par année et par population, puis la moyenne des années et les années
    regroupées (pour information). Brier pour « toutes » seulement, comme en validation."""
    sortie = []
    for population, classes in POPULATIONS.items():
        v = lignes[lignes["classe"].isin(classes)]
        par_annee = []
        for a, g in v.groupby("t"):
            s = scores(g["y"], g[colonne], p_hasard)
            par_annee.append(s)
            sortie.append({"annee": str(a), "population": population, "lignes": len(g), "y1": int(g["y"].sum()), **s})
        moyenne = {k: float(np.mean([s[k] for s in par_annee])) for k in par_annee[0]}
        sortie.append({"annee": "moyenne", "population": population, "lignes": len(v), "y1": int(v["y"].sum()),
                       **moyenne})
        sortie.append({"annee": "regroupees", "population": population, "lignes": len(v), "y1": int(v["y"].sum()),
                       **scores(v["y"], v[colonne], p_hasard)})
    t = pd.DataFrame(sortie)
    t.loc[t["population"] != "toutes", ["brier", "brier_hasard"]] = np.nan
    return t


def calibration_par_dixieme(y, p, groupes=10):
    """Dixièmes de probabilité annoncée (groupes de même effectif, rangés par p) : p moyenne annoncée,
    part observée de y = 1, nombre de lignes."""
    d = pd.DataFrame({"y": np.asarray(y), "p": np.asarray(p, dtype=float)})
    rang = d["p"].rank(method="first")
    d["dixieme"] = np.ceil(rang * groupes / len(d)).astype(int).clip(1, groupes)
    return (d.groupby("dixieme").agg(p_annoncee=("p", "mean"), part_observee=("y", "mean"), lignes=("y", "size"),
                                     y1=("y", "sum")).reset_index())


def precision_parmi_les_k(y, p, ks, departage=None):
    """Précision et rappel parmi les k lignes de plus grande probabilité (ex aequo départagés par
    « departage », par défaut l'ordre des lignes). ks : liste d'entiers."""
    y = np.asarray(y)
    cle = np.arange(len(y)) if departage is None else np.asarray(departage).astype(str)
    ordre = np.lexsort((cle, -np.asarray(p, dtype=float)))
    vp = np.cumsum(y[ordre])
    total = y.sum()
    lignes = []
    for k in ks:
        k = int(min(k, len(y)))
        lignes.append({"k": k, "vrais_y1": int(vp[k - 1]), "precision": vp[k - 1] / k,
                       "rappel": vp[k - 1] / total if total else np.nan})
    return pd.DataFrame(lignes)


def quintiles_de_taille(activite_entrainement, activite):
    """Quintile de taille (1 à 5) : bornes = quintiles de l'activité de l'entraînement."""
    bornes = np.quantile(np.asarray(activite_entrainement, dtype=float), [0.2, 0.4, 0.6, 0.8])
    return np.searchsorted(bornes, np.asarray(activite, dtype=float), side="right") + 1, bornes


def dans_les_plus_a_risque(lignes, colonne, part=0.1):
    """Vrai pour les lignes parmi la part « part » de plus grande probabilité de leur année (ex aequo
    départagés par le FINESS, comme precision_parmi_les_k)."""
    dedans = pd.Series(False, index=lignes.index)
    for _, g in lignes.groupby("t"):
        k = int(round(part * len(g)))
        ordre = np.lexsort((g["fi"].astype(str).to_numpy(), -g[colonne].to_numpy(dtype=float)))
        dedans.loc[g.index[ordre[:k]]] = True
    return dedans


def scores_par_classe(lignes, colonne, colonne_classe, p_hasard, part=0.1):
    """Chaque classe de y = 1 (colonne_classe ; y = 0 : « stable ») contre les stables, années regroupées :
    PR-AUC (et son hasard), ROC-AUC ; et rappel parmi les « part » plus à risque de chaque année (rang
    sur toutes les lignes de l'année). trop_peu_de_cas si moins de CAS_MIN_SOUS_GROUPE cas."""
    dedans = dans_les_plus_a_risque(lignes, colonne, part)
    stables = lignes[colonne_classe] == "stable"
    sortie = []
    for classe in sorted(set(lignes[colonne_classe]) - {"stable"}):
        cas = lignes[colonne_classe] == classe
        g = lignes[cas | stables]
        ligne = {"classe": classe, "cas": int(cas.sum()), "trop_peu_de_cas": int(cas.sum()) < CAS_MIN_SOUS_GROUPE,
                 "dans_les_plus_a_risque": int(dedans[cas].sum()), "rappel_plus_a_risque": float(dedans[cas].mean())}
        s = scores(cas[g.index].astype(int), g[colonne], p_hasard)
        ligne.update({k: s[k] for k in ("pr_auc", "pr_auc_hasard", "roc_auc")})
        sortie.append(ligne)
    return pd.DataFrame(sortie)


def scores_par_sous_groupe(lignes, colonne, variable, p_hasard):
    """PR-AUC, ROC-AUC, Brier par modalité de « variable », années regroupées (population « toutes ») ;
    trop_peu_de_cas si moins de CAS_MIN_SOUS_GROUPE y = 1 (scores laissés vides s'il n'y a qu'une classe)."""
    sortie = []
    for modalite, g in lignes.groupby(variable):
        y1 = int(g["y"].sum())
        ligne = {"variable": variable, "modalite": str(modalite), "lignes": len(g), "y1": y1,
                 "trop_peu_de_cas": y1 < CAS_MIN_SOUS_GROUPE}
        if 0 < y1 < len(g):
            s = scores(g["y"], g[colonne], p_hasard)
            ligne.update({k: s[k] for k in ("pr_auc", "pr_auc_hasard", "roc_auc", "brier")})
        sortie.append(ligne)
    return pd.DataFrame(sortie)
