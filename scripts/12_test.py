"""Étape 12 (bloc D) : le test, une seule fois.

Lancement, depuis la racine du dépôt (après scripts/11_reapprendre.py, code commité) :
    python scripts/12_test.py
Règle : docs/decisions.md, bloc « Le test (bloc D) : une seule fois, tout fixé avant ».

  - refuse de tourner si le code n'est pas commité, si un joblib ne correspond pas à son empreinte
    (resultats/07_reapprentissage/modeles_reappris.csv), ou si le test a déjà été lancé
    (resultats/06_test/test_fait.json, écrit avant le premier score) ;
  - les 14 modèles réappris (joblib) sont appliqués tels quels aux passages du test (t = 2023, 2024) ;
    rien n'est appris sur le test ; références apprises sur tout l'entraînement : hasard (part de y = 1),
    règle naïve (logistique sur log(1 + activité), C = 1e6) ;
  - mesures : PR-AUC, ROC-AUC, Brier ; 2023, 2024, moyenne des deux (résultat), années regroupées
    (information) ; trois populations ;
  - bootstrap par établissement (50 000 tirages, graine du projet) : PR-AUC et Brier d'E069, écarts
    appariés avec la règle naïve et le hasard ;
  - fiabilité d'E069 : calibration par dixième, précision et rappel parmi les k plus à risque,
    sous-groupes (catr, stjr, quintile de taille, région), 15 plus grands coefficients ;
  - variantes promises (docs/decisions.md, « Variantes promises au test ») : E069 et les références,
    tels quels, sur les lignes du test de 15 définitions (la règle retenue et 14 variantes de la cible ou
    des lignes évaluées, src/variantes.py), et par classe de y = 1 (décrochage, fermeture, arrêt du MCO) ;
    avant le lancement, la variante « base » doit redonner exactement la table de modélisation ;
  - après le test, pour information : E069 et les références sur les passages covid (t = 2019, 2020).
Produit (agrégés seulement, tableaux/*.csv et figures/*.png) : resultats/06_test/ (scores, bootstrap, calibration,
k plus à risque, candidats, variantes, classes, covid) ; resultats/07_equite_regions/ (sous-groupes, dont la région) ;
resultats/08_interpretation/ (coefficients d'E069) ;
donnees/preparees/predictions_test.parquet (ligne par ligne, avec les FINESS : non versionné).
"""

import datetime
import hashlib
import sys
import time
import warnings
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import joblib  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score, roc_curve  # noqa: E402

from src.activite import calculer_activite  # noqa: E402
from src.chargement import empiler_table  # noqa: E402
from src.config import charger_config, chemin_donnees, racine_projet  # noqa: E402
from src.evaluation import FICHIER_SCORES, empreinte, version_du_code  # noqa: E402
from src.modeles import ajouter_annee_avant, predire_probabilites  # noqa: E402
from src.test_final import (bootstrap_test, calibration_par_dixieme, marquer_lancement,  # noqa: E402
                            precision_parmi_les_k, quintiles_de_taille, scores_par_classe, scores_par_sous_groupe,
                            scores_test, verifier_premier_lancement)
from src.variables import VARIABLES_DU_PASSE  # noqa: E402
from src.variantes import VARIANTES, classe_rapport, construire_lignes, verifier_reproduction  # noqa: E402

TIRAGES = 50_000
C_SANS_PENALITE = 1e6
KS_REPERES = (50, 100)                      # et les 10 % les plus à risque
KS_COURBE = np.arange(10, 301, 5)
SOUS_GROUPES = ("catr", "stjr", "quintile_taille", "reg_actuelle")
LIBELLES_SOUS_GROUPES = {"catr": "catégorie d'établissement", "stjr": "statut juridique",
                         "quintile_taille": "quintile de taille (1 = plus petits)", "reg_actuelle": "région (2016)"}
BLEU, ORANGE, GRIS, GRILLE, GRIS_CLAIR = "#2a78d6", "#eb6834", "#6b6a64", "#e6e5e0", "#b9b7af"
NOMS = {"E001": "hasard", "E002": "règle naïve (taille seule)"}
STYLE = {"E002": dict(color=ORANGE, linewidth=2), "E001": dict(color=GRIS, linewidth=1.5, linestyle="--")}


def md5(fichier):
    return hashlib.md5(Path(fichier).read_bytes()).hexdigest()


