"""Étape 10 : les 19 modèles, au niveau 1 (réglages fixes) puis au niveau 2 (grille imbriquée).

Lancement, depuis la racine du dépôt (après scripts/08_references.py) :
    python scripts/10_modeles.py --modele lda --niveau 1
    python scripts/10_modeles.py --famille parametriques --niveau 2
    python scripts/10_modeles.py --modele tous --niveau 1
    python scripts/10_modeles.py --modele lasso --niveau 1 --passe
    python scripts/10_modeles.py --modele lda_retrecissement --niveau 1 --passe --platt
    python scripts/10_modeles.py --tableau          (refaire le tableau sans lancer de modèle)
Modèles, préparations et grilles : src/modeles.py (plan validé le 20/11/2026).
Sans --passe, les 4 variables du passé (src.variables.VARIABLES_DU_PASSE) sont retirées avant
d'apprendre : le modèle voit les mêmes variables qu'avant leur ajout à la table. Avec --passe, il les
utilise ; « passe » est noté dans les réglages du journal et dans le libellé du tableau. Avec --platt,
les probabilités sont calibrées (src.modeles.apprendre_platt, sur l'entraînement du pli seulement).
Une version par modèle : chaîne des duels niveau 2, passé, Platt (src.evaluation.chaine_des_duels),
puis le Brier doit battre le hasard (src.evaluation.condition_brier).

Pour chaque modèle (validation croisée par année, entraînement seulement, test jamais lu) :
  - une expérience dans le journal (E003, E004…) : scores de validation et d'entraînement pli par
    pli, réglages choisis et paramètres appris (parametres/<id>.json) ; une expérience déjà faite
    avec le même code commité, la même table et le même choix du passé n'est pas recalculée ;
  - le diagnostic du sur-apprentissage, sur la moyenne des plis d'au moins 3 années d'entraînement
    (decoupage.annees_min_choix_modele) : PR-AUC moyenne d'entraînement, de validation, et leur écart,
    à côté du hasard (E001) et de la règle naïve (E002), avec bat_la_regle_naive ;
  - la courbe d'apprentissage : entraînement et validation le long des 7 plis ;
  - niveau 2 : la courbe de complexité, entraînement et validation internes pour chaque réglage de
    la grille, dans le dernier pli (le plus grand entraînement), avec le réglage retenu.
Produit, dans resultats/06_modeles/ (ou --sortie) :
  - journal_experiences.csv, scores_par_pli.csv, parametres/<id>.json ;
  - tableaux/diagnostic_modeles.csv : une ligne par expérience, relu dans le journal : libellé (modèle,
    famille, niveau, réglages), entraînement, validation, écart, écart-type d'un pli à l'autre, plis
    gagnés contre la règle naïve, candidat (bat la règle naïve avec un code commité, et n'a pas été refaite :
    remplacee_par, choix_modele.remplacees), très proche du
    meilleur, modèle final (choix_modele dans config.yaml : règle d'un écart-type, puis le plus simple,
    puis le meilleur Brier) ; seuls les candidats seront réappris, sauvegardés et passés au test ;
  - figures/apprentissage_<id>.png, figures/complexite_<id>.png.
"""

import argparse
import datetime
import json
import sys
import time
import warnings
from collections import Counter
from pathlib import Path

# Affichage en UTF-8 : sinon les accents sont abîmés dans le terminal de Git Bash.
sys.stdout.reconfigure(encoding="utf-8")

# La racine du dépôt passe en premier dans le chemin de Python (imports « from src... »).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.config import charger_config, chemin_donnees, racine_projet  # noqa: E402
from src.decoupage import plis_par_annee  # noqa: E402
from src.evaluation import (FICHIER_JOURNAL, FICHIER_SCORES, ajouter_au_journal, bat_la_regle_naive,  # noqa: E402
                            appliquer_remplacements, chaine_des_duels, choisir_modele_final, condition_brier,
                            empreinte, evaluer_par_pli, resumer, version_du_code)
from src.modeles import ajouter_annee_avant, catalogue, construire, fabrique_predire  # noqa: E402
from src.variables import VARIABLES_DU_PASSE  # noqa: E402

FAMILLES = {
    "base": ["regression_lineaire", "logistique"],
    "parametriques": ["lda", "lda_retrecissement", "qda", "bayes_naif"],
    "locaux": ["knn", "parzen", "acp_knn", "acp_parzen"],
    "regularises": ["ridge", "lasso", "elasticnet", "acp_logistique"],
    "arbres": ["cart", "bagging", "foret", "adaboost", "gradient_boosting"],
}
BLEU, ORANGE, GRIS, GRILLE = "#2a78d6", "#eb6834", "#6b6a64", "#e6e5e0"


