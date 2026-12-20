"""Application : les résultats du projet, à parcourir.

Lancement, depuis la racine du dépôt :
    streamlit run app/app.py
"""

import streamlit as st

st.set_page_config(page_title="Décrochage d'activité MCO", page_icon=":material/monitoring:", layout="wide")
page = st.navigation([
    st.Page("pages/accueil.py", title="Accueil", icon=":material/home:", default=True),
    st.Page("pages/liste.py", title="La liste à suivre", icon=":material/format_list_numbered:"),
    st.Page("pages/modeles.py", title="Les modèles", icon=":material/compare_arrows:"),
    st.Page("pages/robustesse.py", title="Robustesse", icon=":material/verified:"),
])
with st.sidebar:
    st.caption("Projet M2, UE « ML & IA fiable »  \nOusmane SOUMAH et Adrien LAUZE  \n"
               "Données : SAE, DREES, Licence Ouverte 2.0")
page.run()
