"""Figures des slides, en grand format.

Lancement, depuis la racine du dépôt :
    python slides/figures.py

Lit seulement des tableaux de resultats/ et rapport/figures/decrochages_par_taille.csv. N'entraîne aucun modèle.
Produit : slides/figures/*.pdf.
"""

from pathlib import Path

import matplotlib
matplotlib.use("pdf")
import matplotlib.pyplot as plt
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
RESULTATS = RACINE / "resultats"
SORTIE = Path(__file__).resolve().parent / "figures"
BLEU, ORANGE, GRIS, VERT, FOND = "#2a78d6", "#eb6834", "#8a8982", "#1f8a5b", "#ececea"
ENCRE = "#2b2b28"
LARGEUR = 5.7  # largeur utile d'une slide de 16 cm, en pouces

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 9.5, "axes.labelsize": 9,
    "xtick.labelsize": 9, "ytick.labelsize": 9, "legend.fontsize": 9, "axes.spines.top": False,
    "axes.spines.right": False, "axes.edgecolor": "#b5b4ae", "xtick.color": ENCRE, "ytick.color": ENCRE,
    "text.color": ENCRE, "pdf.fonttype": 42,
})


def virgule(x, decimales=3, signe=False):
    return f"{x:{'+' if signe else ''}.{decimales}f}".replace(".", ",").replace("-", "−")


def enregistrer(fig, nom):
    fig.savefig(SORTIE / nom, bbox_inches="tight", pad_inches=0.02, metadata={"CreationDate": None})
    plt.close(fig)


def profils():
    taille = pd.read_csv(RACINE / "rapport/figures/decrochages_par_taille.csv")
    assert taille["lignes"].sum() == 11587 and taille["y1"].sum() == 607
    passe = pd.read_csv(RESULTATS / "02_preanalyse/tableaux/passe_quintiles.csv").query("quintile != 'ensemble'")
    fig, axes = plt.subplots(1, 2, figsize=(LARGEUR, 2.15), sharey=True)
    series = ((100 * taille["y1"] / taille["lignes"], "Selon la taille", ("plus\npetits", "plus\ngrands")),
              (passe["y1_pct"], "Selon l'évolution de l'année d'avant", ("forte\nbaisse", "forte\nhausse")))
    for ax, (valeurs, titre, (gauche, droite)) in zip(axes, series):
        barres = ax.bar(range(5), valeurs, color=[BLEU] + ["#a9c9ef"] * 4, width=0.66)
        ax.bar_label(barres, [virgule(v + 1e-9, 1) + " %" for v in valeurs], padding=2, fontsize=9)
        ax.set_xticks(range(5), [gauche, "", "", "", droite])
        ax.set(ylim=(0, 14.5), title=titre)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.tick_params(length=0)
    fig.tight_layout(w_pad=2)
    enregistrer(fig, "profils.pdf")


def decoupage():
    annees = list(range(2013, 2025))
    entrainement = [2013, 2014, 2015, 2016, 2017, 2018, 2021, 2022]
    etapes = [(f"pli {k}", entrainement[:k], [entrainement[k]], ORANGE) for k in range(3, 8)]
    etapes.append(("test", entrainement, [2023, 2024], VERT))
    fig, ax = plt.subplots(figsize=(LARGEUR, 1.7))
    for rang, (_, apprises, evaluees, couleur) in enumerate(etapes):
        for x, annee in enumerate(annees):
            teinte = BLEU if annee in apprises else couleur if annee in evaluees else FOND
            ax.barh(rang, 0.94, left=x - 0.47, height=0.78, color=teinte)
    ax.set_yticks(range(6), [e[0] for e in etapes])
    ax.set_xticks(range(12), [f"{a}\nCovid" if a in (2019, 2020) else str(a) for a in annees], fontsize=8)
    ax.invert_yaxis()
    ax.tick_params(length=0)
    ax.spines[:].set_visible(False)
    ax.set_xlim(-0.5, 11.5)
    poignees = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLEU, ORANGE, VERT)]
    ax.legend(poignees, ["apprentissage", "validation", "test"], ncol=3, frameon=False, loc="lower center",
              bbox_to_anchor=(0.5, 0.98), handlelength=1.1, handleheight=0.9)
    enregistrer(fig, "decoupage.pdf")