def prochain_id(journal):
    """E003, E004… : un numéro de plus que le plus grand déjà pris (jamais réutilisé)."""
    numeros = [int(i[1:]) for i in journal["id"]] if len(journal) else [0]
    return f"E{max(numeros) + 1:03d}"


def deja_fait(journal, modele, niveau, commit, modifie, empreinte_table, passe=False, platt=False):
    """Même modèle, même niveau, même choix du passé et de Platt, même code commité, même table :
    on ne recalcule pas."""
    if modifie or not len(journal):
        return None
    j = journal[(journal["modele"] == modele) & (journal["commit"] == commit)
                & (journal["empreinte_table"] == empreinte_table)
                & (journal["code_modifie_non_commite"].astype(str) == "False")]
    j = j[j["reglages"].map(lambda r: (json.loads(r).get("niveau"), json.loads(r).get("passe", False),
                                       json.loads(r).get("platt", False))) == (niveau, passe, platt)]
    return j["id"].iloc[0] if len(j) else None


def reglages_niveau_1(nom, graine):
    """Réglages du modèle au niveau 1 (ceux que la grille du niveau 2 peut changer)."""
    pipe, grille = construire(nom, graine), catalogue(graine)[nom][2]
    p = pipe.get_params()
    return {k: (str(p[k]) if not isinstance(p[k], (int, float, str, type(None))) else p[k]) for k in grille}


def resume_avertissements(avertissements):
    compte = Counter(str(a.message).split("\n")[0][:90] for a in avertissements)
    return " ; ".join(f"{n} x {m}" for m, n in compte.most_common(3))


def diagnostic(id_, scores, references, annees_min, plis_gagnes_min):
    """PR-AUC moyenne d'entraînement et de validation sur les plis comptés, écart, repères."""
    s = scores[scores["id"] == id_]
    val, entr = s[s["population"] == "toutes"], s[s["population"] == "toutes_entrainement"]
    comptes = val["annees_entrainement"] >= annees_min
    ligne = {"id": id_, "plis_comptes": int(comptes.sum()),
             "pr_auc_entrainement": entr.loc[entr["annees_entrainement"] >= annees_min, "pr_auc"].mean(),
             "pr_auc_validation": val.loc[comptes, "pr_auc"].mean()}
    ligne["ecart_entrainement_validation"] = ligne["pr_auc_entrainement"] - ligne["pr_auc_validation"]
    for ref in ("E001", "E002"):
        r = references[(references["id"] == ref) & (references["population"] == "toutes")]
        ligne[f"pr_auc_validation_{ref}"] = r.loc[r["annees_entrainement"] >= annees_min, "pr_auc"].mean()
    naive = references[references["id"] == "E002"]
    bat = bat_la_regle_naive(s, naive, annees_min, plis_gagnes_min)
    ligne.update({"ecart_type_plis": val.loc[comptes, "pr_auc"].std(ddof=1),
                  "ecart_moyen_regle_naive_7_plis": bat["ecart_moyen_tous_plis"],
                  "plis_gagnes_contre_regle_naive": bat["plis_gagnes"], "bat_regle_naive": bat["retenu"]})
    ligne["roc_auc_validation"] = val.loc[comptes, "roc_auc"].mean()
    ligne["brier_validation"] = val.loc[comptes, "brier"].mean()
    return ligne


def figure_apprentissage(id_, nom, scores, references, dossier):
    s = scores[scores["id"] == id_]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    for population, couleur, libelle in (("toutes_entrainement", ORANGE, "entraînement"),
                                         ("toutes", BLEU, "validation")):
        d = s[s["population"] == population]
        ax.plot(d["annees_entrainement"], d["pr_auc"], marker="o", markersize=5, linewidth=2, color=couleur,
                label=libelle)
    for ref, style, libelle in (("E002", "--", "règle naïve (validation)"), ("E001", ":", "hasard (validation)")):
        r = references[(references["id"] == ref) & (references["population"] == "toutes")]
        ax.plot(r["annees_entrainement"], r["pr_auc"], linestyle=style, color=GRIS, linewidth=1.5, label=libelle)
    ax.set_xlabel("années d'entraînement (un point par pli)", color=GRIS)
    ax.set_ylabel("PR-AUC", color=GRIS)
    ax.set_ylim(0, None)
    ax.grid(axis="y", color=GRILLE)
    ax.set_axisbelow(True)
    for cote in ("top", "right"):
        ax.spines[cote].set_visible(False)
    ax.legend(frameon=False, fontsize=8)
    ax.set_title(f"{id_} · {nom} : courbe d'apprentissage", fontsize=10)
    fig.tight_layout()
    fig.savefig(dossier / f"apprentissage_{id_}.png", dpi=120)
    plt.close(fig)


