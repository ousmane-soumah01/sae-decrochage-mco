"""Étape 13 : analyses d'après le test, pour information.

Lancement, depuis la racine du dépôt (après scripts/12_test.py) :
    python scripts/13_apres_test.py
Règle : docs/decisions.md, « Après le test, pour information : analyses complémentaires ».

  - lit les probabilités déjà enregistrées par scripts/12_test.py (donnees/preparees/predictions_test.parquet) ;
    ne charge aucun modèle, ne réapprend rien, ne relance pas le test ; refuse de tourner si le test n'a pas
    été lancé (resultats/06_test/test_fait.json absent) ;
  - liste fixée d'avance : les 10 % les plus à risque de chaque année (src.test_final.dans_les_plus_a_risque) ;
  - 1. pour chaque modèle passé au test : trouvés, ratés, fausses alertes, stables reconnus ; seuil de 50 % ;
    143 désignés ; longueur de liste pour trouver la moitié et les trois quarts des y = 1 ;
  - 2. matrices de confusion d'E069 et de la règle naïve, par année et en tout (et la valeur attendue du hasard) ;
  - 3. courbe de gain : part des y = 1 trouvés selon la part des établissements signalés ;
  - 4. profil des quatre groupes d'E069 (taille, chirurgie, durée de séjour, passé, écart réel en t + 1…),
    classes de y = 1, cinquièmes de taille, évolution réelle des fausses alertes ;
  - 5. rangs des 14 candidats en validation et au test (corrélation de Spearman) ;
  - 6. variantes de la cible lues par rapport à la règle naïve et au hasard.
Produit (agrégés seulement, aucun FINESS) : resultats/09_apres_test/tableaux/*.csv et figures/*.png.
"""

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import average_precision_score, roc_auc_score  # noqa: E402

from src.activite import calculer_activite  # noqa: E402
from src.apres_test import GROUPES, courbe_de_gain, groupes_d_erreur, longueur_pour_trouver, matrice_de_confusion  # noqa: E402
from src.cible import construire_passages, ecarts_et_decrochages  # noqa: E402
from src.config import charger_config, chemin_donnees, racine_projet  # noqa: E402
from src.test_final import dans_les_plus_a_risque  # noqa: E402

FINAL, NAIVE, HASARD = "E069", "E002", "E001"
PART_LISTE = 0.1
MODELES_LOCAUX = ("parzen", "acp_parzen", "acp_knn")
BLEU, ORANGE, GRIS, GRILLE, GRIS_CLAIR = "#2a78d6", "#eb6834", "#6b6a64", "#e6e5e0", "#b9b7af"
LIBELLES = {"trouve": "trouvés", "rate": "ratés", "fausse_alerte": "fausses alertes",
            "stable_reconnu": "stables reconnus"}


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


def ecrire(table, chemin, **options):
    """Écrit un tableau agrégé ; refuse toute colonne ou tout index de FINESS."""
    noms = list(table.columns) + list(table.index.names)
    if "fi" in noms:
        raise ValueError(f"{chemin.name} : un tableau de resultats/ ne contient jamais de FINESS.")
    table.to_csv(chemin, **options)


def comptes_par_modele(d, ids, journal):
    """1. Scores et erreurs de chaque modèle au test."""
    n, positifs, lignes = len(d), int(d["y"].sum()), []
    for i in ids:
        c = f"p_{i}"
        p = d[c].clip(0, 1)
        pr = np.mean([average_precision_score(g["y"], g[c]) for _, g in d.groupby("t")])
        roc = np.mean([roc_auc_score(g["y"], g[c]) if g[c].nunique() > 1 else 0.5 for _, g in d.groupby("t")])
        seuil50 = matrice_de_confusion(d["y"], p >= 0.5)
        k143 = d.assign(p=p).sort_values(["p", "fi"], ascending=[False, True]).head(positifs)["y"].sum()
        liste = matrice_de_confusion(d["y"], dans_les_plus_a_risque(d, c, PART_LISTE))
        k50, k75 = longueur_pour_trouver(d, c, 0.5), longueur_pour_trouver(d, c, 0.75)
        lignes.append({
            "id": i, "modele": journal.loc[i, "modele"], "pr_auc_validation": journal.loc[i, "pr_auc_5_plis"],
            "pr_auc_test": pr, "roc_auc_test": roc,
            "seuil50_signales": seuil50["signales"], "seuil50_trouves": seuil50["trouve"],
            "seuil50_bonnes_reponses": (seuil50["trouve"] + seuil50["stable_reconnu"]) / n,
            "k143_trouves": int(k143), "k143_bonnes_reponses": (n - 2 * (positifs - int(k143))) / n,
            **{f"liste10_{g}": liste[g] for g in GROUPES}, "liste10_signales": liste["signales"],
            "moitie_signales": k50, "moitie_fausses_alertes": k50 - int(np.ceil(0.5 * positifs)),
            "trois_quarts_signales": k75, "trois_quarts_fausses_alertes": k75 - int(np.ceil(0.75 * positifs))})
    return pd.DataFrame(lignes).sort_values("pr_auc_test", ascending=False)