def axe_sobre(ax):
    ax.grid(color=GRILLE, linewidth=0.8)
    ax.set_axisbelow(True)
    for cote in ("top", "right"):
        ax.spines[cote].set_visible(False)
    for cote in ("left", "bottom"):
        ax.spines[cote].set_color(GRIS_CLAIR)
    ax.tick_params(colors=GRIS, labelsize=8)


def enregistrer(fig, chemin):
    fig.tight_layout()
    fig.savefig(chemin, dpi=150)
    plt.close(fig)


def figure_pr_roc(lignes, final, chemin_pr, chemin_roc, quoi):
    """Courbes précision-rappel et ROC, une année par panneau : E069, règle naïve, hasard."""
    annees = sorted(lignes["t"].unique())
    for chemin, nature in ((chemin_pr, "pr"), (chemin_roc, "roc")):
        fig, axes = plt.subplots(1, len(annees), figsize=(5 * len(annees), 4.3), sharey=True)
        for ax, a in zip(np.atleast_1d(axes), annees):
            g = lignes[lignes["t"] == a]
            part = g["y"].mean()
            for id_, style in ((final, dict(color=BLEU, linewidth=2)), ("E002", STYLE["E002"])):
                if nature == "pr":
                    pr, rp, _ = precision_recall_curve(g["y"], g[f"p_{id_}"])
                    ax.step(rp, pr, where="post", label=f"{NOMS.get(id_, id_)} : PR-AUC "
                            f"{average_precision_score(g['y'], g[f'p_{id_}']):.3f}", **style)
                else:
                    fp, vp, _ = roc_curve(g["y"], g[f"p_{id_}"])
                    ax.plot(fp, vp, label=f"{NOMS.get(id_, id_)} : ROC-AUC {roc_auc_score(g['y'], g[f'p_{id_}']):.3f}",
                            **style)
            if nature == "pr":
                ax.axhline(part, label=f"hasard : PR-AUC {part:.3f} (part de y = 1)", **STYLE["E001"])
                ax.set_xlabel("rappel (part des y = 1 trouvés)", color=GRIS)
                ax.set_ylabel("précision (part de vrais y = 1)", color=GRIS)
            else:
                ax.plot([0, 1], [0, 1], label="hasard : ROC-AUC 0.500", **STYLE["E001"])
                ax.set_xlabel("taux de faux positifs", color=GRIS)
                ax.set_ylabel("taux de vrais positifs", color=GRIS)
            ax.set_title(f"{quoi} {a} → {a + 1} ({len(g)} établissements, {int(g['y'].sum())} y = 1)", fontsize=9)
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1.02)
            axe_sobre(ax)
            ax.legend(frameon=False, fontsize=7.5, loc="upper right" if nature == "pr" else "lower right")
        fig.suptitle(("Courbes précision-rappel" if nature == "pr" else "Courbes ROC") + f" · {quoi}", fontsize=10)
        enregistrer(fig, chemin)


def figure_calibration(calibrations, chemin, quoi):
    fig, ax = plt.subplots(figsize=(5.6, 5.2))
    haut = 0.0
    for id_, c in calibrations.items():
        style = dict(color=BLEU, linewidth=2) if id_ not in STYLE else STYLE[id_]
        ax.plot(c["p_annoncee"], c["part_observee"], marker="o", markersize=5, label=NOMS.get(id_, id_), **style)
        haut = max(haut, c["p_annoncee"].max(), c["part_observee"].max())
    haut = min(1.0, haut * 1.1)
    ax.plot([0, haut], [0, haut], color=GRIS, linewidth=1, linestyle=":", label="calibration parfaite")
    ax.set_xlim(0, haut)
    ax.set_ylim(0, haut)
    ax.set_xlabel("probabilité annoncée (moyenne du dixième)", color=GRIS)
    ax.set_ylabel("part observée de y = 1", color=GRIS)
    lignes = next(iter(calibrations.values()))["lignes"].tolist()
    effectif = f"{min(lignes)}" if min(lignes) == max(lignes) else f"{min(lignes)} à {max(lignes)}"
    ax.set_title(f"Calibration par dixième · {quoi}\n(dixièmes de même effectif : {effectif} lignes chacun)",
                 fontsize=9)
    axe_sobre(ax)
    ax.legend(frameon=False, fontsize=8)
    enregistrer(fig, chemin)


