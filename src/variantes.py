"""Variantes promises au test (docs/decisions.md, « Variantes promises au test (bloc D) »).

Une variante change la définition de la cible ou des lignes évaluées, jamais le modèle : E069 et les
références, appris sur l'entraînement de la règle retenue, sont appliqués tels quels. Les variables
explicatives restent celles de la règle retenue (activité à p = 0,5, référence du passé au seuil de
1 000) : seules changent les lignes évaluées et leur y.

  - construire_lignes : la cible d'une variante, puis la table de ces lignes avec leurs variables,
    construite comme scripts/05_table_modelisation.py (la variante « base » redonne exactement
    donnees/preparees/modelisation_mco.parquet : verifier_reproduction) ;
  - classe_rapport : décrochage, fermeture, arrêt du MCO (docs/decisions.md, « Classes de y = 1 »),
    même calcul que scripts/04_preanalyse.py, question 9 ;
  - suite_non_confirmable : sorties du dernier passage dont le site est encore dans la table ID en t+1.
"""

import copy

import numpy as np
import pandas as pd

from src.activite import calculer_activite
from src.cible import classer, construire_passages, restructurations
from src.decoupage import lignes_evaluees, separer_test
from src.nettoyage import vers_nombre
from src.variables import references_du_passe, variables_du_passe, variables_explicatives

# nom : (libellé, modifications de config.yaml, options de la cible, option des lignes évaluées).
# Chaque variante change une seule règle à la fois ; « base » est la règle retenue.
VARIANTES = {
    "base": ("règle retenue", {}, {}, None),
    "avec_restructurations": ("restructurations probables gardées (y = 1)",
                              {("cible", "retirer_restructurations"): False}, {}, None),
    "avec_hors_champ": ("sites sans lit ni place MCO en t gardés",
                        {("perimetre", "capacite_mco_requise"): False}, {}, None),
    "sans_suite_non_confirmable": ("sans les sorties du dernier passage encore dans la SAE en t+1", {}, {},
                                   "sans_suite_non_confirmable"),
    "fermeture_non_sortie": ("fermeture en cours d'année laissée en décrochage",
                             {("cible", "fermeture_en_cours_est_une_sortie"): False}, {}, None),
    "poids_1_3": ("activité de la cible : p = 1/3",
                  {("activite", "poids_partielle"): 1 / 3, ("activite", "poids_sejours_0_jour"): 1 / 3}, {}, None),
    "poids_1": ("activité de la cible : p = 1",
                {("activite", "poids_partielle"): 1.0, ("activite", "poids_sejours_0_jour"): 1.0}, {}, None),
    "seuil_365": ("seuil des petits établissements : 365",
                  {("perimetre", "seuil_petits_etablissements"): 365}, {}, None),
    "reference_mediane": ("référence : médiane des évolutions", {}, {"reference": "mediane"}, None),
    "ecart_10": ("décrochage à −10 points", {("cible", "ecart_points"): 10}, {}, None),
    "tukey": ("décrochage sous la borne de Tukey de l'année", {}, {"seuil": "tukey"}, None),
    "compensation_80": ("restructuration : compensation d'au moins 80 %",
                        {("cible", "compensation_min"): 0.8}, {}, None),
    "sans_fusions": ("restructuration : compensation ou reprise, sans les fusions", {},
                     {"regle": "sans_fusions"}, None),
    "ancienne_regle": ("restructuration : ancienne règle (le groupe ne décroche pas)", {},
                       {"regle": "ancienne"}, None),
    "sans_reprise": ("restructuration : sans la reprise des capacités",
                     {("cible", "reprise", "active"): False}, {}, None),
}


def config_variante(config, modifications):
    c = copy.deepcopy(config)
    for chemin, valeur in modifications.items():
        d = c
        for cle in chemin[:-1]:
            d = d[cle]
        if chemin[-1] not in d:
            raise KeyError(f"Clé inconnue dans config.yaml : {'.'.join(chemin)}")
        d[chemin[-1]] = valeur
    return c


def suite_non_confirmable(classes, identite, annee_fin):
    """Sorties dont t+1 est la dernière année et dont le site est encore dans la table ID en t+1
    (sans activité MCO : la fermeture ne peut pas être confirmée)."""
    dans_id = set(zip(identite["fi"], identite["an"].astype(int)))
    return (classes["classe"] == "sortie") & (classes["t1"] == annee_fin) & pd.Series(
        [(f, int(a)) in dans_id for f, a in zip(classes["fi"], classes["t1"])], index=classes.index)


