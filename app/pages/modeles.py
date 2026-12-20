"""Les 14 candidats et les deux références, en validation et au test."""

import altair as alt
import pandas as pd
import streamlit as st

from commun import BLEU, GRIS, MODELES, axe, lire, nombre, scores_test

v = lire("09_apres_test/tableaux/trouves_en_validation_total.csv").set_index("id")
t = lire("09_apres_test/tableaux/comptes_et_erreurs_par_modele.csv").set_index("id")
test = scores_test()["pr_auc"].combine_first(t["pr_auc_test"])
d = pd.DataFrame({"modele": MODELES}).join(v[["pr_auc_moyenne", "trouves"]]).join(t["liste10_trouve"])
d["test"] = test
d["liste10_trouve"] = d["liste10_trouve"].astype(float)
# hasard : tous les scores sont égaux, la liste est arbitraire ; on prend la valeur attendue
d.loc["E001", "liste10_trouve"] = 143 * 280 / 2796
assert d.notna().all().all()

st.title("Les 14 candidats et les deux références")
st.markdown("Le modèle final a été choisi **en validation**, où il est premier. Les scores au test des autres candidats "
            "sont donnés pour information et ne changent pas le choix.")

liste, comparer = st.tabs(["Tous les modèles", "Comparer deux modèles"])
with liste:
    tableau = pd.DataFrame({
        "Modèle": d["modele"], "PR-AUC validation": d["pr_auc_moyenne"].map(lambda x: nombre(x, 3)),
        "Trouvés validation (sur 383)": d["trouves"].round().astype(int),
        "PR-AUC test": d["test"].map(lambda x: nombre(x, 3)),
        "Trouvés test (sur 143)": d["liste10_trouve"].round().astype(int)})
    st.dataframe(tableau, hide_index=True, width="stretch", height="content",
                 column_config={"Modèle": st.column_config.TextColumn(width=270)})
    st.caption("Trouvés : décrochages dans une liste de 10 % des établissements chaque année. Pour le hasard, c'est "
               "la valeur attendue. Cliquer sur un titre de colonne pour trier.")
with comparer:
    noms = list(MODELES.values())
    gauche, droite = st.columns(2)
    a = gauche.selectbox("Premier", noms, index=0)
    b = droite.selectbox("Second", noms, index=noms.index("Bagging"))
    if a == b:
        st.warning("Choisir deux modèles différents.")
    else:
        choix = d[d["modele"].isin([a, b])].melt(id_vars="modele", value_vars=["pr_auc_moyenne", "test"], var_name="etape")
        choix["etape"] = choix["etape"].map({"pr_auc_moyenne": "validation", "test": "test"})
        choix["texte"] = choix["value"].map(lambda x: nombre(x, 3))
        base = alt.Chart(choix).encode(
            x=alt.X("etape", title=None, sort=["validation", "test"], axis=alt.Axis(labelAngle=0, labelFontSize=13)),
            xOffset=alt.XOffset("modele", sort=[a, b]),
            y=alt.Y("value", title="PR-AUC", scale=alt.Scale(domain=[0, 0.25]), axis=alt.Axis(labelExpr=axe(2))))
        barres = base.mark_bar().encode(color=alt.Color("modele", title=None, scale=alt.Scale(domain=[a, b], range=[BLEU, GRIS]),
                                                       legend=alt.Legend(orient="top", columns=1, labelLimit=400)))
        st.altair_chart((barres + base.mark_text(dy=-8, fontSize=13).encode(text="texte")).properties(height=360), width="stretch")
st.info("Au test, les 11 premiers candidats ont une PR-AUC de 0,174 à 0,192. Ces écarts sont plus petits que "
        "l'incertitude du test : des modèles très différents arrivent au même niveau.")