def figure_k(lignes, final, chemin):
    annees = sorted(lignes["t"].unique())
    fig, axes = plt.subplots(2, len(annees), figsize=(5 * len(annees), 7), sharex=True)
    for j, a in enumerate(annees):
        g = lignes[lignes["t"] == a]
        dix = int(round(0.1 * len(g)))
        for id_, style in ((final, dict(color=BLEU, linewidth=2)), ("E002", STYLE["E002"])):
            k = precision_parmi_les_k(g["y"], g[f"p_{id_}"], KS_COURBE, g["fi"])
            axes[0, j].plot(k["k"], k["precision"], label=NOMS.get(id_, id_), **style)
            axes[1, j].plot(k["k"], k["rappel"], label=NOMS.get(id_, id_), **style)
        part = g["y"].mean()
        axes[0, j].axhline(part, label="hasard", **STYLE["E001"])
        axes[1, j].plot(KS_COURBE, KS_COURBE * part / g["y"].sum(), label="hasard", **STYLE["E001"])
        for i in (0, 1):
            for repere in (*KS_REPERES, dix):
                axes[i, j].axvline(repere, color=GRIS_CLAIR, linewidth=0.8)
            axe_sobre(axes[i, j])
        axes[0, j].set_title(f"{a} → {a + 1} ({len(g)} établissements ; repères : 50, 100, 10 % = {dix})", fontsize=9)
        axes[0, j].set_ylabel("précision parmi les k", color=GRIS)
        axes[1, j].set_ylabel("rappel parmi les k", color=GRIS)
        axes[1, j].set_xlabel("k : nombre d'établissements les plus à risque regardés", color=GRIS)
        axes[0, j].legend(frameon=False, fontsize=8)
    fig.suptitle("Si l'on regarde les k établissements les plus à risque : combien décrochent vraiment ?", fontsize=10)
    enregistrer(fig, chemin)


def figure_bootstrap(ecarts, resume, final, chemin):
    fig, axes = plt.subplots(1, len(ecarts), figsize=(5 * len(ecarts), 3.8))
    r = resume.set_index("statistique")
    for ax, (ref, d) in zip(np.atleast_1d(axes), ecarts.items()):
        d = d[~np.isnan(d)]
        ligne = r.loc[f"pr_auc_{final}_moins_{ref}"]
        ax.hist(d, bins=80, color=BLEU, alpha=0.75)
        ax.axvline(0, color="#2b2b2b", linewidth=1.5, label="0 : aucun écart")
        for borne in ("borne_basse_95", "borne_haute_95"):
            ax.axvline(ligne[borne], color=GRIS, linewidth=1.5, linestyle="--",
                       label="intervalle à 95 %" if borne == "borne_basse_95" else None)
        ax.set_title(f"PR-AUC {final} − {NOMS[ref]} : {ligne['estimation']:.3f}\n"
                     f"[{ligne['borne_basse_95']:.3f} ; {ligne['borne_haute_95']:.3f}]", fontsize=9)
        ax.set_xlabel("écart de PR-AUC (moyenne 2023-2024)", color=GRIS)
        ax.set_ylabel("nombre de tirages", color=GRIS)
        axe_sobre(ax)
        ax.legend(frameon=False, fontsize=7.5)
    fig.suptitle(f"Bootstrap par établissement ({len(next(iter(ecarts.values()))):,} tirages)".replace(",", " "),
                 fontsize=10)
    enregistrer(fig, chemin)


def figure_candidats(resume_candidats, final, pr_naive, pr_hasard, chemin):
    t = resume_candidats.sort_values("pr_auc_moyenne")
    fig, ax = plt.subplots(figsize=(7, 5.5))
    couleurs = [BLEU if i == final else GRIS_CLAIR for i in t["id"]]
    ax.barh([f"{i} · {m}" for i, m in zip(t["id"], t["modele"])], t["pr_auc_moyenne"], color=couleurs, height=0.6)
    ax.axvline(pr_naive, label=f"règle naïve {pr_naive:.3f}", **STYLE["E002"])
    ax.axvline(pr_hasard, label=f"hasard {pr_hasard:.3f}", **STYLE["E001"])
    for y, v in enumerate(t["pr_auc_moyenne"]):
        ax.text(v + 0.002, y, f"{v:.3f}", va="center", fontsize=7, color=GRIS)
    ax.set_xlabel("PR-AUC au test (moyenne 2023 et 2024)", color=GRIS)
    ax.set_title(f"Les 14 candidats au test — pour information : le modèle du projet est {final},\n"
                 "choisi avant le test ; ce classement ne change pas le choix", fontsize=9)
    axe_sobre(ax)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    enregistrer(fig, chemin)


