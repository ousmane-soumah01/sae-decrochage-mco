"""Figures du rapport, en petit format.

Lancement, depuis la racine du dépôt :
    python rapport/figures.py

Lit seulement les tableaux de resultats/ et deux petits tableaux agrégés de rapport/figures/ :
courbes_precision_rappel.csv (points des courbes) et decrochages_par_taille.csv. Ces deux tableaux sont
d'abord recalculés si leurs fichiers sources sont présents dans donnees/preparees. N'entraîne aucun modèle.
Produit : rapport/figures/*.pdf.
"""

from pathlib import Path

import matplotlib
matplotlib.use("pdf")
import matplotlib.pyplot as plt
import pandas as pd
from sklearn.metrics import precision_recall_curve

RACINE = Path(__file__).resolve().parent.parent
RESULTATS = RACINE / "resultats"
SORTIE = Path(__file__).resolve().parent / "figures"
PREDICTIONS = RACINE / "donnees" / "preparees" / "predictions_test.parquet"
POINTS = SORTIE / "courbes_precision_rappel.csv"
MODELISATION = RACINE / "donnees" / "preparees" / "modelisation_mco.parquet"
TAILLES = SORTIE / "decrochages_par_taille.csv"
BLEU, ORANGE, GRIS, VERT, FOND = "#2a78d6", "#eb6834", "#6b6a64", "#1f8a5b", "#ececea"
LARGEUR = 6.69  # largeur du texte, en pouces

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8,
    "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "legend.fontsize": 7.5, "axes.spines.top": False,
    "axes.spines.right": False, "axes.edgecolor": "#b5b4ae", "xtick.color": "#3c3c39",
    "ytick.color": "#3c3c39", "pdf.fonttype": 42,
})


def virgule(x, decimales=3):
    return f"{x:.{decimales}f}".replace(".", ",").replace("-", "−")


def enregistrer(fig, nom):
    fig.savefig(SORTIE / nom, bbox_inches="tight", pad_inches=0.02, metadata={"CreationDate": None})
    plt.close(fig)


def decoupage():
    annees = list(range(2013, 2025))
    entrainement = [2013, 2014, 2015, 2016, 2017, 2018, 2021, 2022]
    etapes = [(f"pli {k}", entrainement[:k], [entrainement[k]], ORANGE, 1 if k >= 3 else 0.35) for k in range(1, 8)]
    etapes.append(("test", entrainement, [2023, 2024], VERT, 1))
    fig, ax = plt.subplots(figsize=(LARGEUR, 1.75))
    for rang, (_, apprises, evaluees, couleur, force) in enumerate(etapes):
        for x, annee in enumerate(annees):
            teinte = BLEU if annee in apprises else couleur if annee in evaluees else FOND
            ax.barh(rang, 0.94, left=x - 0.47, height=0.78, color=teinte, alpha=1 if teinte == FOND else force)
    ax.set_yticks(range(8), [e[0] for e in etapes])
    ax.set_xticks(range(12), [f"{a}\nCovid" if a in (2019, 2020) else str(a) for a in annees])
    ax.invert_yaxis()
    ax.tick_params(length=0)
    ax.spines[:].set_visible(False)
    ax.set_xlim(-0.5, 11.5)
    poignees = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLEU, ORANGE, VERT, FOND)]
    ax.legend(poignees, ["apprentissage", "validation", "test", "année non utilisée"], ncol=4, frameon=False,
              loc="lower center", bbox_to_anchor=(0.5, 0.98), handlelength=1.1, handleheight=0.9)
    enregistrer(fig, "decoupage.pdf")