def matrices(d):
    """2. Matrices de confusion (liste des 10 %) d'E069, du hasard (valeur attendue) et de la règle naïve."""
    lignes = []
    for quand, g in [*((str(a), g) for a, g in d.groupby("t")), ("2023-2024", d)]:
        for i in (FINAL, NAIVE):
            signale = dans_les_plus_a_risque(g, f"p_{i}", PART_LISTE)
            lignes.append({"annees": quand, "id": i, **matrice_de_confusion(g["y"], signale)})
        k = sum(int(round(PART_LISTE * len(x))) for _, x in g.groupby("t"))
        trouve = k * g["y"].mean()
        lignes.append({"annees": quand, "id": f"{HASARD} (attendu)", "trouve": trouve,
                       "rate": g["y"].sum() - trouve, "fausse_alerte": k - trouve,
                       "stable_reconnu": (len(g) - g["y"].sum()) - (k - trouve), "signales": k})
    return pd.DataFrame(lignes)


def figure_matrices(m, chemin):
    tout = m[m["annees"] == "2023-2024"].set_index("id")
    fig, axes = plt.subplots(1, 3, figsize=(12.6, 3.6))
    matrices_montrees = ((FINAL, f"{FINAL} (modèle final)", ""), (f"{HASARD} (attendu)", "hasard (valeur attendue)", "≈ "),
                         (NAIVE, "règle naïve (taille seule)", ""))
    for k, (ax, (i, nom, approx)) in enumerate(zip(axes, matrices_montrees)):
        r = tout.loc[i]
        cases = np.array([[r["trouve"], r["rate"]], [r["fausse_alerte"], r["stable_reconnu"]]], dtype=float)
        ax.imshow(np.array([[1, 0], [0, 1]]), cmap=matplotlib.colors.ListedColormap(["#f6f5f1", "#dbe8f8"]))
        for (a, b), v in np.ndenumerate(cases):
            ax.text(b, a, f"{approx}{v:.0f}\n{LIBELLES[GROUPES[2 * a + b]]}", ha="center", va="center", fontsize=10)
        ax.set_xticks([0, 1], ["signalé", "non signalé"])
        ax.set_yticks([0, 1], ["décroche (y = 1)", "stable (y = 0)"] if k == 0 else [])
        ax.tick_params(colors=GRIS, labelsize=8, length=0)
        for cote in ax.spines.values():
            cote.set_visible(False)
        ax.set_title(nom, fontsize=9)
    fig.suptitle("Test 2023-2024 : les 10 % les plus à risque de chaque année (280 signalés sur 2 796)",
                 fontsize=9, color=GRIS)
    enregistrer(fig, chemin)


def gains(d):
    """3. Courbes de gain d'E069 et de la règle naïve (toutes années ensemble)."""
    return pd.concat([courbe_de_gain(d, f"p_{i}").assign(id=i) for i in (FINAL, NAIVE)])


