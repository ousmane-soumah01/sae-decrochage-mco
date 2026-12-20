"""Cases vides : les incohérences réglées pour tous les modèles, les ratios selon le modèle.

Règles (docs/decisions.md, « Cases vides », validées les 14/11, 19/11 et 04/12/2026) :
  - la table de modélisation ne change pas ; les règles s'appliquent dans chaque pli ;
  - activité vide et capacité nulle -> 0 : journées et séjours de complète sans lit, venues sans
    place, séjours de 0 jour sans lit dans la discipline (activite_vide_a_zero) ;
  - capacité vide (lits, journées exploitables, places), site présent en t-1 avec cette capacité
    déclarée, 0 compris -> valeur au 31 décembre de t-1 (remplir_capacites_annee_avant) ;
    seule l'année passée est lue, jamais t+1 ;
  - toute autre quantité vide (incohérence) -> médiane des valeurs déclarées sur l'entraînement du
    pli, plus un indicateur « non déclaré » (MedianeEtIndicateurs), pour tous les modèles ; une case
    remplie par l'année d'avant n'est plus vide, son indicateur vaut 0 ;
  - ratio qui n'existe pas (dénominateur nul : une information, pas une incohérence) -> modèles à
    arbres : case vide gardée ; autres modèles : médiane + indicateur (preparer_cases_vides reçoit
    alors les ratios dans colonnes).
"""

import numpy as np
import pandas as pd

from src.variables import DISCIPLINES

# Capacités concernées par la règle de l'année d'avant.
CAPACITES = [f"{c}_{d}" for c in ("lit", "jli", "pla") for d in DISCIPLINES]
# Activité vide -> 0 quand la capacité correspondante est nulle (décision du 14/11).
ACTIVITE_ET_CAPACITE = [(f"{a}_{d}", f"{c}_{d}") for d in DISCIPLINES
                        for a, c in (("jou", "lit"), ("sejhc", "lit"), ("sejhp", "pla"))]


def activite_vide_a_zero(table):
    """Met à 0 l'activité vide dont la capacité est nulle ; renvoie (table, cases mises à 0 par colonne).

    Journées et séjours de complète vides avec 0 lit, venues vides avec 0 place (décision du 14/11) ;
    séjours de 0 jour vides sans lit dans la discipline, lit vide compté 0 (décision du 19/11).
    """
    table = table.copy()
    comptes = {}
    regles = ACTIVITE_ET_CAPACITE + [(f"sej0_{d}", f"lit_{d}") for d in DISCIPLINES]
    for activite, capacite in regles:
        cap = table[capacite].fillna(0) if activite.startswith("sej0") else table[capacite]
        a_zero = table[activite].isna() & (cap == 0)
        table.loc[a_zero, activite] = 0
        comptes[activite] = int(a_zero.sum())
    return table, comptes


def capacites_annee_avant(table, panel):
    """Capacités déclarées par le même site au 31 décembre de t-1, une ligne par ligne de table.

    table : colonnes fi et t ; panel : colonnes fi, an et les capacités. Vide si le site est
    absent du panel en t-1 ou si la case y est vide. Renvoie aussi « site_present_t_1 ».
    """
    avant = panel[["fi", "an"] + CAPACITES].copy()
    avant["t"] = avant["an"].astype(int) + 1
    avant = avant.drop(columns="an").assign(site_present_t_1=1)
    resultat = table[["fi", "t"]].merge(avant, on=["fi", "t"], how="left", validate="many_to_one")
    resultat.index = table.index
    resultat["site_present_t_1"] = resultat["site_present_t_1"].notna()
    return resultat[CAPACITES + ["site_present_t_1"]]


def remplir_capacites_annee_avant(table, annee_avant):
    """Capacité vide en t et déclarée en t-1 (0 compris) -> valeur de t-1.

    annee_avant : sortie de capacites_annee_avant, même index que table.
    Renvoie (table remplie, masque des cases remplies : une colonne par capacité).
    """
    table = table.copy()
    remplies = pd.DataFrame(False, index=table.index, columns=CAPACITES)
    for c in CAPACITES:
        remplir = table[c].isna() & annee_avant[c].notna()
        table.loc[remplir, c] = annee_avant.loc[remplir, c]
        remplies[c] = remplir
    return table, remplies


class MedianeEtIndicateurs:
    """Remplit les cases vides par la médiane de l'entraînement et ajoute un indicateur par colonne.

    fit(entrainement) : médiane des valeurs déclarées de chaque colonne ; un indicateur pour chaque
    colonne qui a au moins une case vide à l'entraînement ; deux colonnes toujours vides sur les
    mêmes lignes partagent un seul indicateur (« vide_<première colonne> »).
    transform(table) : colonnes remplies, puis les indicateurs (0/1) à droite.
    """

    def __init__(self, colonnes):
        self.colonnes = list(colonnes)

    def fit(self, entrainement):
        x = entrainement[self.colonnes]
        self.medianes_ = x.median()
        if self.medianes_.isna().any():
            vides = sorted(self.medianes_[self.medianes_.isna()].index)
            raise ValueError(f"Colonnes sans aucune valeur déclarée à l'entraînement : {vides}")
        self.indicateurs_ = {}
        motifs = []
        for c in self.colonnes:
            motif = x[c].isna()
            if not motif.any():
                continue
            if any(motif.equals(m) for m in motifs):
                continue
            motifs.append(motif)
            self.indicateurs_[f"vide_{c}"] = c
        return self

    def transform(self, table):
        sortie = table[self.colonnes].fillna(self.medianes_)
        indicateurs = pd.DataFrame({nom: table[c].isna().astype(float) for nom, c in self.indicateurs_.items()},
                                   index=table.index)
        return pd.concat([sortie, indicateurs], axis=1)

    def fit_transform(self, entrainement):
        return self.fit(entrainement).transform(entrainement)


def preparer_cases_vides(entrainement, validation, colonnes, annee_avant_entr, annee_avant_val):
    """Les trois règles, dans l'ordre, pour un pli : renvoie (X entraînement, X validation).

    Les médianes et les indicateurs sont appris sur l'entraînement seulement.
    """
    entrainement, _ = activite_vide_a_zero(entrainement)
    validation, _ = activite_vide_a_zero(validation)
    entrainement, _ = remplir_capacites_annee_avant(entrainement, annee_avant_entr)
    validation, _ = remplir_capacites_annee_avant(validation, annee_avant_val)
    imputation = MedianeEtIndicateurs(colonnes).fit(entrainement)
    return imputation.transform(entrainement), imputation.transform(validation)


def rapport_ecart(a, b):
    """|a - b| / max(a, b), pour des valeurs positives ou nulles dont l'une au moins est positive."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    return np.abs(a - b) / np.maximum(a, b)