def figure_validation_au_test(scores_validation, scores_test_, final, chemin):
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    for id_, style in ((final, dict(color=BLEU, linewidth=2)), ("E002", STYLE["E002"]), ("E001", STYLE["E001"])):
        v = scores_validation[(scores_validation["id"] == id_) & (scores_validation["population"] == "toutes")
                              & (scores_validation["annees_entrainement"] >= 3)].sort_values("annee_validee")
        t = scores_test_[(scores_test_["id"] == id_) & (scores_test_["population"] == "toutes")
                         & scores_test_["annee"].isin(["2023", "2024"])].sort_values("annee")
        x = [str(a) for a in v["annee_validee"]] + [f"{a} (test)" for a in t["annee"]]
        ax.plot(x, list(v["pr_auc"]) + list(t["pr_auc"]), marker="o", markersize=5, label=NOMS.get(id_, id_), **style)
    n_val = 5
    ax.axvspan(n_val - 0.5, n_val + 1.5, color=GRILLE, alpha=0.6, zorder=0)
    bas, haut = ax.get_ylim()
    ax.text(n_val + 0.5, bas + 0.02 * (haut - bas), "test", ha="center", va="bottom", fontsize=8, color=GRIS)
    ax.set_xlabel("année des passages t → t+1 (validation : 5 plis ; puis test)", color=GRIS)
    ax.set_ylabel("PR-AUC", color=GRIS)
    ax.set_title(f"{final} de la validation au test : le modèle tient-il dans le temps ?", fontsize=9)
    axe_sobre(ax)
    ax.legend(frameon=False, fontsize=8)
    enregistrer(fig, chemin)


def figure_sous_groupes(sous_groupes, final, chemin):
    """PR-AUC d'E069 et du hasard (part de y = 1) par modalité ; « trop peu de cas » : barre grise, sans valeur."""
    variables = list(dict.fromkeys(sous_groupes["variable"]))
    hauteurs = [max(2.2, 0.32 * (sous_groupes["variable"] == v).sum() + 1) for v in variables]
    fig, axes = plt.subplots(len(variables), 1, figsize=(7.5, sum(hauteurs)),
                             gridspec_kw={"height_ratios": hauteurs})
    for ax, v in zip(np.atleast_1d(axes), variables):
        g = sous_groupes[sous_groupes["variable"] == v].reset_index(drop=True)
        y = np.arange(len(g))
        assez = ~g["trop_peu_de_cas"].astype(bool)
        ax.barh(y[assez], g.loc[assez, "pr_auc"], color=BLEU, height=0.6,
                label=f"{final} : PR-AUC (sous-groupes d'au moins 10 y = 1)")
        ax.scatter(g.loc[assez, "pr_auc_hasard"], y[assez], marker="|", s=220, color=GRIS, zorder=3,
                   label="hasard (part de y = 1 du sous-groupe)")
        for i, r in g.iterrows():
            texte = (f"{r['pr_auc']:.3f} · {int(r['y1'])} y = 1" if assez[i]
                     else f"trop peu de cas ({int(r['y1'])} y = 1) : non commenté")
            ax.text((r["pr_auc"] if assez[i] and pd.notna(r["pr_auc"]) else 0) + 0.005, i, texte, va="center",
                    fontsize=7, color=GRIS)
        ax.set_yticks(y, [f"{m} ({n})" for m, n in zip(g["modalite"], g["lignes"])], fontsize=7.5)
        ax.set_ylim(len(g) - 0.4, -0.6)
        ax.set_xlim(0, max(1e-3, sous_groupes["pr_auc"].max(skipna=True)) * 1.35)
        ax.set_title(LIBELLES_SOUS_GROUPES.get(v, v) + " (entre parenthèses : nombre de lignes)", fontsize=9)
        axe_sobre(ax)
    np.atleast_1d(axes)[-1].set_xlabel("PR-AUC au test, 2023 et 2024 regroupées", color=GRIS)
    poignees, libelles = np.atleast_1d(axes)[0].get_legend_handles_labels()
    fig.suptitle(f"{final} par sous-groupe : marche-t-il partout ?", fontsize=10, y=0.995)
    fig.legend(poignees, libelles, loc="upper center", ncol=2, frameon=False, fontsize=8,
               bbox_to_anchor=(0.5, 0.985))
    fig.tight_layout(rect=(0, 0, 1, 0.975))
    fig.savefig(chemin, dpi=150)
    plt.close(fig)