def figure_gains(g, d, chemin):
    fig, ax = plt.subplots(figsize=(6, 4.3))
    for i, style, nom in ((FINAL, dict(color=BLEU, linewidth=2), f"{FINAL} (modèle final)"),
                          (NAIVE, dict(color=ORANGE, linewidth=2), "règle naïve (taille seule)")):
        c = g[g["id"] == i]
        ax.plot(c["part_signalee"], c["part_trouvee"], label=nom, **style)
    ax.plot([0, 1], [0, 1], color=GRIS, linewidth=1.5, linestyle="--", label="hasard")
    notes = []
    for part in (0.5, 0.75):
        k = longueur_pour_trouver(d, f"p_{FINAL}", part)
        ax.plot([k / len(d)], [part], "o", color=BLEU, markersize=6, markeredgecolor="white", zorder=3)
        notes.append(f"{part * 100:.0f} % des décrochages : {100 * k / len(d):.1f} % signalés".replace(".", ","))
    ax.text(0.52, 0.30, f"{FINAL} (points bleus)\n" + "\n".join(notes), fontsize=8, color=GRIS, va="top")
    ax.set_xlabel("part des établissements signalés (les plus à risque d'abord)", color=GRIS, fontsize=9)
    ax.set_ylabel("part des décrochages trouvés", color=GRIS, fontsize=9)
    ax.set_title("Longueur de la liste et décrochages trouvés (test 2023-2024)", fontsize=9)
    axe_sobre(ax)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    enregistrer(fig, chemin)


def profils(d, config):
    """4. Profil des quatre groupes d'E069 (liste des 10 %)."""
    d = d.assign(groupe=groupes_d_erreur(d["y"], dans_les_plus_a_risque(d, f"p_{FINAL}", PART_LISTE)).to_numpy())
    dossier = chemin_donnees(config, "dossier_preparees")
    table = pd.read_parquet(dossier / "modelisation_mco.parquet")
    e = d[["fi", "t", "y", "groupe", f"p_{FINAL}", "classe"]].merge(
        table.drop(columns=["y", "classe"]), on=["fi", "t"], how="left", validate="one_to_one")
    panel = pd.read_parquet(dossier / "panel_mco.parquet")
    panel["activite"] = calculer_activite(panel, config)
    passages = ecarts_et_decrochages(construire_passages(panel, config), config)
    e = e.merge(passages[["fi", "t", "ecart_points"]], on=["fi", "t"], how="left", validate="one_to_one")
    g = e.groupby("groupe")
    profil = pd.DataFrame({
        "n": g.size(), "probabilite_moyenne": g[f"p_{FINAL}"].mean(), "activite_mediane": g["activite"].median(),
        "lits_mco_median": g["lit_mco"].median(),
        "part_sans_chirurgie": g["part_journees_chi"].apply(lambda s: (s.fillna(0) == 0).mean()),
        "dms_mediane": g["duree_moyenne_sejour_mco"].median(),
        "part_partielle_mediane": g["part_partielle_mco"].median(), "part_avec_urgences": g["a_urgences"].mean(),
        "part_forte_baisse_passee": g["ecart_passe"].apply(lambda s: (s < -0.1).mean()),
        "instabilite_passee_mediane": g["ecart_passe_abs"].median(),
        "ecart_points_t1_median": g["ecart_points"].median(),
        "part_prive_lucratif": g["stjr"].apply(lambda s: (s.astype(str) == "2").mean())}).reindex(list(GROUPES))
    classes = pd.crosstab(e.loc[e["y"] == 1, "groupe"], e.loc[e["y"] == 1, "classe"]).reindex(list(GROUPES[:2]))
    cinquiemes = pd.crosstab(e["groupe"], pd.qcut(e["activite"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5])).reindex(list(GROUPES))
    cinquiemes.columns.name = "cinquieme_de_taille_du_test"
    fa = e.loc[e["groupe"] == "fausse_alerte", "ecart_points"]
    evolution = pd.Series({"moins_de_-15_points": int((fa < -15).sum()),
                           "de_-15_a_-5_points": int(((fa >= -15) & (fa < -5)).sum()),
                           "au_moins_-5_points": int((fa >= -5).sum()), "inconnu": int(fa.isna().sum())},
                          name="fausses_alertes")
    return profil, classes, cinquiemes, evolution


def rangs(racine, journal):
    """5. Rangs des 14 candidats en validation et au test."""
    cand = pd.read_csv(racine / "resultats/06_test/tableaux/candidats_pour_information.csv").set_index("id")
    r = pd.DataFrame({"modele": cand["modele"], "val_pr_auc": journal.loc[cand.index, "pr_auc_5_plis"],
                      "val_roc_auc": journal.loc[cand.index, "roc_auc_5_plis"],
                      "val_brier": journal.loc[cand.index, "brier_5_plis"], "test_pr_auc": cand["pr_auc_moyenne"]})
    for col, croissant in (("val_pr_auc", False), ("val_roc_auc", False), ("val_brier", True), ("test_pr_auc", False)):
        r[f"rang_{col}"] = r[col].rank(ascending=croissant, method="min").astype(int)
    hors_locaux = r[~r["modele"].isin(MODELES_LOCAUX)]
    spearman = pd.Series({"14_candidats": r["val_pr_auc"].corr(r["test_pr_auc"], method="spearman"),
                          f"{len(hors_locaux)}_sans_modeles_locaux":
                              hors_locaux["val_pr_auc"].corr(hors_locaux["test_pr_auc"], method="spearman")},
                         name="spearman_validation_test")
    return r.sort_values("val_pr_auc", ascending=False), spearman


