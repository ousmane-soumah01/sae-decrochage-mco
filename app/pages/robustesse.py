"""Robustesse : 15 définitions du décrochage et sous-groupes, au test."""

import altair as alt
import pandas as pd
import streamlit as st

from commun import COULEURS, REGIONS, VARIANTES, axe, lire, nombre


def points(d, ordre, hauteur):
    """Un point par méthode et par ligne de l'axe vertical."""
    methodes = [m for m in COULEURS if m in set(d["methode"])]
    couleur = alt.Color("methode", title=None, legend=alt.Legend(orient="top"),
                        scale=alt.Scale(domain=methodes, range=[COULEURS[m] for m in methodes]))
    return alt.Chart(d).mark_point(filled=True, size=90, opacity=1).encode(
        x=alt.X("value", title="PR-AUC au test", scale=alt.Scale(domainMin=0), axis=alt.Axis(labelExpr=axe(2), tickCount=6)),
        y=alt.Y("nom", title=None, sort=ordre, axis=alt.Axis(labelLimit=320, labelFontSize=12)),
        color=couleur).properties(height=hauteur)


st.title("Le résultat tient-il ?")
definitions, groupes = st.tabs(["15 définitions du décrochage", "Types d'établissements"])

with definitions:
    v = lire("09_apres_test/tableaux/variantes_lecture.csv").query("population == 'toutes'")
    v = v.assign(nom=v["variante"].map(VARIANTES)).rename(
        columns={"E069": "Modèle final", "regle_naive": "Taille seule", "hasard": "Hasard"})
    st.markdown("Le modèle dépasse la taille seule avec les **15 définitions**. Il fait entre "
                f"{nombre(v['fois_le_hasard'].min(), 1)} et {nombre(v['fois_le_hasard'].max(), 1)} fois mieux que le hasard.")
    st.altair_chart(points(v.melt(id_vars="nom", value_vars=list(COULEURS), var_name="methode"), list(v["nom"]), 480),
                    width="stretch")

with groupes:
    g = lire("07_equite_regions/tableaux/sous_groupes_test.csv").astype({"modalite": str})
    choix = {"Statut": ("stjr", {"1": "Public", "2": "Privé lucratif", "3": "Privé non lucratif"}),
             "Taille": ("quintile_taille", {"1": "Cinquième des plus petits", "2": "Deuxième cinquième",
                                            "3": "Troisième cinquième", "4": "Quatrième cinquième",
                                            "5": "Cinquième des plus grands"}),
             "Région": ("reg_actuelle", REGIONS)}
    variable, noms = choix[st.segmented_control("Regrouper par", list(choix), default="Statut") or "Statut"]
    g = g[g["variable"] == variable].assign(nom=lambda d: d["modalite"].map(noms))
    assert g["nom"].notna().all()
    assez, peu = g[~g["trop_peu_de_cas"]], g[g["trop_peu_de_cas"]]
    d = assez.rename(columns={"pr_auc": "Modèle final", "pr_auc_hasard": "Hasard"})
    st.altair_chart(points(d.melt(id_vars="nom", value_vars=["Modèle final", "Hasard"], var_name="methode"),
                           list(assez["nom"]), 70 + 45 * len(assez)), width="stretch")
    st.dataframe(pd.DataFrame({
        "Groupe": assez["nom"], "Lignes": assez["lignes"], "Décrochages": assez["y1"],
        "PR-AUC": assez["pr_auc"].map(lambda x: nombre(x, 3)), "Hasard": assez["pr_auc_hasard"].map(lambda x: nombre(x, 3)),
        "ROC-AUC": assez["roc_auc"].map(lambda x: nombre(x, 3))}), hide_index=True, width="stretch")
    if len(peu):
        st.caption("Moins de 10 décrochages, non affichés : " + ", ".join(peu["nom"]) + ".")
    st.markdown("Le hasard change d'un groupe à l'autre, car la part de décrochages change. Il faut donc comparer "
                "chaque score au hasard **du même groupe**.")