def resultat():
    """PR-AUC au test des trois méthodes, et écarts avec leur intervalle à 95 %."""
    s = pd.read_csv(RESULTATS / "06_test/tableaux/scores_test.csv").astype({"annee": str})
    s = s[(s["population"] == "toutes") & s["annee"].isin(["2023", "2024"])].groupby("id")["pr_auc"].mean()
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(LARGEUR, 2.0), width_ratios=(1, 1))
    noms, cles = ["modèle final", "taille seule", "hasard"], ["E069", "E002", "E001"]
    barres = ax.barh(noms, [s[c] for c in cles], color=[BLEU, ORANGE, GRIS], height=0.62)
    ax.bar_label(barres, [virgule(s[c]) for c in cles], padding=3, fontsize=10.5, fontweight="bold")
    ax.invert_yaxis()
    ax.set(xlim=(0, 0.215), title="PR-AUC au test")
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(length=0)
    ecarts = [("contre\nle hasard", 0.122, 0.088, 0.184, GRIS), ("contre\nla taille", 0.024, -0.011, 0.069, ORANGE)]
    assert abs(s["E069"] - s["E001"] - 0.122) < 6e-4 and abs(s["E069"] - s["E002"] - 0.024) < 6e-4
    blanc = {"facecolor": "white", "edgecolor": "none", "pad": 1}
    for y, (_, e, bas, haut, couleur) in enumerate(ecarts):
        bx.plot([bas, haut], [y, y], color=couleur, linewidth=3, solid_capstyle="round")
        bx.plot(e, y, "o", color=couleur, markersize=8)
        bx.text(e, y - 0.2, virgule(e, signe=True), ha="center", va="bottom", bbox=blanc, zorder=3, fontsize=10.5, fontweight="bold")
        bx.text((bas + haut) / 2, y + 0.33, f"[{virgule(bas)} ; {virgule(haut)}]", ha="center", bbox=blanc, zorder=3, fontsize=8.5)
    bx.axvline(0, color=ENCRE, linewidth=1, linestyle="--", zorder=0)
    bx.set_yticks([0, 1], [e[0] for e in ecarts])
    bx.set(ylim=(1.55, -0.55), xlim=(-0.05, 0.2), title="Écart et intervalle à 95 %")
    bx.set_xticks([0], ["0"])
    bx.spines["left"].set_visible(False)
    bx.tick_params(length=0)
    fig.tight_layout(w_pad=1.5)
    enregistrer(fig, "resultat.pdf")