def figure_coefficients(coef, final, chemin):
    """Les 15 plus grands coefficients d'E069 (variables centrées-réduites : comparables entre elles)."""
    c = coef.iloc[::-1]
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.barh(c["variable"], c["coefficient"], color=[ORANGE if v > 0 else BLEU for v in c["coefficient"]],
            height=0.6)
    ax.axvline(0, color=GRIS, linewidth=1)
    ax.set_xlabel("coefficient (variables centrées-réduites) ; > 0 : plus de risque, < 0 : moins de risque",
                  color=GRIS, fontsize=8)
    ax.set_title(f"{final} : les 15 plus grands coefficients, appris sur l'entraînement", fontsize=9)
    axe_sobre(ax)
    ax.tick_params(axis="y", labelsize=7.5)
    enregistrer(fig, chemin)


def figure_variantes(variantes, final, chemin):
    """PR-AUC moyenne 2023-2024 (toutes les lignes) d'E069, de la règle naïve et du hasard, pour la règle
    retenue (en haut) et chaque variante ; nombre de lignes et de y = 1 à droite."""
    v = variantes[(variantes["annee"] == "moyenne") & (variantes["population"] == "toutes")]
    ordre = list(dict.fromkeys(v["variante"]))
    fig, ax = plt.subplots(figsize=(8.5, 0.42 * len(ordre) + 1.6))
    y = np.arange(len(ordre))
    for id_, style in ((final, dict(color=BLEU, marker="o", s=42)), ("E002", dict(color=ORANGE, marker="o", s=30)),
                       ("E001", dict(color=GRIS, marker="|", s=160))):
        d = v[v["id"] == id_].set_index("variante").loc[ordre]
        ax.scatter(d["pr_auc"], y, label=NOMS.get(id_, id_), zorder=3, **style)
    d = v[v["id"] == final].set_index("variante").loc[ordre]
    haut = v["pr_auc"].max() * 1.05
    for i, (_, r) in enumerate(d.iterrows()):
        ax.text(haut, i, f"{int(r['lignes'])} lignes, {int(r['y1'])} y = 1", va="center", fontsize=7, color=GRIS)
    ax.axhspan(-0.5, 0.5, color=GRILLE, alpha=0.6, zorder=0)
    ax.set_yticks(y, [d.at[n, "libelle"] for n in ordre], fontsize=7.5)
    ax.set_ylim(len(ordre) - 0.5, -0.5)
    ax.set_xlim(0, haut * 1.35)
    ax.set_xlabel("PR-AUC au test (moyenne 2023 et 2024, toutes les lignes)", color=GRIS)
    ax.set_title(f"{final} et les références sur d'autres définitions de la cible (modèles inchangés)\n"
                 "en haut : la règle retenue ; chaque ligne change une seule règle", fontsize=9)
    axe_sobre(ax)
    poignees, libelles = ax.get_legend_handles_labels()
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.legend(poignees, libelles, loc="lower center", ncol=3, frameon=False, fontsize=8)
    fig.savefig(chemin, dpi=150)
    plt.close(fig)


ORDRE_CLASSES = ["décrochage", "fermeture", "arrêt du MCO", "fermeture ou arrêt du MCO"]


def figure_classes(par_classe, final, chemin):
    """Rappel parmi les 10 % plus à risque de chaque année, par classe de y = 1, E069 et règle naïve."""
    classes = [c for c in ORDRE_CLASSES if c in set(par_classe["classe"])]
    fig, ax = plt.subplots(figsize=(8.5, 0.6 * len(classes) + 1.8))
    y = np.arange(len(classes))
    for k, (id_, couleur) in enumerate(((final, BLEU), ("E002", ORANGE))):
        d = par_classe[par_classe["id"] == id_].set_index("classe").loc[classes]
        ax.barh(y + (k - 0.5) * 0.36, d["rappel_plus_a_risque"], height=0.34, color=couleur, label=NOMS.get(id_, id_))
        for i, (_, r) in enumerate(d.iterrows()):
            ax.text(r["rappel_plus_a_risque"] + 0.01, i + (k - 0.5) * 0.36,
                    f"{int(r['dans_les_plus_a_risque'])} / {int(r['cas'])}", va="center", fontsize=7, color=GRIS)
    d = par_classe[par_classe["id"] == final].set_index("classe").loc[classes]
    ax.set_yticks(y, [f"{c}{' (trop peu de cas)' if t else ''}" for c, t in zip(classes, d["trop_peu_de_cas"])],
                  fontsize=8)
    ax.set_ylim(len(classes) - 0.5, -0.6)
    ax.set_xlim(0, 1.1)
    ax.set_xlabel("part des cas repérés parmi les 10 % les plus à risque de l'année", color=GRIS, fontsize=9)
    ax.set_title(f"{final} par classe de y = 1 (test 2023-2024) : qui est repéré ?", fontsize=9)
    axe_sobre(ax)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    enregistrer(fig, chemin)