def table_des_lignes(evalues, panel, config):
    """Table de modélisation de lignes évaluées (fi, t, y, classe), comme scripts/05_table_modelisation.py :
    partie, variables connues en t, variables du passé. panel : panel de la règle retenue (activité à p
    = 0,5) ; config : celle de la règle retenue."""
    d = config["decoupage"]
    entrainement, test, covid = separer_test(evalues, d["annees_test"], d["passages_exclus"])
    evalues = pd.concat([entrainement.assign(partie="entrainement"), test.assign(partie="test"),
                         covid.assign(partie="covid")])
    variables = variables_explicatives(panel).rename(columns={"an": "t"})
    table = evalues.merge(variables, on=["fi", "t"], how="left", validate="one_to_one", indicator=True)
    if (table["_merge"] != "both").any():
        raise ValueError("Des lignes évaluées n'ont pas de ligne du panel en t.")
    table = table.drop(columns="_merge")
    table["y"] = table["y"].astype(int)
    table = table.sort_values(["t", "fi"]).reset_index(drop=True)
    return pd.concat([table, variables_du_passe(table, panel, references_du_passe(panel, config))], axis=1)


def construire_lignes(nom, panel, identite, config):
    """Lignes évaluées d'une variante, avec leurs variables (toutes les parties ; colonne partie).

    panel : panel de la règle retenue, avec sa colonne activite. La cible de la variante est calculée
    avec son activité et sa configuration ; les variables restent celles de la règle retenue.
    """
    if nom not in VARIANTES:
        raise ValueError(f"Variante inconnue : {nom} ; variantes : {list(VARIANTES)}")
    _, modifications, options, option_lignes = VARIANTES[nom]
    cfg = config_variante(config, modifications)
    panel_cible = panel.copy()
    panel_cible["activite"] = calculer_activite(panel, cfg)
    regle = options.get("regle", "actuelle")
    options_cible = {k: v for k, v in options.items() if k != "regle"}
    classes = restructurations(classer(construire_passages(panel_cible, cfg), panel_cible, cfg, **options_cible),
                               panel_cible, identite, cfg, regle=regle)
    evalues = lignes_evaluees(classes, cfg)
    if option_lignes == "sans_suite_non_confirmable":
        evalues = evalues[~suite_non_confirmable(evalues, identite, config["donnees"]["annee_fin"])]
    return table_des_lignes(evalues[["fi", "t", "y", "classe"]], panel, config)


def verifier_reproduction(construite, table):
    """Vrai si la variante « base » redonne la table de modélisation (mêmes lignes, mêmes valeurs)."""
    if list(construite.columns) != list(table.columns) or len(construite) != len(table):
        return False
    try:
        pd.testing.assert_frame_equal(construite.reset_index(drop=True), table.reset_index(drop=True),
                                      check_dtype=False)
    except AssertionError:
        return False
    return True


def classe_rapport(lignes, panel, identite, smr, annee_fin):
    """Classe de chaque y = 1 pour le rapport (y = 0 : « stable ») : « décrochage » (le site garde du
    MCO en t+1), « arrêt du MCO » (activité SMR sur le site après sa dernière année MCO), « fermeture ou
    arrêt du MCO » (encore dans la table ID ensuite, sans SMR), « fermeture » (absent de la SAE ensuite).
    smr : table SSR_SMR empilée (gde, jouhc, jouhp)."""
    smr = smr[smr["gde"] == "SSR_TOT"]
    jours = vers_nombre(smr["jouhc"]).fillna(0) + vers_nombre(smr["jouhp"]).fillna(0)
    avec_smr = set(zip(smr.loc[jours > 0, "fi"], smr.loc[jours > 0, "an"].astype(int)))
    dans_sae = set(zip(identite["fi"], identite["an"].astype(int)))
    derniere = lignes["fi"].map(panel[panel["activite"] > 0].groupby("fi")["an"].max())
    apres = [range(int(m) + 1, annee_fin + 1) for m in derniere]
    return pd.Series(np.select(
        [lignes["y"] == 0, lignes["classe"] == "decrochage",
         np.array([any((f, a) in avec_smr for a in r) for f, r in zip(lignes["fi"], apres)], dtype=bool),
         np.array([any((f, a) in dans_sae for a in r) for f, r in zip(lignes["fi"], apres)], dtype=bool)],
        ["stable", "décrochage", "arrêt du MCO", "fermeture ou arrêt du MCO"], "fermeture"), index=lignes.index)
