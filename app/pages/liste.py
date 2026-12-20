"""La liste à suivre : effet du nombre d'établissements signalés, au test."""

import altair as alt
import pandas as pd
import streamlit as st

from commun import COULEURS, lire, nombre, pourcent

courbes = lire("09_apres_test/tableaux/courbes_de_gain.csv")
m = lire("09_apres_test/tableaux/matrices_de_confusion.csv").query("annees == '2023-2024' and id == 'E069'").iloc[0]
CAS = int(m["trouve"] + m["rate"])
LIGNES = int(courbes["k"].max())

st.title("Combien d'établissements faut-il signaler\u00a0?")
part = st.slider("Part des établissements signalés, du plus au moins risqué", 1, 100, 10, format="%d %%")
k = -(-LIGNES * part // 100)  # arrondi au-dessus, comme pour la liste de 10 %

trouves = {nom: round(CAS * courbes.query("id == @cle and k == @k")["part_trouvee"].iloc[0])
           for nom, cle in (("Modèle final", "E069"), ("Taille seule", "E002"))}
trouves["Hasard"] = CAS * k / LIGNES

st.markdown(f"**{nombre(k)} établissements signalés** sur {nombre(LIGNES)}, en deux ans. Il y a {CAS} décrochages à trouver.")
for colonne, (nom, t) in zip(st.columns(3), trouves.items()):
    avant = "≈ " if nom == "Hasard" else ""
    colonne.metric(f"{nom} : trouvés", f"{avant}{nombre(t)} sur {CAS}", border=True)
    colonne.caption(f"{avant}{pourcent(t / CAS, 0)} des décrochages. {avant}{pourcent(t / k)} des signalés décrochent.")

gauche, droite = st.columns([3, 2])
with gauche:
    st.subheader("Part des décrochages trouvés")
    c = courbes[courbes["k"] % 10 == 0].assign(methode=lambda d: d["id"].map({"E069": "Modèle final", "E002": "Taille seule"}))
    c = pd.concat([c, pd.DataFrame({"part_signalee": [0, 1], "part_trouvee": [0, 1], "methode": "Hasard"})])
    lignes = alt.Chart(c).mark_line(strokeWidth=2.5).encode(
        x=alt.X("part_signalee", title="part des établissements signalés", axis=alt.Axis(format="%")),
        y=alt.Y("part_trouvee", title="part des décrochages trouvés", axis=alt.Axis(format="%")),
        color=alt.Color("methode", title=None, scale=alt.Scale(domain=list(COULEURS), range=list(COULEURS.values())),
                        legend=alt.Legend(orient="top")))
    repere = alt.Chart(pd.DataFrame({"x": [k / LIGNES]})).mark_rule(strokeDash=[5, 4], color="#2b2b28").encode(x="x")
    st.altair_chart((lignes + repere).properties(height=340), width="stretch")
with droite:
    st.subheader("Matrice de confusion")
    nom = st.radio("Méthode", ["Modèle final", "Taille seule"], horizontal=True, label_visibility="collapsed")
    t = trouves[nom]
    st.table(pd.DataFrame({"Signalé": [f"{nombre(t)} trouvés", f"{nombre(k - t)} fausses alertes"],
                           "Non signalé": [f"{nombre(CAS - t)} ratés", f"{nombre(LIGNES - CAS - k + t)} stables reconnus"]},
                          index=["Décroche", "Stable"]))
    st.markdown("Une liste plus longue trouve plus de décrochages, mais donne plus de fausses alertes. "
                "L'avance du modèle sur la taille seule se situe surtout en haut de la liste.")
st.caption("Calculé après le test, pour information. Les deux années sont classées ensemble ; à 10 %, les nombres sont "
           "les mêmes qu'avec une liste de 10 % par année, celle du rapport.")