# Réglage qui porte la complexité (abscisse de la courbe), et sens dans lequel le modèle se complique.
AXE_COMPLEXITE = {
    "lda_retrecissement": ("shrinkage", "plus simple →"), "qda": ("reg_param", "plus simple →"),
    "bayes_naif": ("var_smoothing", "plus simple →"), "knn": ("n_neighbors", "plus simple →"),
    "parzen": ("largeur", "plus simple →"), "acp_knn": ("n_neighbors", "plus simple →"),
    "acp_parzen": ("largeur", "plus simple →"),
    "ridge": ("C", "plus complexe →"), "lasso": ("C", "plus complexe →"), "elasticnet": ("C", "plus complexe →"),
    "acp_logistique": ("n_components", "plus complexe →"), "cart": ("ccp_alpha", "plus simple →"),
    "bagging": ("max_samples", "plus complexe →"), "foret": ("min_samples_leaf", "plus simple →"),
    "adaboost": ("learning_rate", "plus complexe →"), "gradient_boosting": ("learning_rate", "plus complexe →"),
}


def figure_complexite(id_, nom, parametres, dossier):
    """Dernier pli (le plus grand entraînement) : entraînement et validation internes le long du réglage
    de complexité ; un panneau par valeur des autres réglages ; le réglage retenu est marqué."""
    dernier = parametres[-1]
    essais = dernier.get("essais_internes")
    if not essais or len(essais) < 2 or nom not in AXE_COMPLEXITE:
        return
    axe, sens = AXE_COMPLEXITE[nom]
    lignes = pd.DataFrame([{**{k.split("__")[-1]: str(v) for k, v in e["reglages"].items()},
                            "entr": e["pr_auc_entrainement_interne"], "val": e["pr_auc_interne"],
                            "retenu": e["reglages"] == dernier["reglages_choisis"]} for e in essais])
    autres = [c for c in lignes.columns if c not in (axe, "entr", "val", "retenu")]
    groupes = list(lignes.groupby(autres, sort=False)) if autres else [((), lignes)]
    n = len(groupes)
    colonnes = min(n, 4)
    rangs = int(np.ceil(n / colonnes))
    fig, axes = plt.subplots(rangs, colonnes, figsize=(3.6 * colonnes + 0.6, 3.1 * rangs + 0.9), squeeze=False,
                             sharey=True)
    haut = max(lignes["entr"].max(), lignes["val"].max()) * 1.12
    for k, (cle, g) in enumerate(groupes):
        ax = axes[k // colonnes][k % colonnes]
        x = np.arange(len(g))
        ax.plot(x, g["entr"], marker="o", markersize=4, linewidth=1.8, color=ORANGE, label="entraînement interne")
        ax.plot(x, g["val"], marker="o", markersize=4, linewidth=1.8, color=BLEU, label="validation interne")
        for i in np.flatnonzero(g["retenu"].to_numpy()):
            ax.axvline(i, color=GRIS, linestyle="--", linewidth=1)
            ax.text(i, haut * 0.97, " retenu", fontsize=8, color=GRIS, va="top")
        ax.set_xticks(x)
        ax.set_xticklabels(g[axe], rotation=45, ha="right", fontsize=7)
        ax.set_xlabel(f"{axe}  ({sens})", fontsize=8, color=GRIS)
        cle = cle if isinstance(cle, tuple) else (cle,)
        ax.set_title(", ".join(f"{a}={v}" for a, v in zip(autres, cle)) or nom, fontsize=8)
        ax.set_ylim(0, haut)
        ax.grid(axis="y", color=GRILLE)
        ax.set_axisbelow(True)
        for cote in ("top", "right"):
            ax.spines[cote].set_visible(False)
    for k in range(n, rangs * colonnes):
        axes[k // colonnes][k % colonnes].set_visible(False)
    axes[0][0].set_ylabel("PR-AUC", color=GRIS)
    axes[0][0].legend(frameon=False, fontsize=7, loc="lower left")
    fig.suptitle(f"{id_} · {nom} : courbe de complexité (pli de {dernier['annee_validee']}, "
                 f"{essais[0]['plis_internes']} plis internes)", fontsize=10)
    fig.tight_layout()
    fig.savefig(dossier / f"complexite_{id_}.png", dpi=120)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    choix = parser.add_mutually_exclusive_group(required=True)
    choix.add_argument("--modele", help="nom d'un modèle de src/modeles.py, ou « tous »")
    choix.add_argument("--famille", choices=list(FAMILLES))
    choix.add_argument("--tableau", action="store_true", help="refaire seulement le tableau, sans lancer de modèle")
    parser.add_argument("--niveau", type=int, choices=[1, 2])
    parser.add_argument("--passe", action="store_true", help="utiliser les 4 variables du passé")
    parser.add_argument("--platt", action="store_true", help="calibrer les probabilités (Platt)")
    parser.add_argument("--sortie", help="dossier des résultats (défaut : resultats/06_modeles)")
    args = parser.parse_args()
    if not args.tableau and args.niveau is None:
        parser.error("--niveau est obligatoire pour lancer un modèle")

    config = charger_config()
    racine, graine = racine_projet(), config["projet"]["graine"]
    d = config["decoupage"]
    noms = ([] if args.tableau else FAMILLES[args.famille] if args.famille
            else list(catalogue(graine)) if args.modele == "tous" else [args.modele])
    inconnus = [n for n in noms if n not in catalogue(graine)]
    if inconnus:
        sys.exit(f"Modèle inconnu : {inconnus} ; modèles : {list(catalogue(graine))}")

    chemin_table = chemin_donnees(config, "dossier_preparees") / "modelisation_mco.parquet"
    table = pd.read_parquet(chemin_table)
    panel = pd.read_parquet(chemin_donnees(config, "dossier_preparees") / "panel_mco.parquet")
    manque = [c for c in VARIABLES_DU_PASSE if c not in table]
    if args.passe and manque:
        sys.exit(f"Variables du passé absentes de la table : {manque} (relancer scripts/05_table_modelisation.py)")
    if not args.passe:
        table = table.drop(columns=[c for c in VARIABLES_DU_PASSE if c in table])
    entrainement = table[table["partie"] == "entrainement"].sort_values(["t", "fi"]).reset_index(drop=True)
    entrainement = ajouter_annee_avant(entrainement, panel)
    plis = plis_par_annee(entrainement["t"].to_numpy(), d["annees_min_entrainement"])
    dossier = Path(args.sortie) if args.sortie else racine / "resultats" / "06_modeles"
    tableaux, figures = dossier / "tableaux", dossier / "figures"
    tableaux.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    commit, modifie = version_du_code(racine)
    signature = empreinte(chemin_table)
    print(f"Entraînement : {len(entrainement)} lignes, {len(plis)} plis ; niveau {args.niveau}"
          f"{' ; avec les variables du passé' if args.passe else ''}{' ; calibration de Platt' if args.platt else ''}"
          f" ; code {commit}"
          f"{' (modifié, non commité : essai, ne compte pas pour le choix)' if modifie else ''}")

    def lire(fichier):
        return pd.read_csv(dossier / fichier, dtype={"id": str}) if (dossier / fichier).exists() else pd.DataFrame()

    journal_officiel = racine / "resultats" / "06_modeles"
    references = pd.read_csv(journal_officiel / FICHIER_SCORES)
    references = references[references["id"].isin(["E001", "E002"])]

    for nom in noms:
        journal = lire(FICHIER_JOURNAL)
        fait = deja_fait(journal, nom, args.niveau, commit, modifie, signature, args.passe, args.platt)
        if fait:
            print(f"{nom} (niveau {args.niveau}{', passé' if args.passe else ''}{', Platt' if args.platt else ''}) :"
                  f" déjà fait ({fait}),"
                  f" ni recalculé ni remplacé")
            continue
        id_ = prochain_id(pd.concat([journal, pd.read_csv(journal_officiel / FICHIER_JOURNAL, dtype={"id": str})]))
        debut = time.time()
        with warnings.catch_warnings(record=True) as avertissements:
            warnings.simplefilter("always")
            predire = fabrique_predire(nom, args.niveau, graine, d["annees_min_choix_modele"], platt=args.platt)
            scores, parametres = evaluer_par_pli(entrainement, plis, predire, entrainement_aussi=True)
        duree = time.time() - debut
        preparation = catalogue(graine)[nom][0]
        experience = {"id": id_, "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "commit": commit,
                      "code_modifie_non_commite": modifie, "empreinte_table": signature, "modele": nom,
                      "reglages": json.dumps({"niveau": args.niveau, **({"passe": True} if args.passe else {}),
                                              **({"platt": True} if args.platt else {}),
                                              **reglages_niveau_1(nom, graine)}, default=str),
                      "preparation": preparation, "graine": graine,
                      **{k: round(v, 4) for k, v in resumer(scores, d["annees_min_choix_modele"]).items()},
                      "commentaire": f"niveau {args.niveau} ; {duree:.0f} s"
                                     + (f" ; avertissements : {resume_avertissements(avertissements)}"
                                        if avertissements else "")}
        ajouter_au_journal(dossier, experience, scores.round(4), json.loads(json.dumps(parametres, default=str)))
        tous_scores = lire(FICHIER_SCORES)
        figure_apprentissage(id_, nom, tous_scores, references, figures)
        if args.niveau == 2:
            figure_complexite(id_, nom, json.loads(json.dumps(parametres, default=str)), figures)
        diag = diagnostic(id_, tous_scores, references, d["annees_min_choix_modele"], d["plis_gagnes_min"])
        print(f"{id_} {nom} (niveau {args.niveau}, {duree:.0f} s) : PR-AUC entraînement "
              f"{diag['pr_auc_entrainement']:.3f}, validation {diag['pr_auc_validation']:.3f} "
              f"(écart {diag['ecart_entrainement_validation']:.3f}) ; règle naïve {diag['pr_auc_validation_E002']:.3f}"
              f" ; plis gagnés {diag['plis_gagnes_contre_regle_naive']}/{diag['plis_comptes']} ;"
              f" bat la règle naïve : {diag['bat_regle_naive']}")

    # Tableau de tous les modèles, relu dans le journal, et choix du modèle final (validation seulement)
    journal, tous_scores = lire(FICHIER_JOURNAL), lire(FICHIER_SCORES)
    modeles = journal[~journal["id"].isin(["E001", "E002"])]
    if len(modeles):
        famille = {m: f for f, ms in FAMILLES.items() for m in ms}
        lignes = []
        for _, x in modeles.iterrows():
            reglages = json.loads(x["reglages"])
            niveau = reglages.pop("niveau")
            passe = bool(reglages.pop("passe", False))
            platt = bool(reglages.pop("platt", False))
            if niveau == 2:
                choisis = json.loads((dossier / "parametres" / f"{x['id']}.json").read_text(encoding="utf-8"))
                reglages = {"choisis dans le dernier pli": choisis[-1].get("reglages_choisis")}
            modifie = str(x["code_modifie_non_commite"]) == "True"
            diag = diagnostic(x["id"], tous_scores, references, d["annees_min_choix_modele"], d["plis_gagnes_min"])
            lignes.append({"id": x["id"], "modele": x["modele"], "famille": famille.get(x["modele"]), "niveau": niveau,
                           "passe": passe, "platt": platt,
                           "libelle": f"{x['modele']} · niveau {niveau}{' · avec passé' if passe else ''}"
                                      f"{' · Platt' if platt else ''} · "
                                      f"{json.dumps(reglages, ensure_ascii=False) if reglages else 'réglages par défaut'}",
                           "commit": x["commit"], "code_modifie_non_commite": modifie, **diag,
                           "candidat": bool(diag["bat_regle_naive"] and not modifie)})
        tableau = appliquer_remplacements(pd.DataFrame(lignes), config["choix_modele"]["remplacees"])
        tableau = chaine_des_duels(tableau, tous_scores, d["annees_min_choix_modele"], d["plis_gagnes_min"])
        tableau = condition_brier(tableau, tous_scores, d["annees_min_choix_modele"], d["plis_gagnes_min"])
        tableau, final = choisir_modele_final(tableau, tous_scores, d["annees_min_choix_modele"],
                                              config["choix_modele"]["ecart_types_proche"],
                                              config["choix_modele"]["simplicite"])
        tableau.round(4).to_csv(tableaux / "diagnostic_modeles.csv", index=False)
        print(f"\nTableau de tous les modèles : {tableaux / 'diagnostic_modeles.csv'} ; figures : {figures}")
        manques = tableau[tableau["etape_manquante"].notna()]
        for _, x in manques.iterrows():
            print(f"Étape manquante, {x['modele']} (bout de chaîne {x['id']}) : {x['etape_manquante']}")
        print(f"Candidats (bout de chaîne, battent la règle naïve et le hasard au Brier, code commité) : "
              f"{int(tableau['candidat'].sum())} sur {len(tableau)}"
              f" ; modèle final provisoire : {final or 'aucun'} (le choix se fige quand tous les modèles sont faits)")


if __name__ == "__main__":
    main()
