"""Analyses faites après le test, pour information (docs/decisions.md, « Après le test, pour information :
analyses complémentaires »). Elles lisent les probabilités déjà enregistrées par scripts/12_test.py :
rien n'est appris, rien n'est réévalué, le choix du modèle ne change pas.

Fonctions pures (testées dans tests/unitaires/test_apres_test.py) :
  - groupes_d_erreur : trouvé, raté, fausse alerte ou stable reconnu, pour une liste de signalés ;
  - matrice_de_confusion : les quatre comptes d'une liste de signalés ;
  - ordre_de_risque : lignes rangées de la plus forte à la plus faible probabilité (ex aequo départagés
    par le FINESS, comme src.test_final.dans_les_plus_a_risque) ;
  - longueur_pour_trouver : nombre d'établissements à signaler pour trouver une part donnée des y = 1 ;
  - courbe_de_gain : part des y = 1 trouvés selon la part des établissements signalés ;
  - etapes_du_journal et comparer_journaux : la reprise depuis zéro (scripts/14_reprise_depuis_zero.py),
    expérience par expérience, face au journal du projet.
"""

import json

import numpy as np
import pandas as pd

GROUPES = ("trouve", "rate", "fausse_alerte", "stable_reconnu")


def groupes_d_erreur(y, signale):
    """Groupe de chaque ligne : y = 1 signalé (trouvé), y = 1 non signalé (raté), y = 0 signalé (fausse
    alerte), y = 0 non signalé (stable reconnu)."""
    y = np.asarray(y).astype(int)
    signale = np.asarray(signale).astype(bool)
    return pd.Series(np.select([signale & (y == 1), ~signale & (y == 1), signale & (y == 0)], GROUPES[:3],
                               GROUPES[3]))


def matrice_de_confusion(y, signale):
    """Les quatre comptes (dans l'ordre de GROUPES) et le nombre de signalés."""
    comptes = groupes_d_erreur(y, signale).value_counts()
    m = {g: int(comptes.get(g, 0)) for g in GROUPES}
    m["signales"] = m["trouve"] + m["fausse_alerte"]
    return m


def ordre_de_risque(lignes, colonne):
    """Lignes de la plus forte à la plus faible probabilité ; à égalité, par FINESS croissant."""
    ordre = np.lexsort((lignes["fi"].astype(str).to_numpy(), -lignes[colonne].to_numpy(dtype=float)))
    return lignes.iloc[ordre]


def longueur_pour_trouver(lignes, colonne, part):
    """Plus petit nombre k tel que les k lignes les plus à risque contiennent au moins
    ceil(part × nombre de y = 1) lignes y = 1 (toutes années ensemble)."""
    cible = int(np.ceil(part * lignes["y"].sum()))
    if cible == 0:
        return 0
    cumul = ordre_de_risque(lignes, colonne)["y"].to_numpy().cumsum()
    return int(np.argmax(cumul >= cible)) + 1


def courbe_de_gain(lignes, colonne):
    """Pour chaque k de 1 à n : part des lignes signalées (k / n) et part des y = 1 trouvés."""
    y = ordre_de_risque(lignes, colonne)["y"].to_numpy()
    n, positifs = len(y), y.sum()
    k = np.arange(1, n + 1)
    return pd.DataFrame({"k": k, "part_signalee": k / n, "part_trouvee": y.cumsum() / positifs})


CLE_ETAPE = ["modele", "niveau", "passe", "platt"]
MESURES = ["pr_auc_5_plis", "roc_auc_5_plis", "brier_5_plis"]


def etapes_du_journal(journal, remplacees=None):
    """Expériences de modèles d'un journal (sans les références E001 et E002), une par étape
    (modèle, niveau, passé, Platt), sans les expériences remplacées (choix_modele.remplacees)."""
    remplacees = set(remplacees or {})
    j = journal[~journal["modele"].isin(["hasard", "regle_naive"]) & ~journal["id"].isin(remplacees)].copy()
    reglages = j["reglages"].map(json.loads)
    j["niveau"] = reglages.map(lambda r: r["niveau"])
    j["passe"] = reglages.map(lambda r: bool(r.get("passe", False)))
    j["platt"] = reglages.map(lambda r: bool(r.get("platt", False)))
    if j.duplicated(CLE_ETAPE).any():
        raise ValueError("Deux expériences en vigueur pour la même étape : vérifier choix_modele.remplacees.")
    return j[["id", *CLE_ETAPE, *MESURES]]


def comparer_journaux(projet, reprise):
    """Une ligne par étape de la reprise ou du projet (sorties de etapes_du_journal) : identifiants des deux
    côtés, mesures sur les 5 plis, et statut « identique », « différente », « nouvelle » (absente du projet)
    ou « absente de la reprise »."""
    c = reprise.merge(projet, on=CLE_ETAPE, how="outer", suffixes=("_reprise", "_projet"), indicator=True)
    egales = np.logical_and.reduce([np.isclose(c[f"{m}_reprise"], c[f"{m}_projet"]) for m in MESURES])
    c["statut"] = np.select([c["_merge"] == "left_only", c["_merge"] == "right_only", egales],
                            ["nouvelle", "absente de la reprise", "identique"], "différente")
    return c.drop(columns="_merge").sort_values(["niveau", "passe", "platt", "modele"]).reset_index(drop=True)