def liste():
    """Décrochages trouvés par une liste de 10 %, et matrice de confusion du modèle final."""
    m = pd.read_csv(RESULTATS / "09_apres_test/tableaux/matrices_de_confusion.csv")
    m = m[m["annees"] == "2023-2024"].set_index("id")
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(LARGEUR, 2.1))
    noms, cles = ["modèle final", "taille seule", "hasard"], ["E069", "E002", "E001 (attendu)"]
    valeurs = [m.loc[c, "trouve"] for c in cles]
    ax.barh(noms, [143] * 3, color=FOND, height=0.62)
    ax.barh(noms, valeurs, color=[BLEU, ORANGE, GRIS], height=0.62)
    for y, (v, cle) in enumerate(zip(valeurs, cles)):
        ax.text(v + 4, y, ("≈ " if "attendu" in cle else "") + f"{v:.0f}", va="center", fontsize=10.5, fontweight="bold")
    ax.invert_yaxis()
    ax.set(xlim=(0, 143), title="Trouvés, sur 143 décrochages")
    ax.set_xticks([])
    ax.spines[["bottom", "left"]].set_visible(False)
    ax.tick_params(length=0)
    cases = ((0, 0, "trouve", "trouvés"), (1, 0, "rate", "ratés"),
             (0, 1, "fausse_alerte", "fausses alertes"), (1, 1, "stable_reconnu", "stables reconnus"))
    for x, y, colonne, texte in cases:
        bx.add_patch(plt.Rectangle((x, y), 0.97, 0.94, color="#dbe8f8" if x == y else "#f3f2ee"))
        bx.text(x + 0.485, y + 0.36, f"{m.loc['E069', colonne]:,.0f}".replace(",", " "), ha="center", va="center",
                fontsize=12, fontweight="bold")
        bx.text(x + 0.485, y + 0.72, texte, ha="center", va="center", fontsize=7.3)
    bx.set(xlim=(0, 2), ylim=(2, 0), title="Modèle final")
    bx.set_xticks([0.485, 1.485], ["signalé", "non signalé"])
    bx.set_yticks([0.47, 1.47], ["décroche", "stable"])
    bx.tick_params(length=0)
    bx.spines[:].set_visible(False)
    fig.tight_layout(w_pad=1.5)
    enregistrer(fig, "liste.pdf")


def definitions():
    v = pd.read_csv(RESULTATS / "09_apres_test/tableaux/variantes_lecture.csv").query("population == 'toutes'")
    assert len(v) == 15 and (v["E069"] > v["regle_naive"]).all()
    v = pd.concat([v[v["variante"] == "base"], v[v["variante"] != "base"].sort_values("E069", ascending=False)])
    noms = {
        "base": "définition retenue", "avec_restructurations": "restructurations gardées",
        "avec_hors_champ": "sites sans lit ni place", "sans_suite_non_confirmable": "sorties à confirmer retirées",
        "fermeture_non_sortie": "fermeture en cours d'année", "poids_1_3": "poids de la partielle : 1/3",
        "poids_1": "poids de la partielle : 1", "seuil_365": "taille minimale : 365",
        "reference_mediane": "référence : médiane", "ecart_10": "seuil : −10 points", "tukey": "seuil : Tukey",
        "compensation_80": "compensation 80 %", "sans_fusions": "sans la règle des fusions",
        "ancienne_regle": "règle du groupe", "sans_reprise": "sans la règle de reprise",
    }
    fig, ax = plt.subplots(figsize=(3.5, 2.6))
    y = range(15)
    ax.hlines(y, v["regle_naive"], v["E069"], color="#cfcdc6", linewidth=1.3, zorder=1)
    for colonne, couleur, nom, forme in (("hasard", GRIS, "hasard", "|"), ("regle_naive", ORANGE, "taille", "s"),
                                         ("E069", BLEU, "modèle", "o")):
        ax.scatter(v[colonne], y, color=couleur, s=19, marker=forme, label=nom, zorder=2)
    ax.set_yticks(y, [noms[x] for x in v["variante"]], fontsize=7)
    ax.get_yticklabels()[0].set_fontweight("bold")
    ax.axhline(0.5, color="#b5b4ae", linewidth=0.7)
    ax.set_ylim(14.6, -0.7)
    ax.set(xlim=(0, 0.25), xlabel="PR-AUC au test")
    ax.set_xticks([0, 0.1, 0.2], ["0", "0,1", "0,2"])
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.legend(ncol=3, frameon=False, loc="lower center", bbox_to_anchor=(0.3, 0.98), handletextpad=0.1,
              columnspacing=0.9, fontsize=8.5)
    fig.tight_layout(pad=0.1)
    enregistrer(fig, "definitions.pdf")


if __name__ == "__main__":
    SORTIE.mkdir(exist_ok=True)
    for dessiner in (profils, decoupage, resultat, liste, definitions):
        dessiner()
    print("5 figures écrites dans slides/figures/")