def profils():
    """Part de décrochages par cinquième de taille et par cinquième d'évolution passée, à l'entraînement."""
    if MODELISATION.exists():
        d = pd.read_parquet(MODELISATION)
        d = d[d["t"].isin([2013, 2014, 2015, 2016, 2017, 2018, 2021, 2022])]
        cinquieme = pd.qcut(d["activite"], 5, labels=range(1, 6)).rename("cinquieme")
        taille = d.groupby(cinquieme, observed=True)["y"].agg(lignes="size", y1="sum").reset_index()
        taille.to_csv(TAILLES, index=False, lineterminator="\n")
    taille = pd.read_csv(TAILLES)
    assert taille["lignes"].sum() == 11587 and taille["y1"].sum() == 607
    passe = pd.read_csv(RESULTATS / "02_preanalyse/tableaux/passe_quintiles.csv").query("quintile != 'ensemble'")
    fig, axes = plt.subplots(1, 2, figsize=(LARGEUR, 1.75), sharey=True)
    series = ((100 * taille["y1"] / taille["lignes"], "Selon la taille", ("plus petits", "plus grands")),
              (passe["y1_pct"], "Selon l'évolution passée", ("forte baisse", "forte hausse")))
    for ax, (valeurs, titre, (gauche, droite)) in zip(axes, series):
        barres = ax.bar(range(5), valeurs, color=BLEU, width=0.62)
        ax.bar_label(barres, [virgule(v + 1e-9, 1) + " %" for v in valeurs], padding=2, fontsize=7.5)
        ax.set_xticks(range(5), [f"1\n{gauche}", "2", "3", "4", f"5\n{droite}"])
        ax.set(ylim=(0, 14.5), title=titre)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.tick_params(length=0)
    fig.tight_layout(w_pad=2)
    enregistrer(fig, "profils.pdf")