def variantes(racine):
    """6. Variantes de la cible : E069 face à la règle naïve et au hasard, dans chaque variante."""
    v = pd.read_csv(racine / "resultats/06_test/tableaux/variantes_test.csv")
    sorties = []
    for population in ("toutes", "decrochages", "sorties"):
        m = v[(v["annee"] == "moyenne") & (v["population"] == population)]
        t = m.pivot_table(index="variante", columns="id", values="pr_auc", sort=False)
        y1 = m[m["id"] == FINAL].set_index("variante")["y1"]
        sorties.append(pd.DataFrame({"population": population, "y1": y1, FINAL: t[FINAL], "regle_naive": t[NAIVE],
                                     "hasard": t[HASARD], "ecart_regle_naive": t[FINAL] - t[NAIVE],
                                     "fois_le_hasard": t[FINAL] / t[HASARD]}))
    return pd.concat(sorties)


def main():
    config, racine = charger_config(), racine_projet()
    if not (racine / "resultats/06_test/test_fait.json").exists():
        sys.exit("Le test n'a pas été lancé (resultats/06_test/test_fait.json absent) : rien à analyser.")
    sortie = racine / "resultats/09_apres_test"
    tableaux, figures = sortie / "tableaux", sortie / "figures"
    for dossier in (tableaux, figures):
        dossier.mkdir(parents=True, exist_ok=True)

    pred = pd.read_parquet(chemin_donnees(config, "dossier_preparees") / "predictions_test.parquet")
    d = pred[pred["partie"] == "test"].reset_index(drop=True)
    journal = pd.read_csv(racine / "resultats/06_modeles/journal_experiences.csv").set_index("id")
    ids = [c[2:] for c in d.columns if c.startswith("p_")]
    print(f"Test : {len(d)} passages, {int(d['y'].sum())} y = 1 ; {len(ids)} modèles (dont les deux références)")

    comptes = comptes_par_modele(d, ids, journal)
    ecrire(comptes, tableaux / "comptes_et_erreurs_par_modele.csv", index=False)
    m = matrices(d)
    ecrire(m, tableaux / "matrices_de_confusion.csv", index=False)
    figure_matrices(m, figures / "matrices_de_confusion.png")
    g = gains(d)
    ecrire(g, tableaux / "courbes_de_gain.csv", index=False)
    figure_gains(g, d, figures / "courbe_de_gain.png")
    profil, classes, cinquiemes, evolution = profils(d, config)
    ecrire(profil.T, tableaux / "profil_des_groupes_E069.csv")
    ecrire(classes, tableaux / "classes_y1_par_groupe_E069.csv")
    ecrire(cinquiemes, tableaux / "cinquiemes_de_taille_par_groupe_E069.csv")
    ecrire(evolution.to_frame(), tableaux / "fausses_alertes_evolution_reelle.csv")
    r, spearman = rangs(racine, journal)
    ecrire(r, tableaux / "rangs_validation_test.csv")
    ecrire(spearman.to_frame(), tableaux / "spearman_validation_test.csv")
    ecrire(variantes(racine), tableaux / "variantes_lecture.csv")

    tout = m[(m["annees"] == "2023-2024") & (m["id"] == FINAL)].iloc[0]
    print(f"{FINAL}, 10 % les plus à risque : {tout['trouve']:.0f} trouvés, {tout['rate']:.0f} ratés, "
          f"{tout['fausse_alerte']:.0f} fausses alertes, {tout['stable_reconnu']:.0f} stables reconnus")
    ligne = comptes.set_index("id").loc[FINAL]
    print(f"{FINAL}, la moitié des y = 1 : {ligne['moitie_signales']} signalés ; les trois quarts : "
          f"{ligne['trois_quarts_signales']}")
    print("Spearman validation/test :", spearman.round(3).to_dict())
    print(f"Tableaux et figures : {sortie}")


if __name__ == "__main__":
    main()
