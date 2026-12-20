"""Lecture des résultats et affichage, communs aux pages de l'application.

L'application lit seulement des tableaux agrégés de resultats/. Elle n'entraîne aucun modèle.
"""

from pathlib import Path

import pandas as pd
import streamlit as st

RACINE = Path(__file__).resolve().parent.parent
RESULTATS = RACINE / "resultats"
BLEU, ORANGE, GRIS = "#2a78d6", "#eb6834", "#8a8982"
COULEURS = {"Modèle final": BLEU, "Taille seule": ORANGE, "Hasard": GRIS}

MODELES = {
    "E069": "LDA avec rétrécissement (modèle final)", "E046": "ElasticNet", "E045": "Lasso", "E044": "Ridge",
    "E068": "LDA", "E040": "Régression linéaire", "E041": "Logistique", "E050": "Gradient boosting",
    "E052": "Bagging", "E076": "Forêt aléatoire", "E077": "AdaBoost", "E049": "ACP + Parzen", "E073": "Parzen",
    "E011": "ACP + k plus proches voisins", "E002": "Référence : taille seule", "E001": "Référence : hasard",
}
VARIANTES = {
    "base": "définition retenue", "avec_restructurations": "restructurations gardées",
    "avec_hors_champ": "sites sans lit ni place gardés", "sans_suite_non_confirmable": "sorties à confirmer retirées",
    "fermeture_non_sortie": "fermeture en cours d'année : baisse", "poids_1_3": "poids de la partielle : 1/3",
    "poids_1": "poids de la partielle : 1", "seuil_365": "taille minimale : 365",
    "reference_mediane": "référence : médiane", "ecart_10": "seuil : −10 points", "tukey": "seuil : borne de Tukey",
    "compensation_80": "restructuration : compensation 80 %", "sans_fusions": "restructuration : sans les fusions",
    "ancienne_regle": "restructuration : règle du groupe", "sans_reprise": "restructuration : sans reprise",
}
REGIONS = {
    "11": "Île-de-France", "24": "Centre-Val de Loire", "27": "Bourgogne-Franche-Comté", "28": "Normandie",
    "32": "Hauts-de-France", "44": "Grand Est", "52": "Pays de la Loire", "53": "Bretagne",
    "75": "Nouvelle-Aquitaine", "76": "Occitanie", "84": "Auvergne-Rhône-Alpes",
    "93": "Provence-Alpes-Côte d'Azur", "94": "Corse", "outre_mer": "Outre-mer",
}


@st.cache_data
def lire(chemin):
    return pd.read_csv(RESULTATS / chemin)


def nombre(x, decimales=0):
    """Nombre écrit à la française : 2 423 ou 0,174."""
    return f"{x:,.{decimales}f}".replace(",", "\u202f").replace(".", ",").replace("-", "−")


def pourcent(x, decimales=1):
    return nombre(100 * x, decimales) + " %"


def axe(decimales=2):
    """Étiquettes d'un axe Altair avec la virgule."""
    return f"replace(format(datum.value, '.{decimales}f'), '.', ',')"


@st.cache_data
def scores_test():
    """PR-AUC, ROC-AUC et Brier au test, moyennes des deux années, par expérience."""
    s = lire("06_test/tableaux/scores_test.csv").astype({"annee": str})
    s = s[(s["population"] == "toutes") & s["annee"].isin(["2023", "2024"])]
    return s.groupby("id")[["pr_auc", "roc_auc", "brier"]].mean()