def main():
    config = charger_config()
    racine, graine, d = racine_projet(), config["projet"]["graine"], config["decoupage"]
    commit, modifie = version_du_code(racine)
    if modifie:
        sys.exit("Code modifié non commité (src/, scripts/, config.yaml) : commiter avant le test.")
    sortie = racine / "resultats" / "06_test"
    tableaux, figures = sortie / "tableaux", sortie / "figures"
    equite, interpretation = racine / "resultats" / "07_equite_regions", racine / "resultats" / "08_interpretation"
    try:
        fichier_fait = verifier_premier_lancement(sortie)
    except RuntimeError as erreur:
        sys.exit(str(erreur))

    reappris = pd.read_csv(racine / "resultats" / "07_reapprentissage" / "modeles_reappris.csv", dtype={"id": str})
    for _, r in reappris.iterrows():
        f = racine / r["fichier"]
        if not f.exists() or md5(f) != r["md5"]:
            sys.exit(f"{r['id']} : joblib absent ou différent de celui du réapprentissage ({f}).")
    modeles = {r["id"]: joblib.load(racine / r["fichier"]) for _, r in reappris.iterrows()}
    final = reappris.loc[reappris["final"], "id"].tolist()
    if len(final) != 1:
        sys.exit(f"Un seul modèle final attendu : {final}")
    final = final[0]

    chemin_table = chemin_donnees(config, "dossier_preparees") / "modelisation_mco.parquet"
    signature = empreinte(chemin_table)
    if set(reappris["empreinte_table"]) != {signature}:
        sys.exit("La table a changé depuis le réapprentissage.")
    table = pd.read_parquet(chemin_table)
    panel = pd.read_parquet(chemin_donnees(config, "dossier_preparees") / "panel_mco.parquet")
    panel["activite"] = calculer_activite(panel, config)

    # Variantes : tables de la SAE lues avant le lancement ; la variante « base » doit redonner la table
    annees = range(config["donnees"]["annee_debut"], config["donnees"]["annee_fin"] + 1)
    extraites = chemin_donnees(config, "dossier_extraites")
    identite, smr = empiler_table(config, "ID", annees, extraites), empiler_table(config, "SSR_SMR", annees, extraites)
    if not verifier_reproduction(construire_lignes("base", panel, identite, config), table):
        sys.exit("La variante « base » ne redonne pas la table de modélisation : variantes non fiables.")

    def partie(nom):
        return ajouter_annee_avant(table[table["partie"] == nom].sort_values(["t", "fi"]).reset_index(drop=True), panel)

    entrainement = partie("entrainement")
    test = partie("test")
    covid = partie("covid")
    if sorted(test["t"].unique()) != sorted(d["annees_test"]):
        sys.exit(f"Années du test inattendues : {sorted(test['t'].unique())}")

    # Le test commence : la trace est écrite avant le premier score
    marquer_lancement(fichier_fait, {"etat": "commencé", "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                     "commit": commit, "empreinte_table": signature, "modele_final": final,
                                     "joblib": dict(zip(reappris["id"], reappris["md5"])), "tirages": TIRAGES})
    for dossier in (sortie, equite, interpretation):
        (dossier / "tableaux").mkdir(parents=True, exist_ok=True)
        (dossier / "figures").mkdir(parents=True, exist_ok=True)
    debut = time.time()

    p_hasard = float(entrainement["y"].mean())
    naive = LogisticRegression(C=C_SANS_PENALITE, max_iter=1000).fit(np.log1p(entrainement[["activite"]]),
                                                                    entrainement["y"])

    def predictions(donnees, nom_partie, seulement=None):
        p = donnees[["fi", "t", "y", "classe", "activite", "catr", "stjr", "reg_actuelle"]].copy()
        p["partie"] = nom_partie
        p["p_E001"] = p_hasard
        p["p_E002"] = naive.predict_proba(np.log1p(donnees[["activite"]]))[:, 1]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for id_, m in modeles.items():
                if seulement is not None and id_ not in seulement:
                    continue
                x = donnees if m["passe"] else donnees.drop(columns=VARIABLES_DU_PASSE)
                p[f"p_{id_}"] = predire_probabilites(m, x)
        return p

    pt, pc = predictions(test, "test"), predictions(covid, "covid")
    pd.concat([pt, pc]).to_parquet(chemin_donnees(config, "dossier_preparees") / "predictions_test.parquet",
                                   index=False)

    # D1. Scores de tous les modèles au test
    ids = ["E001", "E002", *reappris["id"]]
    role = {i: ("final" if i == final else "référence" if i in NOMS else "candidat, pour information") for i in ids}
    nom_modele = {"E001": "hasard", "E002": "regle_naive", **dict(zip(reappris["id"], reappris["modele"]))}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tous = pd.concat([scores_test(pt, f"p_{i}", p_hasard).assign(id=i, modele=nom_modele[i], role=role[i])
                          for i in ids])
    colonnes = ["id", "modele", "role", "annee", "population", "lignes", "y1", "pr_auc", "pr_auc_hasard", "roc_auc",
                "brier", "brier_hasard"]
    tous[colonnes].to_csv(tableaux / "scores_test.csv", index=False)
    moy = tous[(tous["annee"] == "moyenne") & (tous["population"] == "toutes")].set_index("id")
    resume_candidats = pd.DataFrame({"id": reappris["id"], "modele": reappris["modele"],
                                     "pr_auc_moyenne": moy.loc[reappris["id"], "pr_auc"].to_numpy(),
                                     "roc_auc_moyenne": moy.loc[reappris["id"], "roc_auc"].to_numpy(),
                                     "brier_moyen": moy.loc[reappris["id"], "brier"].to_numpy()})
    resume_candidats["role"] = resume_candidats["id"].map(role)
    resume_candidats.sort_values("pr_auc_moyenne", ascending=False).to_csv(
        tableaux / "candidats_pour_information.csv", index=False)

    # Bootstrap par établissement
    resume, ecarts = bootstrap_test(pt, {i: f"p_{i}" for i in (final, "E002", "E001")}, final, ["E002", "E001"],
                                    TIRAGES, graine)
    resume.to_csv(tableaux / "bootstrap_test.csv", index=False)

    # D2. Fiabilité d'E069
    calibrations = {i: calibration_par_dixieme(pt["y"], pt[f"p_{i}"]) for i in (final, "E002")}
    pd.concat([c.assign(id=i) for i, c in calibrations.items()]).to_csv(tableaux / "calibration_test.csv",
                                                                         index=False)
    reperes = []
    for a, g in pt.groupby("t"):
        ks = [*KS_REPERES, int(round(0.1 * len(g)))]
        for i in (final, "E002"):
            reperes.append(precision_parmi_les_k(g["y"], g[f"p_{i}"], ks, g["fi"])
                           .assign(id=i, annee=a, repere=["50", "100", "10 %"], part_y1=g["y"].mean()))
    pd.concat(reperes).to_csv(tableaux / "precision_parmi_les_k.csv", index=False)
    pt["quintile_taille"], bornes = quintiles_de_taille(entrainement["activite"], pt["activite"])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sous_groupes = pd.concat([scores_par_sous_groupe(pt, f"p_{final}", v, p_hasard)
                                  for v in SOUS_GROUPES])
    sous_groupes.to_csv(equite / "tableaux" / "sous_groupes_test.csv", index=False)
    pd.DataFrame({"quintile": [1, 2, 3, 4], "borne_haute_activite": bornes}).to_csv(
        equite / "tableaux" / "bornes_quintiles_taille.csv", index=False)
    pipe = modeles[final]["pipeline"]
    coef = pd.DataFrame({"variable": pipe.named_steps["preparation"].noms_,
                         "coefficient": pipe.named_steps["modele"].coef_[0]})
    coef = coef.reindex(coef["coefficient"].abs().sort_values(ascending=False).index).head(15)
    coef.to_csv(interpretation / "tableaux" / f"coefficients_{final}.csv", index=False)

    # D3. Variantes promises : E069 et les références, tels quels, sur d'autres définitions de la cible
    pt["classe_rapport"] = classe_rapport(pt, panel, identite, smr, config["donnees"]["annee_fin"])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        par_classe = pd.concat([scores_par_classe(pt, f"p_{i}", "classe_rapport", p_hasard).assign(id=i)
                                for i in (final, "E002")])
    par_classe.to_csv(tableaux / "scores_par_classe_test.csv", index=False)
    resultats_variantes = []
    for nom, (libelle, *_) in VARIANTES.items():
        lv = construire_lignes(nom, panel, identite, config)
        lv = ajouter_annee_avant(lv[lv["partie"] == "test"].sort_values(["t", "fi"]).reset_index(drop=True), panel)
        pv = predictions(lv, "test", seulement=[final])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            resultats_variantes += [scores_test(pv, f"p_{i}", p_hasard).assign(variante=nom, libelle=libelle, id=i)
                                    for i in (final, "E002", "E001")]
    variantes = pd.concat(resultats_variantes)
    variantes = variantes[["variante", "libelle", "id", "annee", "population", "lignes", "y1", "pr_auc",
                           "pr_auc_hasard", "roc_auc", "brier", "brier_hasard"]]
    variantes.to_csv(tableaux / "variantes_test.csv", index=False)
    base = variantes[(variantes["variante"] == "base") & (variantes["annee"] == "moyenne")
                     & (variantes["population"] == "toutes")].set_index("id")
    controle_base = bool(np.isclose(base.at[final, "pr_auc"], moy.at[final, "pr_auc"]))

    # Après le test, pour information : passages covid
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        covid_scores = pd.concat([scores_test(pc, f"p_{i}", p_hasard).assign(id=i, modele=nom_modele[i])
                                  for i in (final, "E002", "E001")])
    covid_scores.to_csv(tableaux / "scores_covid.csv", index=False)
    calibrations_covid = {i: calibration_par_dixieme(pc["y"], pc[f"p_{i}"]) for i in (final, "E002")}
    pd.concat([c.assign(id=i) for i, c in calibrations_covid.items()]).to_csv(tableaux / "calibration_covid.csv",
                                                                               index=False)

    # Courbes
    figure_pr_roc(pt, final, figures / "courbes_pr_test.png", figures / "courbes_roc_test.png", "test")
    figure_calibration(calibrations, figures / "calibration_test.png", "test 2023-2024")
    figure_k(pt, final, figures / "precision_parmi_les_k_test.png")
    figure_bootstrap(ecarts, resume, final, figures / "bootstrap_ecarts_test.png")
    r = resume.set_index("statistique")
    figure_candidats(resume_candidats, final, moy.at["E002", "pr_auc"], moy.at["E001", "pr_auc"],
                     figures / "candidats_pour_information.png")
    figure_validation_au_test(pd.read_csv(racine / "resultats" / "06_modeles" / FICHIER_SCORES, dtype={"id": str}),
                              tous, final, figures / "validation_au_test.png")
    figure_pr_roc(pc, final, figures / "courbes_pr_covid.png", figures / "courbes_roc_covid.png", "covid")
    figure_calibration(calibrations_covid, figures / "calibration_covid.png", "covid 2019-2020")
    figure_sous_groupes(sous_groupes, final, equite / "figures" / "sous_groupes_test.png")
    figure_coefficients(coef, final, interpretation / "figures" / f"coefficients_{final}.png")
    figure_variantes(variantes, final, figures / "variantes_test.png")
    figure_classes(par_classe, final, figures / "classes_test.png")

    produits = sorted(p for dossier in (sortie, equite, interpretation)
                      for p in [*(dossier / "tableaux").glob("*.csv"), *(dossier / "figures").glob("*.png")])
    marquer_lancement(fichier_fait, {"etat": "terminé", "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                     "commit": commit, "empreinte_table": signature, "modele_final": final,
                                     "joblib": dict(zip(reappris["id"], reappris["md5"])), "tirages": TIRAGES,
                                     "duree_s": round(time.time() - debut, 1),
                                     "variante_base_egale_au_resultat": controle_base,
                                     "produits": {p.relative_to(racine).as_posix(): md5(p) for p in produits}})
    m = moy.loc[final]
    print(f"Test terminé en {time.time() - debut:.0f} s ; code {commit}")
    print(f"{final} : PR-AUC moyenne 2023-2024 {m['pr_auc']:.4f} "
          f"[{r.at[f'pr_auc_{final}', 'borne_basse_95']:.4f} ; {r.at[f'pr_auc_{final}', 'borne_haute_95']:.4f}] ;"
          f" règle naïve {moy.at['E002', 'pr_auc']:.4f} ; hasard {moy.at['E001', 'pr_auc']:.4f}")
    print(f"Brier {final} {m['brier']:.4f} ; hasard {moy.at['E001', 'brier']:.4f}")
    print(f"Variantes : {len(VARIANTES)} définitions ; la variante « base » redonne le résultat : {controle_base}")
    print(f"Résultats : {sortie}, {equite}, {interpretation}")


if __name__ == "__main__":
    main()