def annees():
    """PR-AUC année par année : 5 plis de validation, puis test."""
    v = pd.read_csv(RESULTATS / "06_modeles/scores_par_pli.csv")
    v = v[(v["population"] == "toutes") & (v["pli"] >= 3)]
    t = pd.read_csv(RESULTATS / "06_test/tableaux/scores_test.csv").astype({"annee": str})
    t = t[(t["population"] == "toutes") & t["annee"].isin(["2023", "2024"])]
    fig, ax = plt.subplots(figsize=(LARGEUR, 1.85))
    for modele, couleur, nom, style in (("E069", BLEU, "modèle final", "-"), ("E002", ORANGE, "taille seule", "-"),
                                        ("E001", GRIS, "hasard", "--")):
        valeurs = [*v[v["id"] == modele].sort_values("pli")["pr_auc"], *t[t["id"] == modele].sort_values("annee")["pr_auc"]]
        assert len(valeurs) == 7, (modele, valeurs)
        for tranche in (slice(0, 5), slice(5, 7)):
            ax.plot(range(7)[tranche], valeurs[tranche], color=couleur, linestyle=style, marker="o", markersize=3.5,
                    linewidth=1.4, label=nom if tranche.start == 0 else None)
        if modele != "E001":
            for x, y in enumerate(valeurs):
                ax.annotate(virgule(y), (x, y), xytext=(0, 5 if modele == "E069" else -10), textcoords="offset points",
                            ha="center", fontsize=7)
    ax.axvspan(4.5, 6.4, color="#e6f1ea", zorder=0)
    ax.text(5.45, 0.345, "test", ha="center", color=VERT, fontweight="bold")
    ax.text(2, 0.345, "validation", ha="center", color=GRIS, fontweight="bold")
    ax.set_xticks(range(7), ["2016", "2017", "2018", "2021", "2022", "2023", "2024"])
    ax.set(xlim=(-0.4, 6.4), ylim=(0, 0.385), ylabel="PR-AUC", xlabel="année évaluée")
    ax.yaxis.set_major_formatter(lambda y, _: virgule(y, 1))
    ax.grid(axis="y", color="#e9e8e4", linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(ncol=3, frameon=False, loc="lower center", bbox_to_anchor=(0.5, 0.97))
    enregistrer(fig, "annees.pdf")


def points_precision_rappel():
    p = pd.read_parquet(PREDICTIONS).query("partie == 'test'")
    morceaux = []
    for annee, lignes in p.groupby("t"):
        for modele in ("E069", "E002"):
            precision, rappel, _ = precision_recall_curve(lignes["y"], lignes[f"p_{modele}"])
            morceaux.append(pd.DataFrame({"annee": annee, "id": modele, "rappel": rappel.round(5),
                                          "precision": precision.round(5)}))
    pd.concat(morceaux).to_csv(POINTS, index=False, lineterminator="\n")


def precision_rappel():
    if PREDICTIONS.exists():
        points_precision_rappel()
    points = pd.read_csv(POINTS)
    scores = pd.read_csv(RESULTATS / "06_test/tableaux/scores_test.csv").astype({"annee": str})
    scores = scores[scores["population"] == "toutes"].set_index(["id", "annee"])["pr_auc"]
    fig, axes = plt.subplots(1, 2, figsize=(LARGEUR, 2.2), sharey=True)
    for ax, annee in zip(axes, (2023, 2024)):
        for modele, couleur, nom in (("E069", BLEU, "modèle final"), ("E002", ORANGE, "taille seule")):
            c = points.query("annee == @annee and id == @modele")
            # contrôle : l'aire des points doit redonner la PR-AUC publiée
            aire = -(c["rappel"].diff().iloc[1:].to_numpy() * c["precision"].iloc[:-1].to_numpy()).sum()
            assert abs(aire - scores[modele, str(annee)]) < 1e-3, (modele, annee, aire)
            ax.step(c["rappel"], c["precision"], where="post", color=couleur, linewidth=1.2,
                    label=f"{nom} : {virgule(scores[modele, str(annee)])}")
        hasard = scores["E001", str(annee)]
        ax.axhline(hasard, color=GRIS, linestyle="--", linewidth=1, label=f"hasard : {virgule(hasard)}")
        ax.set(xlim=(0, 1), ylim=(0, 0.6), xlabel="rappel (part des décrochages trouvés)", title=f"année {annee}")
        ax.grid(color="#e9e8e4", linewidth=0.6)
        ax.set_axisbelow(True)
        ax.xaxis.set_major_formatter(lambda v, _: virgule(v, 1))
        ax.yaxis.set_major_formatter(lambda v, _: virgule(v, 1))
        ax.legend(title="PR-AUC", frameon=False, loc="upper right")
    axes[0].set_ylabel("précision")
    fig.tight_layout(w_pad=1.5)
    enregistrer(fig, "precision_rappel.pdf")


def confusion():
    m = pd.read_csv(RESULTATS / "09_apres_test/tableaux/matrices_de_confusion.csv")
    m = m[m["annees"] == "2023-2024"].set_index("id")
    fig, axes = plt.subplots(1, 3, figsize=(LARGEUR, 1.5))
    noms = (("E069", "Modèle final"), ("E002", "Taille seule"), ("E001 (attendu)", "Hasard (valeurs attendues)"))
    cases = ((0, 0, "trouve", "trouvés"), (1, 0, "rate", "ratés"),
             (0, 1, "fausse_alerte", "fausses alertes"), (1, 1, "stable_reconnu", "stables reconnus"))
    for ax, (cle, titre) in zip(axes, noms):
        for x, y, colonne, texte in cases:
            ax.add_patch(plt.Rectangle((x, y), 0.97, 0.94, color="#dbe8f8" if x == y else "#f3f2ee"))
            valeur = f"{m.loc[cle, colonne]:,.0f}".replace(",", " ")
            ax.text(x + 0.485, y + 0.36, ("≈ " if "attendu" in cle else "") + valeur, ha="center", va="center",
                    fontsize=9, fontweight="bold" if cle == "E069" else "normal")
            ax.text(x + 0.485, y + 0.70, texte, ha="center", va="center", fontsize=6.8, color="#3c3c39")
        ax.set(xlim=(0, 2), ylim=(2, 0), title=titre)
        ax.set_xticks([0.485, 1.485], ["signalé", "non signalé"])
        ax.set_yticks([0.47, 1.47], ["décroche", "stable"] if ax is axes[0] else ["", ""])
        ax.tick_params(length=0)
        ax.spines[:].set_visible(False)
    fig.tight_layout(w_pad=1)
    enregistrer(fig, "confusion.pdf")


def coefficients():
    noms = {
        "log_activite": "taille (log de l'activité)", "vide_part_journees_chi": "part de chirurgie non définie",
        "duree_moyenne_sejour_mco": "durée moyenne de séjour", "part_partielle_mco": "part de la partielle",
        "ecart_passe_abs": "écart passé, valeur absolue", "jou_med": "journées de médecine",
        "jli_med": "journées-lits de médecine", "sejhc_mco": "séjours de complète",
        "ecart_capacites_passe": "écart passé des capacités", "lit_obs": "lits d'obstétrique",
    }
    c = pd.read_csv(RESULTATS / "08_interpretation/tableaux/coefficients_E069.csv")
    c = c.reindex(c["coefficient"].abs().sort_values(ascending=False).index).head(10)
    fig, ax = plt.subplots(figsize=(3.2, 1.95))
    ax.barh([noms[v] for v in c["variable"]], c["coefficient"], height=0.68,
            color=[ORANGE if v > 0 else BLEU for v in c["coefficient"]])
    ax.axvline(0, color=GRIS, linewidth=0.8)
    ax.invert_yaxis()
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.xaxis.set_major_formatter(lambda v, _: virgule(v, 1))
    ax.set_xticks([-1, -0.5, 0, 0.5])
    ax.set_xlabel("coefficient")
    fig.tight_layout(pad=0.1)
    enregistrer(fig, "coefficients.pdf")


def definitions():
    noms = {
        "base": "définition retenue", "avec_restructurations": "restructurations gardées",
        "avec_hors_champ": "sites sans lit ni place gardés", "sans_suite_non_confirmable": "sorties à confirmer retirées",
        "fermeture_non_sortie": "fermeture en cours d'année : baisse", "poids_1_3": "poids de la partielle : 1/3",
        "poids_1": "poids de la partielle : 1", "seuil_365": "taille minimale : 365",
        "reference_mediane": "référence : médiane", "ecart_10": "seuil : −10 points", "tukey": "seuil : borne de Tukey",
        "compensation_80": "restructuration : compensation 80 %", "sans_fusions": "restructuration : sans les fusions",
        "ancienne_regle": "restructuration : règle du groupe", "sans_reprise": "restructuration : sans reprise",
    }
    v = pd.read_csv(RESULTATS / "09_apres_test/tableaux/variantes_lecture.csv").query("population == 'toutes'")
    assert len(v) == 15 and v["variante"].isin(noms).all()
    fig, ax = plt.subplots(figsize=(3.75, 2.8))
    y = range(len(v))
    ax.hlines(y, v["regle_naive"], v["E069"], color="#cfcdc6", linewidth=1.2, zorder=1)
    for colonne, couleur, nom, forme in (("E069", BLEU, "modèle final", "o"), ("regle_naive", ORANGE, "taille seule", "s"),
                                         ("hasard", GRIS, "hasard", "|")):
        ax.scatter(v[colonne], y, color=couleur, s=15, marker=forme, label=nom, zorder=2)
    ax.set_yticks(y, [noms[x] for x in v["variante"]])
    ax.get_yticklabels()[0].set_fontweight("bold")
    ax.tick_params(axis="y", length=0, labelsize=7)
    ax.invert_yaxis()
    ax.set(xlim=(0, 0.25), xlabel="PR-AUC au test")
    ax.grid(axis="x", color="#e9e8e4", linewidth=0.6)
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False)
    ax.xaxis.set_major_formatter(lambda x, _: virgule(x, 2))
    ax.legend(ncol=3, frameon=False, loc="lower center", bbox_to_anchor=(0.1, 0.98), handletextpad=0.1,
              columnspacing=0.8)
    fig.tight_layout(pad=0.1)
    enregistrer(fig, "definitions.pdf")


if __name__ == "__main__":
    SORTIE.mkdir(exist_ok=True)
    for dessiner in (profils, decoupage, annees, precision_rappel, confusion, coefficients, definitions):
        dessiner()
    print("7 figures écrites dans rapport/figures/")
